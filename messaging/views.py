import json
from core.permissions import has_school_permission
from core.utils import get_default_school
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse, Http404
from django.contrib import messages
from django.db.models import Q
from .models import Conversation, Message, ChannelConfiguration, MessageTemplate, MessageCampaign, MessageDelivery, CommunicationConsent
from schools.models import SchoolUser


def _active_school_membership(user, school):
    if school is None:
        raise PermissionDenied("No school workspace is selected.")
    membership = SchoolUser.objects.filter(
        user=user, school=school, is_active=True
    ).first()
    if membership is None:
        raise PermissionDenied("You are not an active member of this school.")
    return membership


def _conversation_for_member(request, conversation_id, school):
    """Return a conversation only when every participant is an active school member."""
    _active_school_membership(request.user, school)
    conversation = get_object_or_404(
        Conversation.objects.filter(school=school, participants=request.user),
        pk=conversation_id,
    )
    active_user_ids = SchoolUser.objects.filter(
        school=school, is_active=True
    ).values_list("user_id", flat=True)
    if conversation.participants.exclude(pk__in=active_user_ids).exists():
        raise Http404("Conversation participants are not all active members of this school.")
    return conversation


FAMILY_ROLES = {"parent", "student"}


def _can_write_to(membership, other):
    """Families may write to school staff, never to other families or students."""
    return membership.role not in FAMILY_ROLES or other.role not in FAMILY_ROLES


def _can_compose(request, school):
    from configcenter.services import get_effective_setting
    return has_school_permission(request.user, "communication", "create", school) and bool(
        get_effective_setting(key="communication.allow_direct_messaging", school=school)[0]
    )


def _search_recipients(request, school, membership, term):
    """Find active members this person may start a conversation with."""
    people = SchoolUser.objects.filter(school=school, is_active=True).exclude(
        user=request.user
    ).select_related("user")
    if membership.role in FAMILY_ROLES:
        people = people.exclude(role__in=FAMILY_ROLES)
    for word in term.split():
        people = people.filter(
            Q(user__first_name__icontains=word) | Q(user__last_name__icontains=word)
            | Q(user__username__icontains=word) | Q(user__email__iexact=word)
        )
    return people.order_by("user__last_name", "user__first_name", "user__username")[:20]


@login_required
def conversation_list(request):
    """List conversations only when all participants belong to the current school."""
    school = get_default_school()
    _active_school_membership(request.user, school)
    conversations = request.user.conversations.filter(
        school=school
    ).prefetch_related("participants", "messages")
    active_user_ids = SchoolUser.objects.filter(
        school=school, is_active=True
    ).values_list("user_id", flat=True)
    visible_conversations = []
    for conv in conversations:
        if conv.participants.exclude(pk__in=active_user_ids).exists():
            continue
        conv.other_participant = conv.participants.exclude(id=request.user.id).first()
        conv.has_unread = conv.messages.filter(is_read=False).exclude(sender=request.user).exists()
        visible_conversations.append(conv)

    channels = {item.channel: item for item in ChannelConfiguration.objects.filter(school=school)}
    templates = MessageTemplate.objects.filter(school=school)
    campaigns = MessageCampaign.objects.filter(school=school).select_related("template", "created_by")[:20]
    for campaign in campaigns:
        campaign.has_failed_deliveries = campaign.deliveries.filter(status="failed").exists()
    consents = CommunicationConsent.objects.filter(school=school)[:100]
    membership = _active_school_membership(request.user, school)
    can_compose = _can_compose(request, school)
    recipient_search = request.GET.get("to", "").strip()[:80]
    return render(request, "messaging/list.html", {
        "can_compose": can_compose,
        "recipient_search": recipient_search,
        "recipients": _search_recipients(request, school, membership, recipient_search)
        if can_compose and recipient_search else [],
        "conversations": visible_conversations,
        "channels": channels,
        "templates": templates,
        "campaigns": campaigns,
        "consents": consents,
        "can_manage_communication": request.user.is_superuser or membership.role in {"admin", "headmaster"},
        "external_channels": [("whatsapp", "WhatsApp", "bi-whatsapp"), ("sms", "SMS", "bi-chat-square-text"), ("email", "Email", "bi-envelope")],
        "channel_settings": [("whatsapp", "WhatsApp Business", "e.g. Meta WhatsApp Cloud API"), ("sms", "SMS gateway", "e.g. configured SMS provider"), ("email", "Email provider", "e.g. SMTP provider")],
    })


