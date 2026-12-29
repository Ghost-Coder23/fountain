import csv
import io
import json
from pathlib import Path

from openpyxl import load_workbook
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.db.models import Sum, Count
from django.views.decorators.http import require_POST
from django.db import transaction

from core.utils import get_default_school
from core.permissions import has_school_permission
from .knowledge import build_product_knowledge_context
from schools.models import SchoolUser
from .models import AIWorkspaceAccess, AIProviderCredential, AIConversation, AIMessage, AIUsageEvent, AIImportBatch
from .student_imports import prepare_student_roster, create_student_roster
from .staff_imports import prepare_staff_roster, create_staff_roster
from .services import (
    build_school_data_context, create_report_for_chat, detect_data_questions, require_ai_dataset_permission,
    detect_report_request, detect_report_requests, get_max_response_tokens, request_completion,
)



def _normalise_header(value):
    return "_".join(str(value or "").strip().lower().replace("-", " ").replace("/", " ").split())


def _read_import_file(uploaded):
    if uploaded.size > 5 * 1024 * 1024:
        raise ValueError("Files must be 5 MB or smaller.")
    extension = Path(uploaded.name).suffix.lower()
    if extension == ".csv":
        try:
            rows = list(csv.reader(io.StringIO(uploaded.read().decode("utf-8-sig"))))
        except UnicodeDecodeError as exc:
            raise ValueError("The CSV must use UTF-8 encoding.") from exc
    elif extension == ".xlsx":
        try:
            workbook = load_workbook(uploaded, read_only=True, data_only=True)
            worksheet = workbook.active
            if (worksheet.max_row and worksheet.max_row > 501) or (worksheet.max_column and worksheet.max_column > 100):
                workbook.close()
                raise ValueError("A single import is limited to 500 data rows and 100 columns.")
            rows = [list(row) for row in worksheet.iter_rows(values_only=True)]
            workbook.close()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The Excel file could not be read. Save it as a valid .xlsx workbook and try again.") from exc
    else:
        raise ValueError("Upload a .csv or .xlsx spreadsheet.")
    rows = [row for row in rows if any(value not in (None, "") for value in row)]
    if len(rows) < 2:
        raise ValueError("The spreadsheet needs a header row and at least one data row.")
    if len(rows) > 501:
        raise ValueError("A single import is limited to 500 data rows.")
    if len(rows[0]) > 100:
        raise ValueError("A single import is limited to 100 columns.")
    headers = [_normalise_header(value) for value in rows[0]]
    if not any(headers):
        raise ValueError("The spreadsheet header row is empty.")
    records = []
    for raw in rows[1:]:
        record = {}
        for index, header in enumerate(headers):
            if header and index < len(raw) and raw[index] is not None:
                value = raw[index]
                if hasattr(value, "isoformat"):
                    value = value.isoformat()
                record[header] = str(value).strip()
        if any(record.values()):
            records.append(record)
    return headers, records


