import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from schools.models import SchoolUser
from .models import AIWorkspaceAccess, AIConversation, AIMessage
from .services import create_report_for_chat, detect_report_request, request_completion


def _owner_context(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    is_owner = request.user.is_superuser or (
        membership is not None and membership.role in {"admin", "headmaster"}
    )
    if not is_owner:
        raise PermissionDenied("The AI Assistant is currently available to the school owner or an authorised school administrator.")
    access, _ = AIWorkspaceAccess.objects.get_or_create(school=school)
    return school, access


@login_required
def assistant(request):
    school, access = _owner_context(request)
    conversations = AIConversation.objects.filter(school=school, user=request.user)[:20]
    conversation_id = request.GET.get("conversation")
    conversation = None
    if conversation_id:
        conversation = get_object_or_404(
            AIConversation, pk=conversation_id, school=school, user=request.user
        )
    elif conversations and request.GET.get("new") != "1":
        conversation = conversations[0]
    if request.method == "POST":
        if access.status != "approved":
            messages.error(request, "AI access must be approved by BC Labs before you can chat.")
            return redirect("ai:assistant")
        prompt = (request.POST.get("message") or "").strip()
        if not prompt:
            messages.warning(request, "Enter a question for AcademiaLink AI.")
            return redirect("ai:assistant")
        if not conversation:
            conversation = AIConversation.objects.create(
                school=school, user=request.user,
                title=prompt[:70] or "New conversation",
            )
        AIMessage.objects.create(conversation=conversation, role="user", content=prompt)
        report_type = detect_report_request(prompt)
        if report_type:
            try:
                report = create_report_for_chat(request, report_type, prompt)
                answer = (
                    f"I generated the {report['label']} using the school's Report Builder and your permitted campus scope. "
                    f"The report contains {report['row_count']} records."
                )
                if report["date_from"] or report["date_to"]:
                    answer += f" Date filters: {report['date_from'] or 'earliest'} to {report['date_to'] or 'latest'}."
                answer += f"\n\n[Open report]({report['builder_url']}) · [Download Excel]({report['excel_url']}) · [Download PDF]({report['pdf_url']})."
                AIMessage.objects.create(
                    conversation=conversation, role="assistant", content=answer,
                    metadata={"report": report},
                )
            except Exception as exc:
                AIMessage.objects.create(
                    conversation=conversation, role="assistant",
                    content=f"I could not generate that report: {exc}",
                )
        else:
            history = list(conversation.messages.order_by("-created_at")[:12])
            history.reverse()
            provider_messages = [{
                "role": "system",
                "content": (
                    f"You are AcademiaLink AI, the school management assistant for {school.name}. "
                    "The user is an authorised school owner/administrator. Your autonomy is recommendation-only: "
                    "never claim to execute actions, edit records, approve items, send messages, or change settings. "
                    "Explain uncertainty, do not invent school statistics, and direct report requests to the central report generator. "
                    "If the user asks for a report, state that you can generate supported report types from the Report Builder."
                ),
            }]
            provider_messages.extend({"role": item.role, "content": item.content} for item in history)
            try:
                answer = request_completion(provider_messages)
            except RuntimeError as exc:
                answer = str(exc)
            AIMessage.objects.create(conversation=conversation, role="assistant", content=answer)
        conversation.save(update_fields=["updated_at"])
        return redirect(f"/ai/?conversation={conversation.pk}")

    return render(request, "ai/assistant.html", {
        "school": school,
        "access": access,
        "conversations": conversations,
        "conversation": conversation,
        "chat_messages": conversation.messages.all() if conversation else [],
    })


@login_required
@require_POST
def request_access(request):
    school, access = _owner_context(request)
    if access.status in {"pending", "approved"}:
        messages.info(request, "An AI access request is already pending or access is already approved.")
        return redirect("ai:assistant")
    access.status = "pending"
    access.requested_by = request.user
    access.requested_at = timezone.now()
    access.approved_by = None
    access.approved_at = None
    access.review_note = ""
    access.save()
    messages.success(request, "Your AcademiaLink AI access request has been sent to BC Labs for approval.")
    return redirect("ai:assistant")