@login_required
def chat_view(request, conversation_id):
    """View and send messages within the user's active school."""
    school = get_default_school()
    conversation = _conversation_for_member(request, conversation_id, school)

    if request.method == "POST":
        from configcenter.services import get_effective_setting
        if not bool(get_effective_setting(
            key="communication.allow_direct_messaging", school=school
        )[0]):
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse(
                    {"status": "error", "error": "Direct messaging is disabled by the school."},
                    status=403,
                )
            messages.error(request, "Direct messaging is disabled by the school.")
            return redirect("messaging:list")
        body = request.POST.get("body", "").strip()
        if body:
            Message.objects.create(
                conversation=conversation,
                sender=request.user,
                body=body[:10000],
            )
            conversation.save()
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"status": "ok"})
            return redirect("messaging:chat", conversation_id=conversation.id)

    chat_messages = conversation.messages.all()
    conversation.messages.exclude(sender=request.user).update(is_read=True)
    other_participant = conversation.participants.exclude(id=request.user.id).first()

    return render(request, "messaging/chat.html", {
        "conversation": conversation,
        "chat_messages": chat_messages,
        "other_participant": other_participant,
        "other_membership": SchoolUser.objects.filter(
            user=other_participant, school=school
        ).first(),
        "can_reply": _can_compose(request, school),
    })


@login_required
@require_POST
def start_conversation(request, user_id):
    """Start or resume a conversation with another active member of this school."""
    school = get_default_school()
    membership = _active_school_membership(request.user, school)
    active_user_ids = SchoolUser.objects.filter(
        school=school, is_active=True
    ).values_list("user_id", flat=True)
    other_user = get_object_or_404(User, pk=user_id, pk__in=active_user_ids)
    if other_user.pk == request.user.pk:
        raise Http404("You cannot start a conversation with yourself.")
    if not _can_write_to(membership, SchoolUser.objects.get(user=other_user, school=school)):
        raise PermissionDenied("You can only send messages to school staff.")

    from configcenter.services import get_effective_setting
    if not bool(get_effective_setting(
        key="communication.allow_direct_messaging", school=school
    )[0]):
        messages.error(request, "Direct messaging is disabled by the school.")
        return redirect("messaging:list")

    conversation = Conversation.objects.filter(
        school=school, participants=request.user
    ).filter(participants=other_user).first()
    if conversation is None:
        conversation = Conversation.objects.create(school=school)
        conversation.participants.add(request.user, other_user)

    return redirect("messaging:chat", conversation_id=conversation.id)


@login_required
def get_messages_ajax(request, conversation_id):
    """Poll messages only from a conversation fully contained in the active school."""
    school = get_default_school()
    conversation = _conversation_for_member(request, conversation_id, school)
    last_id = request.GET.get("last_id")
    new_messages = conversation.messages.all()
    if last_id and last_id.isdigit():
        new_messages = new_messages.filter(id__gt=last_id)

    data = []
    for msg in new_messages:
        data.append({
            "id": msg.id,
            "sender": msg.sender.get_full_name() or msg.sender.username,
            "sender_id": msg.sender.id,
            "body": msg.body,
            "created_at": msg.created_at.strftime("%H:%M"),
            "is_me": msg.sender == request.user,
        })

    new_messages.exclude(sender=request.user).update(is_read=True)
    return JsonResponse({"messages": data})


def _communication_admin(request, school):
    membership = _active_school_membership(request.user, school)
    if not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
        raise PermissionDenied("Only school administrators can manage communication settings.")


