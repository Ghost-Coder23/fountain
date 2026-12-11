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


def create_report_for_chat(request, report_type, prompt):
    """Create a saved Report Builder definition, using its existing scoped dataset."""
    from reports.report_builder_views import REPORTS, _rows, _accessible_campus_ids
    from django.utils.dateparse import parse_date

    school = get_default_school()
    if school is None or not has_school_permission(request.user, "reports", "export", school):
        raise PermissionDenied("Your role is not allowed to export school reports.")
    spec = REPORTS.get(report_type)
    if not spec:
        raise PermissionDenied("That report is not available through the current Report Builder.")

    date_from = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", prompt)
    date_to = None
    if date_from:
        remainder = prompt[date_from.end():]
        date_to = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", remainder)
    filters = {
        "date_from": date_from.group(1) if date_from else "",
        "date_to": date_to.group(1) if date_to else "",
    }
    if report_type == "fee_invoices" and any(term in prompt.lower() for term in ("outstanding", "unpaid", "balance due")):
        filters["outstanding_only"] = "1"
    name = f"AI {spec['label']} {date.today().isoformat()} {filters['date_from'] or 'all'}-{filters['date_to'] or 'all'}"
    definition, _ = ReportDefinition.objects.update_or_create(
        school=school, name=name,
        defaults={
            "report_type": report_type,
            "columns": list(spec["fields"]),
            "filters": filters,
            "page_size": "A4",
            "orientation": "landscape",
            "accent_color": "#2563EB",
            "created_by": request.user,
        },
    )
    labels, rows = _rows(definition, school, campus_ids=_accessible_campus_ids(request, school))
    return {
        "id": definition.pk,
        "label": spec["label"],
        "row_count": len(rows),
        "columns": labels,
        "date_from": filters["date_from"],
        "date_to": filters["date_to"],
        "excel_url": reverse("reports:builder_excel", kwargs={"pk": definition.pk}),
        "pdf_url": reverse("reports:builder_pdf", kwargs={"pk": definition.pk}),
        "builder_url": reverse("reports:builder") + f"?report={definition.pk}",
    }


def request_completion(messages):
    """Call OpenRouter only when configured; never silently fall back to a fake answer."""
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("AI is approved for this school, but the AI provider is not configured yet. BC Labs must add OPENROUTER_API_KEY to the deployment environment.")
    model = os.environ.get("ACADEMIALINK_AI_MODEL", "openai/gpt-4o-mini").strip()
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 900,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": os.environ.get("ACADEMIALINK_PUBLIC_URL", "https://academialink-staging.onrender.com"),
            "X-Title": "AcademiaLink AI",
        },
        method="POST",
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
