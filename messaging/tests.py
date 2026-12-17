import json

from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse
from django.test import RequestFactory, TestCase
from unittest.mock import patch

from schools.models import School, SchoolUser
from .models import Conversation, Message
from . import views
from core.platform_views import MODULE_NAVIGATION


class MessagingSchoolBoundaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Messaging School", subdomain="messaging-school",
            email="messaging@example.test", status="active",
        )
        self.other_school = School.objects.create(
            name="Other Messaging School", subdomain="other-messaging-school",
            email="other-messaging@example.test", status="active",
        )
        self.sender = User.objects.create_user(username="message-sender")
        self.recipient = User.objects.create_user(username="message-recipient")
        self.outsider = User.objects.create_user(username="message-outsider")
        SchoolUser.objects.create(user=self.sender, school=self.school, role="teacher", is_active=True)
        SchoolUser.objects.create(user=self.recipient, school=self.school, role="secretary", is_active=True)
        SchoolUser.objects.create(user=self.outsider, school=self.other_school, role="teacher", is_active=True)
        self.conversation = Conversation.objects.create(school=self.school)
        self.conversation.participants.add(self.sender, self.recipient)
        self.message = Message.objects.create(
            conversation=self.conversation, sender=self.sender, body="School-only message"
        )
        self.factory = RequestFactory()

    def _request(self, user, path="/messages/"):
        request = self.factory.get(path)
        request.user = user
        return request

    def test_member_can_poll_messages_from_same_school_conversation(self):
        request = self._request(
            self.recipient, f"/messages/{self.conversation.pk}/messages/"
        )
        with patch("messaging.views.get_default_school", return_value=self.school):
            response = views.get_messages_ajax(request, self.conversation.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["messages"][0]["body"], "School-only message")
        self.message.refresh_from_db()
        self.assertTrue(self.message.is_read)

    def test_foreign_school_user_cannot_be_added_to_a_conversation(self):
        self.conversation.participants.add(self.outsider)
        request = self._request(
            self.sender, f"/messages/{self.conversation.pk}/messages/"
        )
        with patch("messaging.views.get_default_school", return_value=self.school):
            with self.assertRaises(Http404):
                views.get_messages_ajax(request, self.conversation.pk)

    def test_conversation_from_another_school_cannot_be_opened(self):
        foreign = Conversation.objects.create(school=self.other_school)
        foreign.participants.add(self.sender, self.outsider)
        request = self._request(self.sender, f"/messages/{foreign.pk}/messages/")
        with patch("messaging.views.get_default_school", return_value=self.school):
            with self.assertRaises(Http404):
                views.get_messages_ajax(request, foreign.pk)

    def test_start_conversation_rejects_user_outside_current_school(self):
        request = self.factory.post(f"/messages/start/{self.outsider.pk}/")
        request.user = self.sender
        with patch("messaging.views.get_default_school", return_value=self.school), \
             patch("configcenter.services.get_effective_setting", return_value=(True, None)):
            with self.assertRaises(Http404):
                views.start_conversation(request, self.outsider.pk)

    def test_inactive_school_member_cannot_read_conversations(self):
        SchoolUser.objects.filter(user=self.recipient, school=self.school).update(is_active=False)
        request = self._request(
            self.recipient, f"/messages/{self.conversation.pk}/messages/"
        )
        with patch("messaging.views.get_default_school", return_value=self.school):
            with self.assertRaises(PermissionDenied):
                views.get_messages_ajax(request, self.conversation.pk)

    def test_message_sender_must_be_a_conversation_participant(self):
        with self.assertRaises(ValidationError):
            Message.objects.create(
                conversation=self.conversation,
                sender=self.outsider,
                body="Attempted cross-school message",
            )

    def test_message_persistence_rejects_foreign_conversation_participant(self):
        self.conversation.participants.add(self.outsider)
        with self.assertRaises(ValidationError):
            Message.objects.create(
                conversation=self.conversation,
                sender=self.sender,
                body="Message in a contaminated conversation",
            )

    def test_start_conversation_rejects_get_requests(self):
        request = self._request(
            self.sender, f"/messages/start/{self.recipient.pk}/"
        )
        response = views.start_conversation(request, self.recipient.pk)
        self.assertEqual(response.status_code, 405)

    def test_communication_landing_renders_unified_centre(self):
        request = self._request(self.sender)
        with patch("messaging.views.get_default_school", return_value=self.school), \
             patch("messaging.views.render", return_value=HttpResponse("ok")) as render_page:
            response = views.conversation_list(request)
        self.assertEqual(response.status_code, 200)
        render_page.assert_called_once()
        self.assertEqual(render_page.call_args.args[1], "messaging/list.html")
        self.assertIn("conversations", render_page.call_args.args[2])

    def test_communication_has_one_centre_entry_in_app_navigation(self):
        self.assertEqual(
            MODULE_NAVIGATION["communication"],
            [("Communication Centre", "messaging:list")],
        )

    def test_channel_credentials_are_encrypted_at_rest(self):
        config = __import__("messaging.models", fromlist=["ChannelConfiguration"]).ChannelConfiguration(
            school=self.school, channel="whatsapp", provider="Meta"
        )
        config.set_credentials("private-api-token-123")
        config.save()
        config.refresh_from_db()
        self.assertNotIn("private-api-token-123", config.encrypted_credentials)
        self.assertEqual(config.get_credentials(), "private-api-token-123")

    def test_campaign_is_school_scoped_and_starts_blocked(self):
        from messaging.models import MessageTemplate, MessageCampaign, MessageDelivery
        template = MessageTemplate.objects.create(
            school=self.school, name="Fee reminder", channel="sms",
            body="Hello parent", created_by=self.sender,
        )
        campaign = MessageCampaign.objects.create(
            school=self.school, title="Term fees", channel="sms",
            template=template, recipients=["+263771234567"],
            created_by=self.sender, status="blocked",
        )
        self.assertEqual(campaign.status, "blocked")
        self.assertEqual(campaign.recipients, ["+263771234567"])
        self.assertEqual(MessageDelivery.objects.filter(campaign=campaign).count(), 0)
        self.assertFalse(MessageTemplate.objects.filter(
            school=self.other_school, pk=template.pk
        ).exists())



    @patch("messaging.providers.send_provider_message")
    @patch("messaging.providers.test_provider_connection")
    @patch("messaging.views._communication_admin")
    @patch("messaging.views.get_default_school")
    @patch("audittrail.services.record_event")
    def test_confirmed_campaign_sends_only_with_consent_and_records_delivery(
        self, record_event, get_school, communication_admin,
        test_connection, send_message,
    ):
        from messaging.models import (
            ChannelConfiguration, MessageTemplate, MessageCampaign,
            MessageDelivery, CommunicationConsent,
        )
        get_school.return_value = self.school
        config = ChannelConfiguration(
            school=self.school, channel="email", provider="smtp",
            sender_identity="notices@example.test", is_enabled=True,
        )
        config.set_credentials(json.dumps({
            "host": "smtp.example.test", "username": "notices@example.test",
            "password": "secret", "port": 587, "use_tls": True,
        }))
        config.save()
        template = MessageTemplate.objects.create(
            school=self.school, name="Notice", channel="email",
            subject="School notice", body="Hello", created_by=self.sender,
        )
        recipient = "parent@example.test"
        CommunicationConsent.objects.create(
            school=self.school, channel="email", recipient=recipient,
            is_granted=True, consent_source="Signed consent",
            recorded_by=self.sender,
        )
        campaign = MessageCampaign.objects.create(
            school=self.school, title="Term notice", channel="email",
            template=template, recipients=[recipient],
            created_by=self.sender, status="draft",
        )
        request = self.factory.post(
            f"/messages/campaigns/{campaign.pk}/send/", {"confirm_send": "on"}
        )
        request.user = self.sender
        request.session = {}
        request._messages = FallbackStorage(request)
        send_message.return_value = ""
        with patch("messaging.views.redirect", return_value=HttpResponse("redirect")):
            response = views.send_campaign(request, campaign.pk)
        self.assertEqual(response.status_code, 200)
        delivery = MessageDelivery.objects.get(campaign=campaign, recipient=recipient)
        self.assertEqual(delivery.status, "sent")
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, "sent")
        test_connection.assert_called_once_with(config)
        send_message.assert_called_once_with(config, recipient, template)

    @patch("messaging.views._communication_admin")
    @patch("messaging.views.get_default_school")
    def test_campaign_send_is_blocked_without_recipient_consent(
        self, get_school, communication_admin,
    ):
        from messaging.models import ChannelConfiguration, MessageTemplate, MessageCampaign
        get_school.return_value = self.school
        config = ChannelConfiguration.objects.create(
            school=self.school, channel="email", provider="smtp", is_enabled=True,
        )
        template = MessageTemplate.objects.create(
            school=self.school, name="Notice", channel="email",
            subject="School notice", body="Hello", created_by=self.sender,
        )
        campaign = MessageCampaign.objects.create(
            school=self.school, title="Term notice", channel="email",
            template=template, recipients=["parent@example.test"],
            created_by=self.sender, status="draft",
        )
        request = self.factory.post(
            f"/messages/campaigns/{campaign.pk}/send/", {"confirm_send": "on"}
        )
        request.user = self.sender
        request.session = {}
        request._messages = FallbackStorage(request)
        with patch("messaging.views.redirect", return_value=HttpResponse("redirect")):
            response = views.send_campaign(request, campaign.pk)
        self.assertEqual(response.status_code, 200)
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, "blocked")
        self.assertFalse(campaign.deliveries.exists())

    def test_campaign_requires_explicit_confirmation(self):
        from messaging.models import MessageTemplate, MessageCampaign
        template = MessageTemplate.objects.create(
            school=self.school, name="Notice", channel="email",
            subject="School notice", body="Hello", created_by=self.sender,
        )
        campaign = MessageCampaign.objects.create(
            school=self.school, title="Term notice", channel="email",
            template=template, recipients=["parent@example.test"],
            created_by=self.sender, status="draft",
        )
        request = self.factory.post(f"/messages/campaigns/{campaign.pk}/send/")
        request.user = self.sender
        request.session = {}
        request._messages = FallbackStorage(request)
        with (
            patch("messaging.views.get_default_school", return_value=self.school),
            patch("messaging.views._communication_admin"),
            patch("messaging.views.redirect", return_value=HttpResponse("redirect")),
        ):
            response = views.send_campaign(request, campaign.pk)
        self.assertEqual(response.status_code, 200)
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, "draft")