def _prepare_import_records(headers, rows, school=None):
    if ({"email", "work_email", "staff_email"} & set(headers)) and ({"role", "staff_role"} & set(headers)) and ({"first_name", "given_name"} & set(headers)) and ({"last_name", "surname", "family_name"} & set(headers)):
        if school is None:
            raise ValueError("A school workspace is required to validate a staff roster.")
        return prepare_staff_roster(headers, rows, school)
    if ({"admission_number", "admission_no", "student_number"} & set(headers)) and ({"first_name", "given_name"} & set(headers)) and ({"last_name", "surname", "family_name"} & set(headers)):
        if school is None:
            raise ValueError("A school workspace is required to validate a student roster.")
        return prepare_student_roster(headers, rows, school)
    subject_name_keys = ("subject_name", "subject", "name")
    level_name_keys = ("class_level", "class_level_name", "grade_level", "grade", "level", "level_name", "class_name", "class")
    subject_key = next((key for key in subject_name_keys if key in headers), None)
    level_key = next((key for key in level_name_keys if key in headers), None)
    if subject_key and (subject_key != "name" or "code" in headers or "subject_code" in headers):
        target = "subjects"
        name_key = subject_key
    elif level_key or ("name" in headers and ("stage" in headers or "education_stage" in headers)):
        target = "class_levels"
        name_key = level_key or "name"
    else:
        raise ValueError("I couldn't safely identify this file as an Academic Subjects or Class / Grade Levels import. Rename the relevant column to Subject Name, Grade, Class Level or Level, then upload again.")
    prepared = []
    for index, row in enumerate(rows, start=2):
        name = (row.get(name_key) or "").strip()
        if not name:
            raise ValueError(f"Row {index} has no value in the {name_key.replace('_', ' ')} column.")
        if target == "subjects":
            prepared.append({
                "name": name[:100],
                "code": (row.get("subject_code") or row.get("code") or "")[:20],
                "description": (row.get("description") or "")[:2000],
            })
        else:
            stage = (row.get("education_stage") or row.get("stage") or "other").strip().lower().replace(" ", "_")
            if stage not in {"early_years", "primary", "secondary", "other"}:
                stage = "other"
            try:
                order = int(row.get("order") or row.get("sequence") or index - 1)
            except (TypeError, ValueError):
                order = index - 1
            prepared.append({"name": name[:50], "education_stage": stage, "order": order})
    return target, prepared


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

def _assistant_context(request):
    """Allow chat for roles granted AI access while keeping provider controls admin-only."""
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if (membership is None and not request.user.is_superuser) or not has_school_permission(request.user, "ai", "access", school):
        raise PermissionDenied("Your school role does not allow access to AcademiaLink AI.")
    access, _ = AIWorkspaceAccess.objects.get_or_create(school=school)
    return school, access




AI_MODULE_CONTEXT_ALIASES = {
    "results": "examinations",
    "hr": "hr-payroll",
    "basic_finance": "basic-finance",
    "finance": "accounting",
    "analytics": "reports",
    "messaging": "communication",
    "audittrail": "audit",
    "configcenter": "settings",
    "schools": "students",
}


def _resolve_ai_module_context(module_key):
    """Return a safe, catalogue-backed module key and label for contextual AI."""
    from core.permissions import MODULES
    key = (module_key or "").strip().lower()
    key = AI_MODULE_CONTEXT_ALIASES.get(key, key)
    item = next((module for module in MODULES if module["key"] == key), None)
    return (key, item["label"]) if item else ("", "")


