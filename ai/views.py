from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.db.models import Sum, Count
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from schools.models import SchoolUser
from .models import AIWorkspaceAccess, AIConversation, AIMessage, AIUsageEvent
from .services import (
    build_school_data_context, create_report_for_chat, detect_data_question,
    detect_report_request, detect_report_requests, get_max_response_tokens, request_completion,
)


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
        raise PermissionDenied("The AI Assistant is available to the school owner or an authorised school administrator.")
    access, _ = AIWorkspaceAccess.objects.get_or_create(school=school)
    return school, access


@login_required
def assistant(request):
    school, access = _owner_context(request)
    conversations = AIConversation.objects.filter(school=school, user=request.user)[:20]
    conversation_id = request.GET.get("conversation")
    conversation = None
    if conversation_id:
        conversation = get_object_or_404(AIConversation, pk=conversation_id, school=school, user=request.user)
    elif conversations and request.GET.get("new") != "1":
        conversation = conversations[0]
    if request.method == "POST":
        if not access.provider_is_configured:
            messages.error(request, "Connect your school's OpenRouter token in AI Settings before using the assistant.")
            return redirect("ai:settings")
        prompt = (request.POST.get("message") or "").strip()
        if not prompt:
            messages.warning(request, "Enter a question for AcademiaLink AI.")
            return redirect("ai:assistant")
        created_conversation = False
        if not conversation:
            conversation = AIConversation.objects.create(
                school=school, user=request.user, title=prompt[:70] or "New conversation",
            )
            created_conversation = True
        AIMessage.objects.create(conversation=conversation, role="user", content=prompt)
        report_types = detect_report_requests(prompt)
        if report_types:
            generated_reports = []
            failures = []
            for report_type in report_types:
                try:
                    generated_reports.append(create_report_for_chat(request, report_type, prompt))
                except Exception as exc:
                    failures.append(f"{report_type}: {exc}")
            if generated_reports:
                answer = "I generated " + str(len(generated_reports)) + " report(s) using the Report Builder and your permitted campus scope."
                details = []
                for item in generated_reports:
                    if item.get("summary"):
                        details.append(f"{item['label']}: {item['summary']}")
                    elif item.get("row_count") is not None:
                        details.append(f"{item['label']}: {item['row_count']} records")
                if details:
                    answer += " " + "; ".join(details) + "."
                if failures:
                    answer += " Some requested reports could not be generated: " + "; ".join(failures)
                AIMessage.objects.create(
                    conversation=conversation, role="assistant", content=answer,
                    metadata={"reports": generated_reports},
                )
            else:
                AIMessage.objects.create(
                    conversation=conversation, role="assistant",
                    content="I could not generate the requested reports: " + "; ".join(failures),
                )
        else:
            history = list(conversation.messages.order_by("-created_at")[:12])
            history.reverse()
            system_prompt = (
                f"You are AcademiaLink AI for {school.name}. You are assisting an authorised school owner/administrator. "
                "Your autonomy is recommendation-only. Never claim to edit records, approve items, send messages, or change settings. "
                "Use supplied school data aggregates as the only source for school-specific numeric claims. "
                "Never infer student names, phone numbers, or private details from aggregate data. "
                "If no school data context is supplied, say that you cannot verify the requested school-specific figure. "
                "Explain uncertainty and recommend actions for a human to review."
            )
            provider_messages = [{"role": "system", "content": system_prompt}]
            data_type = detect_data_question(prompt)
            if data_type:
                try:
                    context = build_school_data_context(request, data_type, prompt)
                    provider_messages.append({
                        "role": "system",
                        "content": "Authorised live school data context (aggregate only): " + __import__("json").dumps(context, default=str),
                    })
                except Exception as exc:
                    provider_messages.append({
                        "role": "system",
                        "content": f"School data could not be accessed for this question: {exc}. Do not guess any school-specific figures.",
                    })
            provider_messages.extend({"role": item.role, "content": item.content} for item in history)
            month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            month_tokens = AIUsageEvent.objects.filter(school=school, created_at__gte=month_start).aggregate(total=Sum("total_tokens"))["total"] or 0
            estimated_prompt_tokens = sum(len(str(item.get("content", ""))) for item in provider_messages) // 4
            reserved_tokens = estimated_prompt_tokens + get_max_response_tokens()
            if access.monthly_token_limit and month_tokens + reserved_tokens > access.monthly_token_limit:
                answer = "The school has reached its monthly AI token limit. An AcademiaLink platform administrator can review or adjust the limit."
                AIMessage.objects.create(conversation=conversation, role="assistant", content=answer)
            else:
                try:
                    answer, usage, model = request_completion(provider_messages, access)
                    AIUsageEvent.objects.create(
                        school=school, user=request.user, conversation=conversation, provider=access.provider_name, model=model,
                        prompt_tokens=int(usage.get("prompt_tokens") or 0),
                        completion_tokens=int(usage.get("completion_tokens") or 0),
                        total_tokens=int(usage.get("total_tokens") or 0),
                        provider_cost=usage.get("cost") or None,
                    )
                except RuntimeError as exc:
                    answer = str(exc)
                AIMessage.objects.create(conversation=conversation, role="assistant", content=answer)
        conversation.save(update_fields=["updated_at"])
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            messages_html = render_to_string(
                "ai/_message_list.html",
                {"chat_messages": conversation.messages.all()},
                request=request,
            )
            return JsonResponse({
                "ok": True,
                "conversation_id": conversation.pk,
                "conversation_title": conversation.title,
                "conversation_url": f"/ai/?conversation={conversation.pk}",
                "created_conversation": created_conversation,
                "messages_html": messages_html,
            })
        return redirect(f"/ai/?conversation={conversation.pk}")

    initial_prompt = request.GET.get("prompt", "")
    return render(request, "ai/assistant.html", {
        "school": school, "access": access, "conversations": conversations,
        "conversation": conversation, "chat_messages": conversation.messages.all() if conversation else [],
        "initial_prompt": initial_prompt,
    })