@login_required
@require_POST
def save_channel_configuration(request, channel):
    if channel not in {"whatsapp", "sms", "email"}:
        raise Http404("Unknown communication channel.")
    school = get_default_school()
    _communication_admin(request, school)
    provider = request.POST.get("provider", "").strip()[:80]
    sender = request.POST.get("sender_identity", "").strip()[:180]
    enabled = request.POST.get("is_enabled") == "on"
    # Do not create a persisted channel row until all submitted settings pass
    # validation. In particular, a malformed SMTP port must leave no empty
    # configuration behind.
    config = ChannelConfiguration.objects.filter(school=school, channel=channel).first()
    if config is None:
        config = ChannelConfiguration(school=school, channel=channel)

    # Structured fields are preferred; retain the previous secret when a password
    # field is intentionally left blank. Legacy JSON input remains supported.
    raw_credentials = request.POST.get("credentials", "").strip()
    if raw_credentials:
        try:
            credentials = json.loads(raw_credentials)
        except (TypeError, ValueError):
            messages.error(request, "Credentials could not be read. Check the JSON format.")
            return redirect("messaging:list")
        if not isinstance(credentials, dict):
            messages.error(request, "Credentials must be a valid settings object.")
            return redirect("messaging:list")
    else:
        try:
            credentials = json.loads(config.get_credentials() or "{}")
        except (TypeError, ValueError):
            credentials = {}
        if channel == "email":
            for key in ("host", "username"):
                value = request.POST.get(key, "").strip()
                if value:
                    credentials[key] = value
            password = request.POST.get("password", "").strip()
            if password:
                credentials["password"] = password
            try:
                credentials["port"] = int(request.POST.get("port") or credentials.get("port") or 587)
            except (TypeError, ValueError):
                messages.error(request, "Enter a valid SMTP port number.")
                return redirect("messaging:list")
            if not 1 <= credentials["port"] <= 65535:
                messages.error(request, "SMTP port must be between 1 and 65535.")
                return redirect("messaging:list")
            credentials["use_tls"] = request.POST.get("use_tls") == "on"
            credentials["use_ssl"] = request.POST.get("use_ssl") == "on"
            credentials["from_email"] = sender or credentials.get("from_email", "")
        elif channel == "whatsapp":
            for key in ("access_token", "phone_number_id", "template_name", "language_code", "api_version"):
                value = request.POST.get(key, "").strip()
                if value:
                    credentials[key] = value
            credentials.setdefault("api_version", "v23.0")
            credentials.setdefault("language_code", "en")
            credentials["admissions_portal_body_url_parameter"] = (
                request.POST.get("admissions_portal_body_url_parameter") == "on"
            )
        elif channel == "sms":
            for key in ("account_sid", "auth_token"):
                value = request.POST.get(key, "").strip()
                if value:
                    credentials[key] = value

    required = {
        "email": ("host", "username", "password"),
        "whatsapp": ("access_token", "phone_number_id", "template_name"),
        "sms": ("account_sid", "auth_token"),
    }[channel]
    missing = [key for key in required if not credentials.get(key)]
    if channel == "sms" and not sender:
        missing.append("sender_identity (Twilio number)")
    if enabled and (not provider or missing):
        messages.error(
            request,
            "Complete the required " + channel.title() + " settings before enabling this channel. Missing: "
            + (", ".join(missing) if missing else "provider name") + ".",
        )
        return redirect("messaging:list")
    if channel == "email":
        if not credentials.get("port"):
            credentials["port"] = 587
        if credentials.get("use_tls") and credentials.get("use_ssl"):
            messages.error(request, "Choose STARTTLS or SSL for email, not both.")
            return redirect("messaging:list")
    config.provider = provider
    config.sender_identity = sender
    config.is_enabled = enabled
    config.updated_by = request.user
    if credentials:
        config.set_credentials(json.dumps(credentials))
    config.save()
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="update", module="communication",
        summary="Updated " + config.get_channel_display() + " channel configuration",
        obj=config, request=request,
        changes={"provider": provider, "sender_identity": sender, "enabled": enabled,
                 "credentials_updated": bool(credentials)},
    )
    messages.success(request, "Channel settings saved securely. Test the connection before sending messages.")
    return redirect("messaging:list")


@login_required
@require_POST
def create_message_template(request):
    school = get_default_school()
    _communication_admin(request, school)
    name = request.POST.get("name", "").strip()
    channel = request.POST.get("channel", "").strip()
    subject = request.POST.get("subject", "").strip()
    body = request.POST.get("body", "").strip()
    if channel not in {"whatsapp", "sms", "email"} or not name or not body:
        messages.error(request, "Choose a channel and enter a template name and body.")
        return redirect("messaging:list")
    if len(name) > 120 or len(body) > 10000 or len(subject) > 180:
        messages.error(request, "The template exceeds the allowed length.")
        return redirect("messaging:list")
    if channel == "email" and not subject:
        messages.error(request, "Email templates require a subject.")
        return redirect("messaging:list")
    template, created = MessageTemplate.objects.get_or_create(
        school=school, name=name, channel=channel,
        defaults={"subject": subject, "body": body, "created_by": request.user})
    if not created:
        template.subject = subject
        template.body = body
        template.is_active = True
        template.save(update_fields=["subject", "body", "is_active", "updated_at"])
    messages.success(request, "Message template saved.")
    return redirect("messaging:list")