@login_required
def assistant(request):
    school, access = _assistant_context(request)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    context_module, context_module_label = _resolve_ai_module_context(
        request.POST.get("context_module") or request.GET.get("module")
    )
    conversations = AIConversation.objects.filter(school=school, user=request.user)[:20]
    conversation_id = request.GET.get("conversation")
    conversation = None
    if conversation_id:
        conversation = get_object_or_404(AIConversation, pk=conversation_id, school=school, user=request.user)
    elif (
        conversations
        and request.GET.get("new") != "1"
        and request.GET.get("embedded") != "1"
    ):
        conversation = conversations[0]
    if request.method == "POST":
        if not access.provider_is_configured and not access.provider_credentials.filter(is_active=True).exists():
            messages.error(request, "AI is not connected yet. An authorised administrator can add provider keys in the separate Provider Settings tab.")
            return redirect("ai:assistant")
        uploaded = request.FILES.get('data_file')
        if uploaded and not request.user.is_superuser and (membership is None or membership.role not in {"admin", "headmaster"}):
            raise PermissionDenied("File imports are available only to school administrators.")
        prompt = (request.POST.get("message") or "").strip()
        if uploaded and not prompt:
            prompt = 'Please analyse this uploaded school data file and recommend the correct destination and any data-quality issues.'
        if not prompt:
            messages.warning(request, "Enter a question for AcademiaLink AI.")
            return redirect("ai:assistant")
        created_conversation = False
        if not conversation:
            conversation = AIConversation.objects.create(
                school=school, user=request.user, title=prompt[:70] or "New conversation",
            )
            created_conversation = True
        upload_context = None
        import_batch = None
        if uploaded:
            try:
                headers, raw_rows = _read_import_file(uploaded)
                target, prepared_rows = _prepare_import_records(headers, raw_rows, school=school)
                import_batch = AIImportBatch.objects.create(
                    school=school, conversation=conversation, created_by=request.user,
                    file_name=uploaded.name[:255], target_module=target, records=prepared_rows,
                )
                upload_context = {
                    'file_name': uploaded.name, 'destination': import_batch.get_target_module_display(),
                    'source_headers': headers, 'row_count': len(prepared_rows), 'sample': (prepared_rows[:8] if target not in {'students', 'staff'} else []), 'personal_data_protected': target in {'students', 'staff'},
                }
            except ValueError as exc:
                if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                    return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
                messages.error(request, str(exc))
                return redirect('ai:assistant')
        user_content = prompt + (f"\n[Uploaded file: {uploaded.name}]" if uploaded else "")
        AIMessage.objects.create(conversation=conversation, role="user", content=user_content)
        report_types = detect_report_requests(prompt) if not uploaded and (membership is None or membership.role not in {"student", "parent"}) else []
        if report_types:
            generated_reports = []
            failures = []
            for report_type in report_types:
                try:
                    generated_reports.append(create_report_for_chat(request, report_type, prompt))
                except Exception as exc:
                    failures.append(f"{report_type}: {exc}")
            if generated_reports:
                answer = "Your report is ready." if len(generated_reports) == 1 else f"Your {len(generated_reports)} reports are ready."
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
            membership = SchoolUser.objects.filter(
                user=request.user, school=school, is_active=True
            ).first()
            role_label = membership.get_role_display() if membership else "platform administrator"
            product_context = build_product_knowledge_context(
                school=school, prompt=prompt, user=request.user,
                context_module=context_module,
            )
            system_prompt = (
                f"You are AcademiaLink AI, the product and workflow assistant for {school.name}, built by BC Labs. "
                f"You are assisting a signed-in school user with role: {role_label}. "
                "You have access to the reviewed AcademiaLink product guide and the live module catalogue supplied below. "
                "Use this product knowledge to explain what modules do and guide users through supported workflows. "
                "Give clear numbered steps, prerequisites, expected outcomes and safe troubleshooting advice. "
                "Distinguish available, installed, inactive, in-development and planned modules exactly as supplied. "
                "Never invent screens, buttons, menu items, routes, settings, integrations or features. "
                "If the exact workflow is not documented, say so and give only the verified high-level guidance. "
                "Respect the signed-in user's permissions; a module permission statement is not permission to reveal its records. "
                "Your autonomy is strictly recommendation-only. Never claim to edit records, approve items, send messages, publish results, or change settings. "
                "Use supplied authorised school data as the only source for school-specific numeric or record claims. "
                "When live data context is supplied, answer the actual question using those figures rather than giving only navigation steps or generic advice. "
                "Start with a concise answer, then show the relevant totals, counts, categories or period-by-period comparisons that support it. "
                "State the dataset, currency where applicable, date range and campus scope when those details are present in the context. "
                "For attendance, explain present, absent and late patterns only when those measures are supplied. "
                "For fees, distinguish invoiced amounts, payments received and outstanding balances; never treat one as another. "
                "For examinations, compare results only across the classes, subjects and periods actually represented in the data. "
                "For HR and payroll, respect the supplied aggregate-only scope and never expose individual staff pay, identifiers or contract details. "
                "For financial questions, analyse the supplied monthly_trend series using actual values, direction and percentage changes where available; identify the strongest and weakest months only when present. "
                "Do not invent missing months, causes, forecasts, benchmarks or currency conversions. "
                "If a dataset is empty, too short or missing the requested measure, say exactly what cannot be established instead of filling the gap. "
                "If no authorised data context is supplied, explain that the school-specific figure cannot be verified. "
                "Never infer or disclose student, parent or staff personal details from aggregate data. "
                "Explain uncertainty and keep consequential decisions with authorised humans."
            )
            if membership and membership.role in {"student", "parent"}:
                system_prompt += (
                    " This account may receive product help and narrowly scoped personal portal information "
                    "when an authorised personal data context is explicitly supplied. Never retrieve or disclose "
                    "school-wide datasets, another learner's records, another parent's linked children, private "
                    "teacher notes, draft/unapproved marks, or unrelated family information. If no authorised "
                    "personal context is supplied, say that the information cannot be verified and direct the "
                    "user to their own portal."
                )
            if context_module:
                system_prompt += (
                    f" The user opened this conversation from the {context_module_label} module. "
                    "Keep explanations and recommendations relevant to that module where appropriate. "
                    "The current page and its individual records are not automatically visible to you; "
                    "never claim to have inspected a specific screen, record, or field unless that information "
                    "is explicitly included in the authorised data context supplied with this request."
                )
            provider_messages = [{"role": "system", "content": system_prompt}]
            provider_messages.append({
                "role": "system",
                "content": "AcademiaLink product knowledge and current module state:\n" + product_context,
            })
            if upload_context:
                provider_messages.append({
                    'role': 'system',
                    'content': 'The authorised administrator uploaded a school spreadsheet. Explain the proposed destination and field mapping, identify limitations, and remind the administrator that no records are written until they confirm. Do not claim that the import has happened. For student roster files, the application deliberately withholds all student personal data from the AI provider; only column names and row count are shared. Spreadsheet metadata (JSON): ' + json.dumps(upload_context, default=str),
                })
            data_types = detect_data_questions(prompt)
            denied_dataset = None
            for data_type in data_types:
                try:
                    require_ai_dataset_permission(request, data_type, "read")
                    context = build_school_data_context(request, data_type, prompt)
                    provider_messages.append({
                        "role": "system",
                        "content": (
                            "Authorised personal portal context (linked learner records only): "
                            if membership and membership.role in {"student", "parent"}
                            else "Authorised live school data context (aggregate only): "
                        ) + __import__("json").dumps(context, default=str),
                    })
                except PermissionDenied:
                    denied_dataset = data_type
                    break
                except Exception as exc:
                    provider_messages.append({
                        "role": "system",
                        "content": f"The {data_type} dataset could not be accessed for this question. Do not guess figures from it.",
                    })
            if denied_dataset:
                answer = (
                    "I can't access that school information because your current role does not have "
                    "the required permission. You can ask an authorised school administrator to review "
                    "your access. I have not retrieved or shared the requested records."
                )
                AIMessage.objects.create(conversation=conversation, role="assistant", content=answer)
            else:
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
            if import_batch:
                assistant_message = conversation.messages.filter(role='assistant').order_by('-created_at').first()
                if assistant_message:
                    assistant_message.metadata = {
                        **(assistant_message.metadata or {}),
                        'import_draft': {
                            'id': import_batch.pk, 'file_name': import_batch.file_name,
                            'target_label': import_batch.get_target_module_display(),
                            'row_count': len(import_batch.records), 'preview': import_batch.records[:5],
                            'confirm_url': f'/ai/imports/{import_batch.pk}/confirm/',
                        },
                    }
                    assistant_message.save(update_fields=['metadata'])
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
                "conversation_url": (
                    f"/ai/?conversation={conversation.pk}&embedded=1&module={context_module}"
                    if request.GET.get("embedded") == "1"
                    else f"/ai/?conversation={conversation.pk}"
                ),
                "created_conversation": created_conversation,
                "messages_html": messages_html,
            })
        return redirect(f"/ai/?conversation={conversation.pk}")

    initial_prompt = request.GET.get("prompt", "")
    return render(request, "ai/assistant.html", {
        "school": school, "access": access, "provider_is_configured": access.provider_is_configured or access.provider_credentials.filter(is_active=True).exists(), "conversations": conversations,
        "conversation": conversation, "chat_messages": conversation.messages.all() if conversation else [],
        "initial_prompt": initial_prompt, "context_module": context_module,
        "context_module_label": context_module_label,
        "can_manage_ai": request.user.is_superuser or (
            membership is not None and membership.role in {"admin", "headmaster"}
        ),
    })