@login_required
@require_POST
def save_ai_settings(request):
    school, access = _owner_context(request)
    provider = (request.POST.get('provider_name') or 'openrouter').strip().lower()
    provider_models = {'openrouter': 'openai/gpt-4o-mini', 'openai': 'gpt-4o-mini', 'anthropic': 'claude-3-5-haiku-latest', 'gemini': 'gemini-2.0-flash'}
    if provider not in provider_models:
        messages.error(request, 'Choose a supported AI provider.')
        return redirect('ai:settings')
    raw_key = (request.POST.get('provider_api_key') or '').strip()
    model = (request.POST.get('provider_model') or provider_models[provider]).strip()
    if len(model) > 120 or not model:
        messages.error(request, 'Enter a valid model identifier (maximum 120 characters).')
        return redirect('ai:settings')
    if provider != access.provider_name and not raw_key:
        messages.error(request, 'Enter an API key for the provider you selected. Keys are not shared between providers.')
        return redirect('ai:settings')
    if request.POST.get('clear_provider_key') == 'on':
        access.set_provider_api_key('')
    elif raw_key:
        if len(raw_key) < 20:
            messages.error(request, 'That API key looks too short. Check it and try again.')
            return redirect('ai:settings')
        access.set_provider_api_key(raw_key)
    access.provider_name = provider
    access.provider_model = model
    access.status = 'approved' if access.provider_is_configured else 'not_requested'
    access.requested_by = None
    access.requested_at = None
    access.approved_by = None
    access.approved_at = None
    access.review_note = ''
    access.save()
    messages.success(request, 'AI settings saved. Your provider key is encrypted and will not be shown again.' if access.provider_is_configured else 'AI provider key removed. Add a key whenever you want to reconnect AI.')
    return redirect('ai:settings')


@login_required
def ai_settings(request):
    school, access = _owner_context(request)
    defaults = {'openrouter': 'openai/gpt-4o-mini', 'openai': 'gpt-4o-mini', 'anthropic': 'claude-3-5-haiku-latest', 'gemini': 'gemini-2.0-flash'}
    return render(request, 'ai/settings.html', {'school': school, 'access': access, 'provider_model': access.provider_model or defaults.get(access.provider_name, defaults['openrouter'])})

@login_required
def usage_dashboard(request):
    school, access = _owner_context(request)
    events = AIUsageEvent.objects.filter(school=school)
    totals = events.aggregate(
        requests=Count("id"), prompt_tokens=Sum("prompt_tokens"),
        completion_tokens=Sum("completion_tokens"), total_tokens=Sum("total_tokens"),
        provider_cost=Sum("provider_cost"),
    )
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_tokens = events.filter(created_at__gte=month_start).aggregate(total=Sum("total_tokens"))["total"] or 0
    return render(request, "ai/usage.html", {
        "school": school, "events": events.select_related("user", "conversation")[:100],
        "totals": totals, "month_tokens": month_tokens,
        "monthly_token_limit": access.monthly_token_limit,
        "remaining_tokens": max(access.monthly_token_limit - month_tokens, 0) if access.monthly_token_limit else None,
    })