class CommunicationProviderConnectionTests(TestCase):
    def setUp(self):
        from messaging.models import ChannelConfiguration
        self.school = School.objects.create(
            name="Provider School", subdomain="provider-school",
            email="provider@example.test", status="active",
        )
        self.admin = get_user_model().objects.create_user(username="provider-admin")
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True
        )
        self.ChannelConfiguration = ChannelConfiguration
        self.factory = RequestFactory()

    def _request_with_messages(self, path, data):
        request = self.factory.post(path, data)
        request.session = {}
        request._messages = FallbackStorage(request)
        return request

    def _config(self, channel, provider, credentials):
        config = self.ChannelConfiguration(
            school=self.school, channel=channel, provider=provider
        )
        config.set_credentials(json.dumps(credentials))
        config.save()
        return config

    @patch("audittrail.services.record_event")
    @patch("messaging.views.get_default_school")
    def test_structured_smtp_settings_are_encrypted_and_saved(self, get_school, record_event):
        get_school.return_value = self.school
        request = self._request_with_messages("/messages/channels/email/save/", {
            "provider": "smtp", "sender_identity": "notices@example.test",
            "host": "smtp.example.test", "port": "587",
            "username": "notices@example.test", "password": "smtp-secret",
            "use_tls": "on", "is_enabled": "on",
        })
        request.user = self.admin
        from django.contrib.messages.storage.fallback import FallbackStorage
        request.session = {}
        request._messages = FallbackStorage(request)
        response = views.save_channel_configuration(request, "email")
        self.assertEqual(response.status_code, 302)
        config = self.ChannelConfiguration.objects.get(school=self.school, channel="email")
        self.assertTrue(config.is_enabled)
        self.assertNotIn("smtp-secret", config.encrypted_credentials)
        saved = json.loads(config.get_credentials())
        self.assertEqual(saved["host"], "smtp.example.test")
        self.assertEqual(saved["port"], 587)
        self.assertTrue(saved["use_tls"])

    @patch("audittrail.services.record_event")
    @patch("messaging.views.get_default_school")
    def test_structured_whatsapp_settings_require_template_and_save(self, get_school, record_event):
        get_school.return_value = self.school
        request = self._request_with_messages("/messages/channels/whatsapp/save/", {
            "provider": "meta", "sender_identity": "School WhatsApp",
            "access_token": "meta-secret", "phone_number_id": "123456",
            "template_name": "school_notice", "language_code": "en",
            "api_version": "v23.0", "is_enabled": "on",
        })
        request.user = self.admin
        response = views.save_channel_configuration(request, "whatsapp")
        self.assertEqual(response.status_code, 302)
        config = self.ChannelConfiguration.objects.get(school=self.school, channel="whatsapp")
        self.assertTrue(config.is_enabled)
        self.assertNotIn("meta-secret", config.encrypted_credentials)
        saved = json.loads(config.get_credentials())
        self.assertEqual(saved["template_name"], "school_notice")
        self.assertEqual(saved["phone_number_id"], "123456")

    @patch("messaging.views.get_default_school")
    def test_structured_smtp_settings_reject_invalid_port(self, get_school):
        get_school.return_value = self.school
        request = self.factory.post("/messages/channels/email/save/", {
            "provider": "smtp", "host": "smtp.example.test", "port": "not-a-port",
            "username": "notices@example.test", "password": "smtp-secret",
            "use_tls": "on", "is_enabled": "on",
        })
        request.user = self.admin
        request.session = {}
        request._messages = FallbackStorage(request)
        response = views.save_channel_configuration(request, "email")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.ChannelConfiguration.objects.filter(
            school=self.school, channel="email"
        ).exists())

    @patch("messaging.providers.EmailBackend")
    def test_smtp_connection_test_opens_and_closes_without_sending(self, backend_class):
        from messaging.providers import test_provider_connection
        backend = backend_class.return_value
        config = self._config("email", "smtp", {
            "host": "smtp.example.test", "username": "school@example.test",
            "password": "private", "port": 587, "use_tls": True,
        })
        result = test_provider_connection(config)
        backend.open.assert_called_once()
        backend.close.assert_called_once()
        self.assertIn("No email was sent", result)

    @patch("messaging.providers.requests.get")
    def test_meta_connection_checks_phone_number_metadata(self, get):
        from messaging.providers import test_provider_connection
        response = get.return_value
        response.raise_for_status.return_value = None
        config = self._config("whatsapp", "meta", {
            "access_token": "secret-token", "phone_number_id": "12345",
            "api_version": "v23.0",
        })
        result = test_provider_connection(config)
        self.assertIn("No WhatsApp message was sent", result)
        self.assertIn("Bearer secret-token", get.call_args.kwargs["headers"]["Authorization"])
        self.assertEqual(get.call_args.kwargs["timeout"], 10)

    @patch("messaging.providers.requests.get")
    def test_twilio_connection_checks_account_authentication(self, get):
        from messaging.providers import test_provider_connection
        response = get.return_value
        response.raise_for_status.return_value = None
        config = self._config("sms", "twilio", {
            "account_sid": "AC" + "1" * 32, "auth_token": "secret-token",
        })
        result = test_provider_connection(config)
        self.assertIn("No SMS was sent", result)
        self.assertEqual(get.call_args.kwargs["auth"], ("AC" + "1" * 32, "secret-token"))

    def test_connection_test_endpoint_is_admin_only_and_does_not_send(self):
        from messaging.models import ChannelConfiguration
        config = self._config("email", "smtp", {
            "host": "smtp.example.test", "username": "school@example.test",
            "password": "secret",
        })
        request = self.factory.post(
            f"/messages/channels/email/test/",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        request.user = self.admin
        with patch("messaging.views.get_default_school", return_value=self.school), \
             patch("messaging.providers.test_provider_connection", return_value="SMTP connection succeeded. No email was sent.") as test:
            response = views.test_channel_connection(request, "email")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(json.loads(response.content)["ok"])
        test.assert_called_once_with(config)

    @patch("messaging.providers.requests.post")
    def test_twilio_delivery_posts_message_and_returns_provider_sid(self, post):
        from messaging.providers import send_provider_message
        response = post.return_value
        response.raise_for_status.return_value = None
        response.json.return_value = {"sid": "SM" + "2" * 32}
        config = self._config("sms", "twilio", {
            "account_sid": "AC" + "1" * 32, "auth_token": "test-token",
        })
        config.sender_identity = "+263771111111"
        from messaging.models import MessageTemplate
        template = MessageTemplate(school=self.school, name="SMS", channel="sms", body="Notice")
        result = send_provider_message(config, "+263772222222", template)
        self.assertEqual(result, "SM" + "2" * 32)
        self.assertEqual(post.call_args.kwargs["data"]["To"], "+263772222222")

    @patch("messaging.providers.requests.post")
    def test_meta_delivery_uses_approved_template_and_returns_message_id(self, post):
        from messaging.providers import send_provider_message
        response = post.return_value
        response.raise_for_status.return_value = None
        response.json.return_value = {"messages": [{"id": "wamid.test-123"}]}
        config = self._config("whatsapp", "meta", {
            "access_token": "test-token", "phone_number_id": "12345",
            "api_version": "v23.0", "template_name": "school_notice",
            "language_code": "en",
        })
        from messaging.models import MessageTemplate
        template = MessageTemplate(school=self.school, name="Draft", channel="whatsapp", body="Not sent as free text")
        result = send_provider_message(config, "263772222222", template)
        self.assertEqual(result, "wamid.test-123")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["type"], "template")
        self.assertEqual(payload["template"]["name"], "school_notice")

    @patch("django.core.mail.EmailMessage")
    @patch("messaging.providers.EmailBackend")
    def test_smtp_delivery_uses_saved_sender_and_template(self, backend_class, email_class):
        from messaging.providers import send_provider_message
        config = self._config("email", "smtp", {
            "host": "smtp.example.test", "username": "school@example.test",
            "password": "test-password", "port": 587, "use_tls": True,
        })
        config.sender_identity = "notices@example.test"
        from messaging.models import MessageTemplate
        template = MessageTemplate(school=self.school, name="Email", channel="email", subject="School notice", body="Notice")
        email_class.return_value.send.return_value = 1
        self.assertEqual(send_provider_message(config, "parent@example.test", template), "")
        email_class.assert_called_once_with(
            subject="School notice", body="Notice",
            from_email="notices@example.test", to=["parent@example.test"],
            connection=backend_class.return_value,
        )
        email_class.return_value.send.assert_called_once_with(fail_silently=False)


class CommunicationConsentTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Consent School", subdomain="consent-school",
            email="consent@example.test", status="active",
        )
        self.admin = get_user_model().objects.create_user(
            username="consent-admin", password="test-password"
        )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True
        )
        from messaging.models import MessageTemplate
        self.template = MessageTemplate.objects.create(
            school=self.school, name="Parent notice", channel="email",
            subject="School update", body="A school update.",
            created_by=self.admin,
        )
        self.client.force_login(self.admin)
        from core.services import ensure_core_modules, install_module, activate_module
        ensure_core_modules(self.school)
        install_module(school=self.school, module_key="communication", actor=self.admin)
        activate_module(school=self.school, module_key="communication", actor=self.admin)

    @patch("messaging.views.get_default_school")
    def test_communication_centre_renders_guided_channel_fields(self, get_school):
        get_school.return_value = self.school
        response = self.client.get("/messages/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="access_token"')
        self.assertContains(response, 'name="phone_number_id"')
        self.assertContains(response, 'name="host"')
        self.assertContains(response, 'name="password"')
        self.assertNotContains(response, 'name="credentials"')

    @patch("audittrail.services.record_event")
    @patch("messaging.views.get_default_school")
    def test_campaign_remains_blocked_and_records_missing_consent(self, get_school, record_event):
        from messaging.models import MessageCampaign, MessageDelivery
        get_school.return_value = self.school
        response = self.client.post("/messages/campaigns/create/", {
            "title": "Term update", "template": self.template.pk,
            "recipients": "parent@example.test",
        })
        self.assertEqual(response.status_code, 302)
        campaign = MessageCampaign.objects.get(school=self.school, title="Term update")
        self.assertEqual(campaign.status, "blocked")
        self.assertEqual(MessageDelivery.objects.filter(campaign=campaign).count(), 0)
        self.assertEqual(record_event.call_args.kwargs["changes"]["missing_consent_count"], 1)

    @patch("audittrail.services.record_event")
    @patch("messaging.views.get_default_school")
    def test_campaign_with_consent_is_still_blocked_until_dispatch_approval(self, get_school, record_event):
        from messaging.models import CommunicationConsent, MessageCampaign, MessageDelivery
        get_school.return_value = self.school
        CommunicationConsent.objects.create(
            school=self.school, channel="email", recipient="parent@example.test",
            is_granted=True, consent_source="Signed parent form",
            recorded_by=self.admin,
        )
        response = self.client.post("/messages/campaigns/create/", {
            "title": "Consented term update", "template": self.template.pk,
            "recipients": "parent@example.test",
        })
        self.assertEqual(response.status_code, 302)
        campaign = MessageCampaign.objects.get(school=self.school, title="Consented term update")
        self.assertEqual(campaign.status, "blocked")
        self.assertEqual(MessageDelivery.objects.filter(campaign=campaign).count(), 0)
        self.assertEqual(record_event.call_args.kwargs["changes"]["missing_consent_count"], 0)

    @patch("audittrail.services.record_event")
    @patch("messaging.views.get_default_school")
    def test_administrator_can_revoke_recorded_consent(self, get_school, record_event):
        from messaging.models import CommunicationConsent
        get_school.return_value = self.school
        CommunicationConsent.objects.create(
            school=self.school, channel="email", recipient="parent@example.test",
            is_granted=True, consent_source="Portal opt-in", recorded_by=self.admin,
        )
        response = self.client.post("/messages/consent/save/", {
            "channel": "email", "recipient": "parent@example.test",
            "consent_source": "Parent withdrew permission",
        })
        self.assertEqual(response.status_code, 302)
        consent = CommunicationConsent.objects.get(
            school=self.school, channel="email", recipient="parent@example.test"
        )
        self.assertFalse(consent.is_granted)


class ConversationWorkflowTests(TestCase):
    def setUp(self):
        from core.services import activate_module, ensure_core_modules, install_module
        self.school = School.objects.create(
            name="Chat School", subdomain="chat-school", email="chat@example.test", status="active",
        )
        ensure_core_modules(self.school)
        install_module(school=self.school, module_key="communication")
        activate_module(school=self.school, module_key="communication")
        self.teacher = self.member("chat-teacher", "teacher")
        self.parent = self.member("chat-parent", "parent")
        self.student = self.member("chat-student", "student")
        from academics.models import ParentStudentLink, Student
        child = Student.objects.create(
            user=self.student, school=self.school, school_user=self.student.school_memberships.get(),
            admission_number="CHAT-1", gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=self.parent.school_memberships.get(), student=child,
        )

    def member(self, username, role):
        user = get_user_model().objects.create_user(username=username)
        SchoolUser.objects.create(user=user, school=self.school, role=role, is_active=True)
        return user

    def test_direct_chat_uses_responsive_phone_style_layout(self):
        conversation = Conversation.objects.create(school=self.school)
        conversation.participants.add(self.teacher, self.parent)
        self.client.force_login(self.teacher)
        response = self.client.get(f"/messages/{conversation.pk}/")
        self.assertContains(response, 'class="chat-shell"')
        self.assertContains(response, 'class="chat-stream"')
        self.assertContains(response, 'class="chat-composer-inner"')
        self.assertContains(response, "100dvh")

    def test_teacher_finds_a_parent_writes_and_receives_a_reply(self):
        self.client.force_login(self.teacher)
        page = self.client.get("/messages/", {"to": "chat-parent"})
        self.assertEqual([person.user for person in page.context["recipients"]], [self.parent])
        self.client.post(f"/messages/start/{self.parent.pk}/")
        conversation = Conversation.objects.get()
        chat = f"/messages/{conversation.pk}/"
        self.client.post(chat, {"body": "Please call the school"})

        self.client.force_login(self.parent)
        self.assertTrue(self.client.get("/messages/").context["conversations"][0].has_unread)
        self.assertContains(self.client.get(chat), "Please call the school")
        self.assertFalse(self.client.get("/messages/").context["conversations"][0].has_unread)
        self.client.post(chat, {"body": "I will"})

        self.client.force_login(self.teacher)
        self.assertTrue(self.client.get("/messages/").context["conversations"][0].has_unread)
        self.assertContains(self.client.get(chat), "I will")

    def test_families_can_only_write_to_staff(self):
        self.client.force_login(self.parent)
        page = self.client.get("/messages/", {"to": "chat"})
        self.assertEqual([person.user for person in page.context["recipients"]], [self.teacher])
        self.assertEqual(self.client.post(f"/messages/start/{self.student.pk}/").status_code, 403)

    def test_read_only_member_is_not_offered_a_reply_box(self):
        conversation = Conversation.objects.create(school=self.school)
        conversation.participants.add(self.teacher, self.student)
        self.client.force_login(self.student)
        response = self.client.get(f"/messages/{conversation.pk}/")
        self.assertNotContains(response, 'id="chatForm"')
        self.assertContains(response, "your account cannot send messages")

    def test_invalid_last_message_number_is_ignored(self):
        conversation = Conversation.objects.create(school=self.school)
        conversation.participants.add(self.teacher, self.parent)
        self.client.force_login(self.teacher)
        self.assertEqual(
            self.client.get(f"/messages/{conversation.pk}/messages/", {"last_id": "abc"}).status_code, 200
        )

    def test_live_messages_are_never_inserted_as_html(self):
        conversation = Conversation.objects.create(school=self.school)
        conversation.participants.add(self.teacher, self.parent)
        self.client.force_login(self.teacher)
        html = self.client.get(f"/messages/{conversation.pk}/").content.decode()
        self.assertIn("body.textContent = msg.body", html)
        self.assertNotIn("msgEl.innerHTML", html)