@login_required
@require_POST
def confirm_import(request, batch_id):
    school, _access = _owner_context(request)
    batch = get_object_or_404(
        AIImportBatch, pk=batch_id, school=school, created_by=request.user, status="draft"
    )
    from academics.models import ClassLevel, Subject
    created = 0
    with transaction.atomic():
        if batch.target_module == "subjects":
            for row in batch.records:
                if Subject.objects.filter(school=school, name__iexact=row["name"]).exists():
                    continue
                Subject.objects.create(
                    school=school, name=row["name"], code=row.get("code", ""),
                    description=row.get("description", ""),
                )
                created += 1
        elif batch.target_module == "class_levels":
            for row in batch.records:
                if ClassLevel.objects.filter(school=school, name__iexact=row["name"]).exists():
                    continue
                ClassLevel.objects.create(
                    school=school, name=row["name"],
                    education_stage=row.get("education_stage", "other"),
                    order=int(row.get("order") or 0),
                )
                created += 1
        elif batch.target_module == "students":
            created = create_student_roster(batch, request.user)
        elif batch.target_module == "staff":
            created = create_staff_roster(batch)
        else:
            raise PermissionDenied("This import destination is not supported.")
        batch.status = "imported"
        batch.imported_count = created
        batch.imported_at = timezone.now()
        batch.save(update_fields=["status", "imported_count", "imported_at"])
        AIMessage.objects.create(
            conversation=batch.conversation, role="assistant",
            content=f"Import completed after your confirmation. {created} new {batch.get_target_module_display().lower()} record(s) were added. Existing matching records were skipped.",
            metadata={"import_result": {"created": created, "target": batch.target_module}},
        )
    if batch.conversation_id:
        for prior_message in batch.conversation.messages.filter(role="assistant"):
            metadata = prior_message.metadata or {}
            draft = metadata.get("import_draft") or {}
            if str(draft.get("id")) == str(batch.pk):
                draft["imported"] = True
                draft.pop("confirm_url", None)
                metadata["import_draft"] = draft
                metadata["import_result"] = {"created": created, "target": batch.target_module}
                prior_message.metadata = metadata
                prior_message.save(update_fields=["metadata"])
    success_message = f"Imported {created} records. Existing matching records were skipped."
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        messages_html = render_to_string(
            "ai/_message_list.html",
            {"chat_messages": batch.conversation.messages.all() if batch.conversation_id else []},
            request=request,
        )
        return JsonResponse({
            "ok": True,
            "message": success_message,
            "conversation_id": batch.conversation_id,
            "messages_html": messages_html,
        })
    messages.success(request, success_message)
    if batch.conversation_id:
        return redirect(f"/ai/?conversation={batch.conversation_id}")
    return redirect("ai:assistant")