@login_required
@require_POST
def save_communication_consent(request):
    school = get_default_school()
    _communication_admin(request, school)
    channel = request.POST.get("channel", "").strip()
    recipient = request.POST.get("recipient", "").strip()
    source = request.POST.get("consent_source", "").strip()[:180]
    granted = request.POST.get("is_granted") == "on"
    if channel not in {"whatsapp", "sms", "email"} or not recipient or len(recipient) > 254 or any(ord(ch) < 32 for ch in recipient):
        messages.error(request, "Enter a valid channel and recipient.")
        return redirect("messaging:list")
    if granted and not source:
        messages.error(request, "Record where or how the recipient gave consent.")
        return redirect("messaging:list")
    consent, _ = CommunicationConsent.objects.update_or_create(
        school=school, channel=channel, recipient=recipient,
        defaults={"is_granted": granted, "consent_source": source, "recorded_by": request.user},
    )
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="update", module="communication",
        summary=("Granted" if granted else "Revoked") + " " + channel + " consent for " + recipient,
        obj=consent, request=request,
        changes={"channel": channel, "recipient": recipient, "consent_granted": granted, "source": source},
    )
    messages.success(request, "Recipient consent record updated.")
    return redirect("messaging:list")


@login_required
@require_POST
def create_campaign(request):
    school = get_default_school()
    _communication_admin(request, school)
    try:
        template = MessageTemplate.objects.get(
            pk=request.POST.get("template"), school=school, is_active=True)
    except (MessageTemplate.DoesNotExist, ValueError, TypeError):
        messages.error(request, "Choose an active template belonging to this school.")
        return redirect("messaging:list")
    title = request.POST.get("title", "").strip()[:160]
    recipients = list(dict.fromkeys(
        line.strip() for line in request.POST.get("recipients", "").splitlines()
        if line.strip()))
    if not title or not recipients or len(recipients) > 500:
        messages.error(request, "Enter a title and between 1 and 500 recipient addresses.")
        return redirect("messaging:list")
    if any(len(item) > 254 or any(ord(ch) < 32 for ch in item) for item in recipients):
        messages.error(request, "One or more recipient addresses are invalid or too long.")
        return redirect("messaging:list")
    consented = set(CommunicationConsent.objects.filter(
        school=school, channel=template.channel, recipient__in=recipients, is_granted=True
    ).values_list("recipient", flat=True))
    missing_consent = [recipient for recipient in recipients if recipient not in consented]
    # Campaigns remain blocked until an authorised administrator explicitly
    # approves dispatch; consent alone is not dispatch authorisation.
    campaign = MessageCampaign.objects.create(
        school=school, title=title, channel=template.channel, template=template,
        recipients=recipients, created_by=request.user, status="blocked")
    from audittrail.services import record_event
    record_event(school=school, actor=request.user, action="create", module="communication",
        summary="Prepared " + template.get_channel_display() + " campaign: " + title,
        obj=campaign, request=request,
        changes={"channel": template.channel, "recipient_count": len(recipients),
                 "status": campaign.status, "missing_consent_count": len(missing_consent)})
    if missing_consent:
        messages.warning(request, f"Campaign saved but {len(missing_consent)} recipient(s) lack recorded consent. No messages were sent.")
    else:
        messages.success(request, "Campaign saved. It remains blocked until dispatch approval is granted.")
    return redirect("messaging:list")


