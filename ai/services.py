"""Provider gateway and safe, report-builder-backed AI helpers."""
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from core.permissions import has_school_permission
from core.utils import get_default_school
from reports.models import ReportDefinition


REPORT_KEYWORDS = {
    "students": ("student register", "student list", "student report", "enrolment report", "enrollment report"),
    "attendance": ("attendance", "absentee", "absence"),
    "fee_invoices": ("fee invoice", "outstanding fees", "fees outstanding", "fee balance", "invoice report"),
    "fee_payments": ("fee payment", "payments received", "collections report", "receipts report"),
    "results": ("academic performance", "exam results", "examination results", "marks report", "results report"),
    "transport_allocations": ("transport allocation", "transport register", "transport students"),
    "transport_runs": ("transport runs", "daily runs"),
    "transport_maintenance": ("vehicle maintenance", "transport maintenance"),
    "hostel_residents": ("hostel residents", "resident register", "boarding residents"),
    "hostel_roll_calls": ("hostel roll call", "boarding roll call"),
    "hostel_leave_passes": ("hostel leave", "leave passes"),
    "hostel_visitors": ("hostel visitors", "visitor register"),
    "hostel_inspections": ("hostel inspection", "boarding inspection"),
    "library_copies": ("library books", "book copies", "library catalogue"),
    "library_loans": ("library loans", "books borrowed", "circulation report"),
    "library_reservations": ("library reservations", "book reservations"),
    "inventory_assets": ("inventory assets", "asset register", "asset report"),
    "inventory_stocktakes": ("stocktake", "stock take", "stock variance"),
    "canteen_sales": ("canteen sales", "meal sales", "pos sales"),
}


DATA_QUESTION_KEYWORDS = {
    "students": ("student", "enrolment", "enrollment", "learner"),
    "attendance": ("attendance", "absent", "absence", "present", "late"),
    "fee_invoices": ("fee", "invoice", "outstanding", "unpaid", "arrears", "balance"),
    "fee_payments": ("collection", "receipt", "payment received"),
    "results": ("exam", "result", "marks", "grades", "performance", "subject"),
    "transport_allocations": ("transport", "bus", "route"),
    "hostel_residents": ("hostel", "boarding", "resident"),
    "library_loans": ("library", "loan", "borrowed", "overdue book"),
    "inventory_assets": ("inventory", "asset", "stock"),
    "canteen_sales": ("canteen", "meal sales"),
}


def detect_report_request(message):
    text = (message or "").lower()
    if not any(word in text for word in ("report", "generate", "export", "download", "register", "summary")):
        return None
    matches = []
    for report_type, phrases in REPORT_KEYWORDS.items():
        score = max((len(phrase) for phrase in phrases if phrase in text), default=0)
        if score:
            matches.append((score, report_type))
    return max(matches)[1] if matches else None


def detect_report_requests(message):
    """Return every supported report explicitly requested in one chat message."""
    text = (message or "").lower()
    if not any(word in text for word in ("report", "generate", "export", "download", "register", "summary")):
        return []
    matches = []
    for report_type, phrases in REPORT_KEYWORDS.items():
        if any(phrase in text for phrase in phrases):
            matches.append(report_type)
    # Avoid duplicate datasets while preserving the report catalogue order.
    return list(dict.fromkeys(matches))


def detect_data_question(message):
    text = (message or "").lower()
    matches = []
    for report_type, phrases in DATA_QUESTION_KEYWORDS.items():
        score = max((len(phrase) for phrase in phrases if phrase in text), default=0)
        if score:
            matches.append((score, report_type))
    return max(matches)[1] if matches else None


def _prompt_filters(prompt, report_type):
    date_from = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", prompt)
    date_to = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", prompt[date_from.end():]) if date_from else None
    filters = {
        "date_from": date_from.group(1) if date_from else "",
        "date_to": date_to.group(1) if date_to else "",
    }
    if report_type == "fee_invoices" and any(term in prompt.lower() for term in ("outstanding", "unpaid", "balance due", "arrears")):
        filters["outstanding_only"] = "1"
    return filters


def _report_rows(request, report_type, prompt=""):
    from reports.report_builder_views import REPORTS, _rows, _accessible_campus_ids

    school = get_default_school()
    if school is None or not has_school_permission(request.user, "reports", "read", school):
        raise PermissionDenied("Your role is not allowed to analyse school reports.")
    spec = REPORTS.get(report_type)
    if not spec:
        raise PermissionDenied("That dataset is not available in the Report Builder.")
    definition = ReportDefinition(
        school=school, name=f"AI context: {spec['label']}", report_type=report_type,
        columns=list(spec["fields"]), filters=_prompt_filters(prompt, report_type),
        page_size="A4", orientation="landscape",
    )
    labels, rows = _rows(definition, school, campus_ids=_accessible_campus_ids(request, school))
    return school, spec, labels, rows, definition.filters