@login_required
@require_POST
def save_ai_settings(request):
    school, access = _owner_context(request)
    provider = (request.POST.get('provider_name') or 'openrouter').strip().lower()
    provider_models = {
        'openrouter': 'openai/gpt-4o-mini',
        'openai': 'gpt-4o-mini',
        'groq': 'openai/gpt-oss-20b',
        'anthropic': 'claude-haiku-5-5',
        'gemini': 'gemini-2.0-flash',
    }
    if provider not in provider_models:
        messages.error(request, 'Choose a supported AI provider.')
        return redirect('ai:settings')

    raw_key = (request.POST.get('provider_api_key') or '').strip()
    model = (request.POST.get('provider_model') or provider_models[provider]).strip()
    clearing_key = request.POST.get('clear_provider_key') == 'on'
    if len(model) > 120 or not model:
        messages.error(request, 'Enter a valid model identifier (maximum 120 characters).')
        return redirect('ai:settings')
    if clearing_key:
        access.set_provider_api_key('')
        access.status = 'not_requested'
        access.provider_name = provider
        access.provider_model = model
        access.requested_by = None
        access.requested_at = None
        access.approved_by = None
        access.approved_at = None
        access.review_note = ''
        access.save()
        messages.success(request, 'The saved AI provider key was removed.')
        return redirect('ai:settings')

    if provider != access.provider_name and not raw_key:
        messages.error(request, 'Enter an API key for the provider you selected. Keys are not shared between providers.')
        return redirect('ai:settings')
    if raw_key and len(raw_key) < 20:
        messages.error(request, 'That API key looks too short. Check it and try again.')
        return redirect('ai:settings')

    # Test proposed credentials and model before replacing a working saved key.
    candidate_key = raw_key
    if not candidate_key:
        try:
            candidate_key = access.get_provider_api_key()
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect('ai:settings')
    if not candidate_key:
        messages.error(request, 'Enter an API key before connecting your AI provider.')
        return redirect('ai:settings')

    candidate = AIWorkspaceAccess(provider_name=provider, provider_model=model)
    candidate.set_provider_api_key(candidate_key)
    try:
        request_completion([{"role": "user", "content": "Reply with OK only."}], candidate)
    except RuntimeError as exc:
        messages.error(
            request,
            f'AI connection failed. Your saved settings were not changed. {str(exc)[:500]}',
        )
        return redirect('ai:settings')

    if raw_key:
        access.set_provider_api_key(raw_key)
    access.provider_name = provider
    access.provider_model = model
    access.status = 'approved'
    access.requested_by = None
    access.requested_at = None
    access.approved_by = None
    access.approved_at = None
    access.review_note = ''
    access.save()
    messages.success(
        request,
        'AI provider connected successfully. Your encrypted key is saved; opening AI Assistant.',
    )
    return redirect('ai:assistant')