@login_required
@require_POST
def send_campaign(request, campaign_id):
    """Send an explicitly confirmed campaign in safe, bounded batches."""
    school = get_default_school()
    _communication_admin(request, school)
    if request.POST.get("confirm_send") != "on":
        messages.error(request, "Tick the confirmation box to authorise this campaign send.")
        return redirect("messaging:list")
    campaign = get_object_or_404(
        MessageCampaign.objects.select_related("template"), pk=campaign_id, school=school
    )
    if campaign.status in {"sent", "sending"}:
        messages.info(request, "This campaign is already complete or currently being processed.")
        return redirect("messaging:list")
    consented = set(CommunicationConsent.objects.filter(
        school=school, channel=campaign.channel, recipient__in=campaign.recipients,
        is_granted=True,
    ).values_list("recipient", flat=True))
    missing = [recipient for recipient in campaign.recipients if recipient not in consented]
    if missing:
        campaign.status = "blocked"
        campaign.save(update_fields=["status", "updated_at"])
        messages.error(request, f"Sending blocked: {len(missing)} recipient(s) do not have current consent.")
        return redirect("messaging:list")
    config = get_object_or_404(
        ChannelConfiguration, school=school, channel=campaign.channel, is_enabled=True
    )
    from .providers import ProviderConfigurationError, test_provider_connection, send_provider_message
    try:
        test_provider_connection(config)
    except ProviderConfigurationError as exc:
        campaign.status = "blocked"
        campaign.save(update_fields=["status", "updated_at"])
        messages.error(request, f"Provider connection failed. No messages were sent. {exc}")
        return redirect("messaging:list")
    claimed = MessageCampaign.objects.filter(
        pk=campaign.pk, school=school
    ).exclude(status__in=["sent", "sending"]).update(status="sending")
    if not claimed:
        messages.info(request, "Another request is already processing this campaign. Refresh the page before continuing.")
        return redirect("messaging:list")
    if request.POST.get("retry_failed") == "on":
        campaign.deliveries.filter(status="failed").update(
            status="pending", error_message="", provider_reference=""
        )
    for recipient in campaign.recipients:
        MessageDelivery.objects.get_or_create(campaign=campaign, recipient=recipient)
    pending = list(
        MessageDelivery.objects.filter(campaign=campaign, status="pending").order_by("id")[:50]
    )
    if not pending:
        failed_total = campaign.deliveries.filter(status="failed").count()
        campaign.status = "partial" if failed_total else "sent"
        campaign.save(update_fields=["status", "updated_at"])
        messages.info(request, "No pending recipients remain. Failed deliveries are listed in campaign history.")
        return redirect("messaging:list")
    campaign.status = "sending"
    campaign.save(update_fields=["status", "updated_at"])
    sent_count = failed_count = 0
    for delivery in pending:
        try:
            reference = send_provider_message(config, delivery.recipient, campaign.template)
            delivery.status = "sent"
            delivery.provider_reference = reference or ""
            delivery.error_message = ""
            sent_count += 1
        except ProviderConfigurationError as exc:
            delivery.status = "failed"
            delivery.error_message = str(exc)[:500]
            failed_count += 1
        except Exception:
            delivery.status = "failed"
            delivery.error_message = "Unexpected provider error. Check the provider dashboard before retrying."
            failed_count += 1
        delivery.save(update_fields=["status", "provider_reference", "error_message", "updated_at"])
    remaining = campaign.deliveries.filter(status="pending").count()
    failed_total = campaign.deliveries.filter(status="failed").count()
    campaign.status = "queued" if remaining else ("partial" if failed_total else "sent")
    campaign.save(update_fields=["status", "updated_at"])
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="update", module="communication",
        summary=f"Sent campaign batch: {campaign.title}", obj=campaign, request=request,
        changes={"sent_this_batch": sent_count, "failed_this_batch": failed_count,
                 "remaining": remaining, "campaign_status": campaign.status},
    )
    if remaining:
        messages.success(request, f"Batch complete: {sent_count} sent, {failed_count} failed. {remaining} recipients remain; confirm again to continue.")
    else:
        messages.success(request, f"Campaign processing complete: {sent_count} sent, {failed_count} failed. Check delivery history for details.")
    return redirect("messaging:list")


@login_required
@require_POST
def test_channel_connection(request, channel):
    """Authenticate with the configured provider without sending a message."""
    if channel not in {"whatsapp", "sms", "email"}:
        raise Http404("Unknown communication channel.")
    school = get_default_school()
    _communication_admin(request, school)
    config = get_object_or_404(ChannelConfiguration, school=school, channel=channel)
    from .providers import ProviderConfigurationError, test_provider_connection
    try:
        message = test_provider_connection(config)
    except ProviderConfigurationError as exc:
        return JsonResponse({"ok": False, "message": str(exc)}, status=400)
    return JsonResponse({"ok": True, "message": message})