def _aggregate_context(labels, rows, filters):
    """Summarise records without sending names, phone numbers or row-level PII to the model."""
    summary = {"record_count": len(rows), "filters": filters, "field_summaries": {}}
    for index, label in enumerate(labels):
        sensitive_label = any(token in label.lower() for token in ("name", "phone", "admission", "barcode", "notes", "marked by", "visitor"))
        if sensitive_label:
            continue
        values = [str(row[index]) for row in rows if index < len(row) and row[index] not in (None, "")]
        if not values:
            continue
        if len(set(values)) <= 12:
            counts = {}
            for value in values:
                counts[value] = counts.get(value, 0) + 1
            summary["field_summaries"][label] = counts
        elif all(re.fullmatch(r"-?\d+(\.\d+)?", value.replace(",", "")) for value in values[:100]):
            numbers = [float(value.replace(",", "")) for value in values]
            summary["field_summaries"][label] = {
                "total": round(sum(numbers), 2),
                "average": round(sum(numbers) / len(numbers), 2),
                "minimum": min(numbers),
                "maximum": max(numbers),
            }
    return summary


def build_school_data_context(request, report_type, prompt):
    school, spec, labels, rows, filters = _report_rows(request, report_type, prompt)
    summary = _aggregate_context(labels, rows, filters)
    return {
        "school": school.name,
        "dataset": spec["label"],
        "data": summary,
        "instruction": "These are live aggregates from the user's authorised school/campus scope. Do not infer beyond them or claim that missing fields were measured.",
    }


def create_report_for_chat(request, report_type, prompt):
    """Create a saved Report Builder definition, using its existing scoped dataset."""
    from reports.report_builder_views import REPORTS, _accessible_campus_ids

    school = get_default_school()
    if school is None or not has_school_permission(request.user, "reports", "export", school):
        raise PermissionDenied("Your role is not allowed to export school reports.")
    spec = REPORTS.get(report_type)
    if not spec:
        raise PermissionDenied("That report is not available through the current Report Builder.")
    filters = _prompt_filters(prompt, report_type)
    name = f"AI {spec['label']} {date.today().isoformat()} {filters['date_from'] or 'all'}-{filters['date_to'] or 'all'}"
    definition, _ = ReportDefinition.objects.update_or_create(
        school=school, name=name,
        defaults={
            "report_type": report_type, "columns": list(spec["fields"]),
            "filters": filters, "page_size": "A4", "orientation": "landscape",
            "accent_color": "#2563EB", "created_by": request.user,
        },
    )
    from reports.report_builder_views import _rows
    labels, rows = _rows(definition, school, campus_ids=_accessible_campus_ids(request, school))
    return {
        "id": definition.pk, "label": spec["label"], "row_count": len(rows),
        "columns": labels, "date_from": filters["date_from"], "date_to": filters["date_to"],
        "excel_url": reverse("reports:builder_excel", kwargs={"pk": definition.pk}),
        "pdf_url": reverse("reports:builder_pdf", kwargs={"pk": definition.pk}),
        "builder_url": reverse("reports:builder") + f"?report={definition.pk}",
    }


def request_completion(messages):
    """Call the configured provider; credentials are deployment settings, not school data."""
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("The AI provider is not configured. Add OPENROUTER_API_KEY to the AcademiaLink deployment environment.")
    model = os.environ.get("ACADEMIALINK_AI_MODEL", "openai/gpt-4o-mini").strip()
    payload = json.dumps({
        "model": model, "messages": messages, "temperature": 0.2, "max_tokens": 900,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions", data=payload,
        headers={
            "Authorization": f"Bearer {api_key}", "Content-Type": "application/json",
            "HTTP-Referer": os.environ.get("ACADEMIALINK_PUBLIC_URL", "https://academialink-staging.onrender.com"),
            "X-Title": "AcademiaLink AI",
        }, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=35) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace")
        raise RuntimeError(f"The AI provider returned HTTP {exc.code}. {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("AcademiaLink could not reach the AI provider. Please try again later.") from exc
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("The AI provider returned an empty response.")
    return choices[0].get("message", {}).get("content", "").strip()
