from core.utils import get_default_school
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse, Http404
from django.contrib import messages
from .models import Conversation, Message, ChannelConfiguration, MessageTemplate, MessageCampaign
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
    membership = _active_school_membership(request.user, school)
    return render(request, "messaging/list.html", {
        "conversations": visible_conversations,
        "channels": channels,
        "templates": templates,
        "campaigns": campaigns,
        "can_manage_communication": request.user.is_superuser or membership.role in {"admin", "headmaster"},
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
    })


@login_required
@require_POST
def start_conversation(request, user_id):
    """Start or resume a conversation with another active member of this school."""
    school = get_default_school()
    _active_school_membership(request.user, school)
    active_user_ids = SchoolUser.objects.filter(
        school=school, is_active=True
    ).values_list("user_id", flat=True)
    other_user = get_object_or_404(User, pk=user_id, pk__in=active_user_ids)
    if other_user.pk == request.user.pk:
        raise Http404("You cannot start a conversation with yourself.")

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
    if last_id:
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
