import json

from django.contrib.auth import get_user_model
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