@login_required
def ai_settings(request):
    school, access = _owner_context(request)
    defaults = {'openrouter': 'openai/gpt-4o-mini', 'openai': 'gpt-4o-mini', 'groq': 'openai/gpt-oss-20b', 'anthropic': 'claude-haiku-5-5', 'gemini': 'gemini-2.0-flash'}
    return render(request, 'ai/settings.html', {
        'school': school, 'access': access,
        'provider_model': access.provider_model or defaults.get(access.provider_name, defaults['openrouter']),
        'provider_credentials': access.provider_credentials.all(),
        'provider_defaults': defaults,
    })


@login_required
@require_POST
def add_provider_credential(request):
    school, access = _owner_context(request)
    defaults = {
        "openrouter": "openai/gpt-4o-mini", "openai": "gpt-4o-mini",
        "groq": "openai/gpt-oss-20b", "anthropic": "claude-haiku-5-5",
        "gemini": "gemini-2.0-flash", "deepseek": "deepseek-chat",
    }
    provider = (request.POST.get("provider") or "").strip().lower()
    model = (request.POST.get("model") or defaults.get(provider, "")).strip()
    raw_key = (request.POST.get("api_key") or "").strip()
    if provider not in defaults or not model or len(model) > 120 or len(raw_key) < 20:
        messages.error(request, "Choose a supported provider, enter a valid model and provide its API key.")
        return redirect("ai:settings")
    candidate = AIWorkspaceAccess(provider_name=provider, provider_model=model)
    candidate.set_provider_api_key(raw_key)
    try:
        request_completion([{"role": "user", "content": "Reply with OK only."}], candidate)
    except RuntimeError as exc:
        messages.error(request, f"Provider test failed; no key was saved. {str(exc)[:400]}")
        return redirect("ai:settings")
    credential = AIProviderCredential(workspace=access, provider=provider, model=model,
        priority=(access.provider_credentials.count() + 1) * 10, is_active=True)
    credential.set_api_key(raw_key)
    credential.save()
    access.status = "approved"
    access.save(update_fields=["status", "updated_at"])
    messages.success(request, f"{provider.title()} connected and added to the automatic fallback pool.")
    return redirect("ai:settings")


@login_required
@require_POST
def remove_provider_credential(request, credential_id):
    school, access = _owner_context(request)
    credential = get_object_or_404(AIProviderCredential, pk=credential_id, workspace=access)
    credential.delete()
    messages.success(request, "The provider key was removed from the fallback pool.")
    return redirect("ai:settings")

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
