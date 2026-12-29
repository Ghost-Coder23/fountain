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
    "fee_invoices": ("fee invoice", "outstanding fees", "fees outstanding", "fee balance", "invoice report", "fees report", "fee report"),
    "fee_payments": ("fee payment", "payments received", "collections report", "receipts report"),
    "results": ("academic performance", "exam results", "examination results", "marks report", "results report"),
    "transport_allocations": ("transport allocation", "transport register", "transport students", "transport report"),
    "transport_runs": ("transport runs", "daily runs"),
    "transport_maintenance": ("vehicle maintenance", "transport maintenance"),
    "hostel_residents": ("hostel residents", "resident register", "boarding residents", "hostel report"),
    "hostel_roll_calls": ("hostel roll call", "boarding roll call"),
    "hostel_leave_passes": ("hostel leave", "leave passes"),
    "hostel_visitors": ("hostel visitors", "visitor register"),
    "hostel_inspections": ("hostel inspection", "boarding inspection"),
    "library_copies": ("library books", "book copies", "library catalogue"),
    "library_loans": ("library loans", "books borrowed", "circulation report", "library report"),
    "library_reservations": ("library reservations", "book reservations"),
    "inventory_assets": ("inventory assets", "asset register", "asset report", "inventory report"),
    "inventory_stocktakes": ("stocktake", "stock take", "stock variance"),
    "canteen_sales": ("canteen sales", "meal sales", "pos sales", "canteen report"),
    "financial_statements": ("financial statements", "profit and loss", "profit & loss", "balance sheet", "income statement", "finance report", "accounting report", "financial trend", "financial trends", "finance trends", "income trend", "expense trend", "cash flow trend", "revenue trend", "profit trend", "financial performance over time", "monthly income and expenses"),
    "lms_submissions": ("lms submissions", "assignment submissions", "assignment report", "learning management report", "course progress"),
    "lms_quiz_attempts": ("lms quiz", "quiz attempts", "quiz report"),
    "discipline_cases": ("discipline report", "discipline cases", "safeguarding report", "behaviour incidents", "behavior incidents"),
    "hr_employees": ("employee register", "staff register", "employee list", "hr employee report"),
    "hr_contracts": ("employment contracts", "staff contracts", "contract register"),
    "hr_attendance": ("staff attendance report", "employee attendance report"),
    "hr_leave": ("staff leave report", "employee leave report"),
    "hr_overtime": ("staff overtime report", "overtime requests report"),
    "hr_payroll": ("payroll register", "payroll report", "payroll summary"),
    "hr_loans": ("employee loans report", "staff advances report", "loan repayment register"),
}


DATA_QUESTION_KEYWORDS = {
    # Every dataset exposed by the Report Builder has a matching AI data intent.
    "financial_statements": ("financial trend", "financial trends", "finance trend", "finance trends", "income trend", "expense trend", "cash flow trend", "revenue trend", "profit trend", "financial performance over time", "monthly income", "monthly expenses", "monthly income and expenses", "income and expenses"),
    "students": ("student", "enrolment", "enrollment", "learner", "admission register"),
    "attendance": ("attendance", "attendance rate", "absent", "absence", "absenteeism", "present", "late", "punctuality", "class register"),
    "fee_invoices": ("fee", "invoice", "outstanding", "unpaid", "arrears", "balance", "school fees", "overdue invoices", "fees due"),
    "fee_payments": ("collection", "collection rate", "fee collection", "receipt", "payment received", "fees paid", "payments"),
    "results": ("exam", "result", "marks", "grades", "performance", "subject", "academic", "pass rate", "grade average", "subject averages", "average marks"),
    "transport_allocations": ("transport allocation", "bus allocation", "route passenger", "transport students"),
    "transport_runs": ("transport run", "daily run", "bus trip", "vehicle trip"),
    "transport_maintenance": ("vehicle maintenance", "fleet maintenance", "vehicle service", "maintenance cost"),
    "hostel_residents": ("hostel", "boarding", "resident", "bed allocation"),
    "hostel_roll_calls": ("hostel roll call", "boarding attendance", "dormitory attendance"),
    "hostel_leave_passes": ("hostel leave", "leave pass", "boarding leave"),
    "hostel_visitors": ("hostel visitor", "boarding visitor", "visitor register"),
    "hostel_inspections": ("hostel inspection", "boarding inspection", "dormitory inspection"),
    "library_copies": ("library books", "book copies", "library catalogue", "accession register", "book inventory", "books in the library", "books are in the library", "available books"),
    "library_loans": ("library loan", "library circulation", "loan", "borrowed", "overdue book", "book circulation", "books checked out", "books have been checked out", "books issued"),
    "library_reservations": ("library reservation", "book reservation", "reserved books", "books are reserved", "books reserved", "books on hold", "reservation queue"),
    "inventory_assets": ("inventory", "asset", "stock", "reorder", "low stock"),
    "inventory_stocktakes": ("stocktake", "stock take", "stock variance", "physical count"),
    "canteen_sales": ("canteen", "meal sales", "food sales", "pos sales"),
    "lms_submissions": ("lms", "assignment", "submission", "course", "learning management"),
    "lms_quiz_attempts": ("quiz", "quiz attempt", "online test"),
    "discipline_cases": ("discipline", "safeguarding", "behaviour", "behavior", "incident case"),
    "admission_applications": ("admission application", "applications received", "applicants", "admission pipeline"),
    "parent_links": ("parent accounts", "parents linked", "parent student links", "guardians linked"),
    "timetable_entries": ("timetable", "period schedule", "class schedule", "teacher timetable"),
    "supplier_bills": ("supplier bills", "supplier invoices", "vendor bills", "accounts payable"),
    "supplier_payments": ("supplier payments", "payments to suppliers", "pay to suppliers", "vendor payments"),
    "bank_reconciliations": ("bank reconciliation", "reconciled bank", "unreconciled bank"),
    "library_purchase_orders": ("library purchase orders", "books ordered", "library procurement"),
    "notifications": ("my notifications", "unread notifications", "notification summary"),
    "announcements": ("school announcements", "active announcements", "announcements"),
    "audit_events": ("audit trail", "audit events", "who changed", "system activity log"),
    "staff_directory": ("staff", "workforce", "teaching staff", "teachers", "teacher headcount", "staff headcount"),
    "hr_employees": ("employee", "employees", "employee register", "staff register", "employee records", "employee headcount", "hr employees"),
    "hr_contracts": ("employment contracts", "staff contracts", "contract details"),
    "hr_attendance": ("staff attendance", "employee attendance", "staff absences"),
    "hr_leave": ("staff leave", "employee leave", "leave balances"),
    "hr_overtime": ("staff overtime", "overtime requests", "overtime hours"),
    "hr_payroll": ("payroll", "payroll total", "payroll totals", "payslips", "net pay", "gross pay", "salary costs", "salary expenditure", "wage bill"),
    "hr_loans": ("employee loans", "staff advances", "salary advances", "loan repayments"),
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


def detect_data_questions(message):
    """Resolve every explicitly mentioned live-data domain in a question."""
    text = (message or "").lower()
    matches = []
    for report_type, phrases in DATA_QUESTION_KEYWORDS.items():
        score = max((len(phrase) for phrase in phrases if phrase in text), default=0)
        if score:
            matches.append((score, report_type))
    # More specific phrases win; retain deterministic catalogue order for ties.
    matches.sort(key=lambda item: item[0], reverse=True)
    return list(dict.fromkeys(report_type for _score, report_type in matches))


def detect_data_question(message):
    matches = detect_data_questions(message)
    return matches[0] if matches else None



REPORT_PERMISSION_MODULES = {
    "students": "students",
    "attendance": "attendance",
    "fee_invoices": "fees",
    "fee_payments": "fees",
    "results": "examinations",
    "transport_allocations": "transport",
    "transport_runs": "transport",
    "transport_maintenance": "transport",
    "hostel_residents": "hostel",
    "hostel_roll_calls": "hostel",
    "hostel_leave_passes": "hostel",
    "hostel_visitors": "hostel",
    "hostel_inspections": "hostel",
    "library_copies": "library",
    "library_loans": "library",
    "library_reservations": "library",
    "inventory_assets": "inventory",
    "inventory_stocktakes": "inventory",
    "canteen_sales": "inventory",
    "lms_submissions": "academics",
    "lms_quiz_attempts": "academics",
    "discipline_cases": "students",
    "admission_applications": "academics",
    "parent_links": "students",
    "timetable_entries": "academics",
    "supplier_bills": "accounting",
    "supplier_payments": "accounting",
    "bank_reconciliations": "accounting",
    "library_purchase_orders": "library",
    "notifications": "communication",
    "announcements": "communication",
    "audit_events": "users",
    "staff_directory": "users",
    "hr_employees": "hr-payroll",
    "hr_contracts": "hr-payroll",
    "hr_attendance": "hr-payroll",
    "hr_leave": "hr-payroll",
    "hr_overtime": "hr-payroll",
    "hr_payroll": "hr-payroll",
    "hr_loans": "hr-payroll",
}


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
    # Teacher AI reads are limited to assignment-scoped academic summaries.
    # Report Builder exports are not yet class/subject scoped, so fail closed.
    if membership.role == "teacher" and (
        action != "read" or report_type not in {"students", "attendance", "results"}
    ):
        raise PermissionDenied("Teachers may use AI analysis only for assigned-class academic summaries; exports are not enabled.")

    required_module = REPORT_PERMISSION_MODULES.get(report_type)
    if school is None or not has_school_permission(request.user, "reports", "read", school):
        raise PermissionDenied("Your role is not allowed to analyse school reports.")
    if required_module and not has_school_permission(request.user, required_module, "read", school):
        raise PermissionDenied(f"Your role is not allowed to analyse {required_module} data.")
    from reports.report_builder_views import _require_sensitive_report_access
    _require_sensitive_report_access(request, report_type, school)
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
        sensitive_label = any(token in label.lower() for token in (
            "name", "student", "parent", "guardian", "phone", "admission", "barcode",
            "notes", "marked by", "visitor", "driver", "cashier", "resident",
            "employee", "contract no", "reference", "account", "email", "address",
            "tax identifier", "nssa number", "description", "reason",
        ))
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


def _financial_data_context(request, prompt):
    from django.db.models import Sum, F, Q
    from django.db.models.functions import ExtractYear, ExtractMonth
    from finance.models import JournalLine
    from reports.report_builder_views import _accessible_campus_ids
    school = get_default_school()
    if school is None or not has_school_permission(request.user, "accounting", "read", school):
        raise PermissionDenied("Your role is not allowed to analyse financial statements. Accounting read access is required.")
    campus_ids = _accessible_campus_ids(request, school)
    filters = _prompt_filters(prompt, "financial_statements")
    end_date = date.fromisoformat(filters["date_to"]) if filters["date_to"] else date.today()
    if filters["date_from"]:
        start_date = date.fromisoformat(filters["date_from"])
    elif any(term in prompt.lower() for term in ("trend", "over time", "last 12 months", "past 12 months", "monthly")):
        month_index = end_date.year * 12 + end_date.month - 1 - 11
        start_date = date(month_index // 12, month_index % 12 + 1, 1)
    else:
        start_date = date(end_date.year, 1, 1)
    currency_match = re.search(r"\b(USD|ZWG|ZAR|BWP)\b", prompt.upper())
    currency = currency_match.group(1) if currency_match else "USD"
    statuses = ("posted", "reversed")
    period = JournalLine.objects.filter(
        entry__school=school, entry__currency=currency, entry__status__in=statuses,
        entry__entry_date__gte=start_date, entry__entry_date__lte=end_date,
    )
    if campus_ids is not None:
        period = period.filter(entry__campus_id__in=campus_ids)
    period_totals = period.values("account__account_type").annotate(debit=Sum("debit"), credit=Sum("credit"))
    totals = {row["account__account_type"]: row for row in period_totals}
    cash_totals = period.filter(account__is_cash_account=True).aggregate(debit=Sum("debit"), credit=Sum("credit"))
    cash_movement = (cash_totals["debit"] or 0) - (cash_totals["credit"] or 0)
    income = (totals.get("income", {}).get("credit") or 0) - (totals.get("income", {}).get("debit") or 0)
    expenses = (totals.get("expense", {}).get("debit") or 0) - (totals.get("expense", {}).get("credit") or 0)
    monthly_rows = period.annotate(trend_year=ExtractYear("entry__entry_date"), trend_month=ExtractMonth("entry__entry_date")).values("trend_year", "trend_month").annotate(income=Sum(F("credit") - F("debit"), filter=Q(account__account_type="income")), expenses=Sum(F("debit") - F("credit"), filter=Q(account__account_type="expense")), cash_in=Sum("debit", filter=Q(account__is_cash_account=True)), cash_out=Sum("credit", filter=Q(account__is_cash_account=True))).order_by("trend_year", "trend_month")
    monthly_trend = [{"month": str(row["trend_year"]) + "-" + str(row["trend_month"]).zfill(2), "income": str(row["income"] or 0), "expenses": str(row["expenses"] or 0), "net": str((row["income"] or 0) - (row["expenses"] or 0)), "cash_movement": str((row["cash_in"] or 0) - (row["cash_out"] or 0))} for row in monthly_rows]
    if len(monthly_trend) >= 2:
        previous, latest = monthly_trend[-2], monthly_trend[-1]
        for metric in ("income", "expenses", "net"):
            before, after = float(previous[metric]), float(latest[metric])
            latest[metric + "_change_percent"] = round((after - before) / abs(before) * 100, 2) if before else None
    cumulative = JournalLine.objects.filter(
        entry__school=school, entry__currency=currency, entry__status__in=statuses,
        entry__entry_date__lte=end_date,
    )
    if campus_ids is not None:
        cumulative = cumulative.filter(entry__campus_id__in=campus_ids)
    cumulative = cumulative.values("account__account_type").annotate(debit=Sum("debit"), credit=Sum("credit"))
    cumulative_totals = {row["account__account_type"]: row for row in cumulative}
    assets = (cumulative_totals.get("asset", {}).get("debit") or 0) - (cumulative_totals.get("asset", {}).get("credit") or 0)
    liabilities = (cumulative_totals.get("liability", {}).get("credit") or 0) - (cumulative_totals.get("liability", {}).get("debit") or 0)
    equity = (cumulative_totals.get("equity", {}).get("credit") or 0) - (cumulative_totals.get("equity", {}).get("debit") or 0)
    accumulated = (
        (cumulative_totals.get("income", {}).get("credit") or 0)
        - (cumulative_totals.get("income", {}).get("debit") or 0)
        - (cumulative_totals.get("expense", {}).get("debit") or 0)
        + (cumulative_totals.get("expense", {}).get("credit") or 0)
    )
    return {
        "school": school.name, "dataset": "Professional Accounting · Financial statements",
        "data": {
            "currency": currency, "period_start": start_date.isoformat(), "period_end": end_date.isoformat(),
            "period_income": str(income), "period_expenses": str(expenses), "net_profit_or_loss": str(income - expenses),
            "cash_accounts_movement": str(cash_movement),
            "monthly_trend": monthly_trend,
            "trend_period_months": len(monthly_trend),
            "assets_as_at_period_end": str(assets), "liabilities_as_at_period_end": str(liabilities),
            "equity_accounts": str(equity), "accumulated_results": str(accumulated),
            "balance_sheet_difference": str(assets - liabilities - equity - accumulated),
        },
        "instruction": "Values are calculated from posted/reversed journal lines in this school and currency. monthly_trend is the measured time series; compare actual months, identify direction and percentage changes where supplied, and state when too few months exist. Never invent missing months or forecasts. Explain them as supplied; do not alter accounting records.",
    }



def _operational_data_context(request, data_type, prompt):
    """Read-only aggregates for operational models not exposed by Report Builder."""
    from django.db.models import Count, Sum
    from reports.report_builder_views import _accessible_campus_ids

    school = get_default_school()
    module = REPORT_PERMISSION_MODULES.get(data_type)
    if school is None or not module or not has_school_permission(request.user, module, "read", school):
        raise PermissionDenied("Your role is not allowed to analyse this module's data.")
    campus_ids = _accessible_campus_ids(request, school)
    filters = _prompt_filters(prompt, data_type)
    date_from = date.fromisoformat(filters["date_from"]) if filters["date_from"] else None
    date_to = date.fromisoformat(filters["date_to"]) if filters["date_to"] else None
    data = {"record_count": 0, "filters": filters}

    if data_type == "admission_applications":
        from academics.models import AdmissionApplication
        qs = AdmissionApplication.objects.filter(school=school)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(application_date__gte=date_from)
        if date_to:
            qs = qs.filter(application_date__lte=date_to)
        data["record_count"] = qs.count()
        data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
        data["by_campus"] = list(qs.values("campus__name").annotate(total=Count("id")).order_by("campus__name"))

    elif data_type == "parent_links":
        from academics.models import ParentStudentLink
        qs = ParentStudentLink.objects.filter(student__school=school)
        if campus_ids is not None:
            qs = qs.filter(student__campus_enrollments__is_current=True, student__campus_enrollments__campus_id__in=campus_ids).distinct()
        data["record_count"] = qs.count()
        data["unique_parent_accounts"] = qs.values("parent_id").distinct().count()
        data["linked_students"] = qs.values("student_id").distinct().count()
        data["by_relationship"] = dict(qs.values("relationship").annotate(total=Count("id")).values_list("relationship", "total"))

    elif data_type == "timetable_entries":
        from timetable.models import TimetableEntry
        if campus_ids is not None:
            raise PermissionDenied("Timetable records do not currently carry campus ownership, so this dataset is available only to school-wide administrators.")
        qs = TimetableEntry.objects.filter(school=school, timetable__published=True)
        data["record_count"] = qs.count()
        data["published_timetables"] = qs.values("timetable_id").distinct().count()
        data["by_class"] = list(qs.values("timetable__school_class__class_name").annotate(periods=Count("id")).order_by("timetable__school_class__class_name")[:30])
        data["by_subject"] = list(qs.values("subject__name").annotate(periods=Count("id")).order_by("-periods")[:20])
        data["instruction"] = "Only published timetable entries are included. Timetable entries do not currently have campus ownership."

    elif data_type in {"supplier_bills", "supplier_payments", "bank_reconciliations"}:
        if campus_ids is not None:
            raise PermissionDenied("Financial records in this dataset are school-wide and cannot yet be safely filtered by campus. Ask a school-wide accounting administrator.")
        from finance.models import SupplierBill, SupplierPayment, BankReconciliation
        if data_type == "supplier_bills":
            qs = SupplierBill.objects.filter(school=school)
            if date_from:
                qs = qs.filter(issue_date__gte=date_from)
            if date_to:
                qs = qs.filter(issue_date__lte=date_to)
            data["record_count"] = qs.count()
            data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
            data["totals_by_currency"] = list(
                qs.values("currency").annotate(
                    bills=Count("id"), billed=Sum("amount"), paid=Sum("paid_amount")
                ).order_by("currency")
            )
        elif data_type == "supplier_payments":
            qs = SupplierPayment.objects.filter(school=school, status="confirmed")
            if date_from:
                qs = qs.filter(payment_date__gte=date_from)
            if date_to:
                qs = qs.filter(payment_date__lte=date_to)
            data["record_count"] = qs.count()
            data["totals_by_currency"] = list(
                qs.values("bill__currency").annotate(
                    payments=Count("id"), total=Sum("amount")
                ).order_by("bill__currency")
            )
        else:
            qs = BankReconciliation.objects.filter(school=school)
            if date_from:
                qs = qs.filter(period_end__gte=date_from)
            if date_to:
                qs = qs.filter(period_end__lte=date_to)
            data["record_count"] = qs.count()
            reconciliations = qs.prefetch_related("items__journal_line__entry")
            totals = {}
            matched_items = 0
            for reconciliation in reconciliations:
                currency = reconciliation.currency
                bucket = totals.setdefault(currency, {"reconciliations": 0, "difference": 0})
                bucket["reconciliations"] += 1
                items = list(reconciliation.items.all())
                movement = sum((item.journal_line.debit - item.journal_line.credit for item in items), start=0)
                bucket["difference"] += reconciliation.statement_balance - (reconciliation.opening_balance + movement)
                matched_items += len(items)
            data["matched_items"] = matched_items
            data["differences_by_currency"] = [
                {"currency": currency, **values}
                for currency, values in sorted(totals.items())
            ]

    elif data_type == "notifications":
        from notifications.models import Notification
        qs = Notification.objects.filter(school=school, recipient=request.user)
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        data["record_count"] = qs.count()
        data["unread_count"] = qs.filter(is_read=False).count()
        data["by_type"] = list(qs.values("notification_type").annotate(total=Count("id")).order_by("notification_type"))
        data["instruction"] = "This dataset contains only notifications addressed to the currently authenticated user, not other staff or families."

    elif data_type == "announcements":
        from notifications.models import Announcement
        qs = Announcement.objects.filter(school=school, is_active=True)
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        data["record_count"] = qs.count()
        data["by_audience"] = list(qs.values("audience").annotate(total=Count("id")).order_by("audience"))

    elif data_type == "audit_events":
        from audittrail.models import AuditEvent
        if campus_ids is not None:
            qs = AuditEvent.objects.filter(school=school, campus_id__in=campus_ids)
        else:
            qs = AuditEvent.objects.filter(school=school)
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)
        data["record_count"] = qs.count()
        data["by_action"] = list(qs.values("action").annotate(total=Count("id")).order_by("action"))
        data["by_module"] = list(qs.values("module").annotate(total=Count("id")).order_by("-total")[:20])
        data["instruction"] = "Only event counts by action and module are shared; actor names, summaries, object IDs, reasons, IP addresses and change payloads are withheld."

    elif data_type == "staff_directory":
        from schools.models import SchoolUser
        from academics.models import TeacherSubjectAssignment
        staff_roles = ("headmaster", "admin", "secretary", "teacher", "senior", "central_bursar")
        qs = SchoolUser.objects.filter(school=school, is_active=True, user__is_active=True, role__in=staff_roles)
        if campus_ids is not None:
            qs = qs.filter(campus_assignments__is_active=True, campus_assignments__campus_id__in=campus_ids).distinct()
        data["record_count"] = qs.count()
        data["by_role"] = dict(qs.values("role").annotate(total=Count("id")).values_list("role", "total"))
        teacher_qs = TeacherSubjectAssignment.objects.filter(
            school=school, teacher__in=qs.filter(role="teacher")
        )
        if campus_ids is not None:
            teacher_qs = teacher_qs.filter(class_section__campus_id__in=campus_ids)
        data["teacher_count"] = qs.filter(role="teacher").count()
        data["teachers_with_subject_assignments"] = teacher_qs.values("teacher_id").distinct().count()
        data["subject_assignments"] = teacher_qs.count()
        data["instruction"] = "Staff counts include active school memberships for headmasters, administrators, secretaries, teachers, senior staff and bursars. Campus-restricted users see only staff explicitly assigned to their accessible campuses. No staff names, contact details, salaries, contracts or personal records are shared. This is not a payroll dataset."

    elif data_type == "library_purchase_orders":
        from library.models import LibraryPurchaseOrder
        qs = LibraryPurchaseOrder.objects.filter(school=school)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(order_date__gte=date_from)
        if date_to:
            qs = qs.filter(order_date__lte=date_to)
        data["record_count"] = qs.count()
        data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
        data["total_order_value"] = str(sum((order.total_cost for order in qs.prefetch_related("lines")), start=0))
        data["by_campus"] = list(qs.values("campus__name").annotate(total=Count("id")).order_by("campus__name"))

    return {
        "school": school.name,
        "dataset": data_type.replace("_", " ").title(),
        "data": data,
        "instruction": "Read-only aggregates from live records in the authorised school/campus scope. No names, contact details, notes, or row-level personal information are sent to the AI provider. State any scope limitations explicitly.",
    }

def _personal_student_ids(request, school):
    """Return only the signed-in learner or explicitly linked children."""
    from academics.models import ParentStudentLink, Student
    from schools.models import SchoolUser

    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None or membership.role not in {"student", "parent"}:
        raise PermissionDenied("An active student or parent account is required.")
    if membership.role == "student":
        return list(Student.objects.filter(
            school=school, school_user=membership, user=request.user, is_active=True
        ).values_list("pk", flat=True))
    return list(ParentStudentLink.objects.filter(
        school=school, parent=membership, student__school=school, student__is_active=True
    ).values_list("student_id", flat=True).distinct())


def _personal_data_context(request, report_type, prompt):
    """Provide minimal, read-only facts for the learner(s) linked to this account."""
    from django.db.models import Count, Sum
    from academics.models import Student
    school = get_default_school()
    student_ids = _personal_student_ids(request, school)
    if not student_ids:
        raise PermissionDenied("No active learner record is linked to this account.")

    data = {"record_count": 0}
    if report_type == "students":
        learners = Student.objects.filter(pk__in=student_ids, school=school)
        data["record_count"] = learners.count()
        data["classes"] = list(learners.values_list("current_class__class_level__name", flat=True))
    elif report_type == "attendance":
        from attendance.models import AttendanceRecord
        qs = AttendanceRecord.objects.filter(student_id__in=student_ids, session__school=school)
        data["record_count"] = qs.count()
        data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
    elif report_type == "results":
        from results.models import StudentResult
        qs = StudentResult.objects.filter(
            student_id__in=student_ids, class_section__school=school,
            status__in=("approved", "locked"),
        ).select_related("subject", "term")
        data["record_count"] = qs.count()
        data["results"] = [{
            "subject": row.subject.name, "term": row.term.name,
            "continuous_assessment": row.continuous_assessment,
            "exam_score": row.exam_score, "total_score": row.total_score,
            "grade": row.grade,
        } for row in qs.order_by("-term__start_date", "subject__name")[:100]]
        data["instruction"] = "Only approved or locked results belonging to the linked learner(s) are included."
    elif report_type == "fee_invoices":
        from fees.models import FeeInvoice
        qs = FeeInvoice.objects.filter(
            student_id__in=student_ids, school=school, is_void=False
        )
        data["record_count"] = qs.count()
        data["totals_by_currency"] = list(qs.values("currency").annotate(
            invoiced=Sum("amount"), paid=Sum("amount_paid"), outstanding=Sum("balance")
        ).order_by("currency"))
        data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
    elif report_type == "fee_payments":
        from fees.models import FeePayment
        qs = FeePayment.objects.filter(invoice__student_id__in=student_ids, invoice__school=school, status="confirmed")
        data["record_count"] = qs.count()
        data["totals_by_currency"] = list(qs.values("currency").annotate(total=Sum("applied_amount")).order_by("currency"))
    elif report_type == "lms_submissions":
        from lms.models import Submission
        qs = Submission.objects.filter(
            student_id__in=student_ids, assignment__is_published=True,
            assignment__course__school=school, assignment__course__is_published=True,
        ).select_related("assignment", "assignment__course__subject")
        data["record_count"] = qs.count()
        data["submissions"] = [{
            "assignment": row.assignment.title, "subject": row.assignment.course.subject.name,
            "status": row.status, "score": row.score,
            "maximum_score": row.assignment.max_score,
        } for row in qs.order_by("-submitted_at")[:100]]
    elif report_type == "lms_quiz_attempts":
        from lms.models import QuizAttempt
        qs = QuizAttempt.objects.filter(
            student_id__in=student_ids, quiz__is_published=True,
            quiz__course__school=school, quiz__course__is_published=True,
        ).select_related("quiz")
        data["record_count"] = qs.count()
        data["attempts"] = [{
            "quiz": row.quiz.title, "status": row.status,
            "mcq_score": row.mcq_score, "written_score": row.written_score,
        } for row in qs.order_by("-started_at")[:100]]
    else:
        raise PermissionDenied("This dataset is not available to student or parent accounts.")

    return {
        "school": school.name, "dataset": report_type.replace("_", " ").title(),
        "scope": "Only records belonging to the signed-in learner or explicitly linked children.",
        "data": data,
        "instruction": "This is private portal information for the authenticated learner/family only. Do not infer records for other learners or disclose unrelated personal information.",
    }


def require_ai_dataset_permission(request, report_type, action="read"):
    """Fail closed before any school dataset is queried or exported."""
    from schools.models import SchoolUser

    school = get_default_school()
    if school is None or not getattr(request.user, "is_authenticated", False):
        raise PermissionDenied("You are not authorised to access school data through AcademiaLink AI.")
    if getattr(request.user, "is_superuser", False):
        return school

    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None:
        raise PermissionDenied("An active school membership is required to access school data.")

    # Student and parent accounts may access only explicitly linked personal
    # portal datasets. They never inherit school-wide Reports permissions.
    if membership.role in {"student", "parent"}:
        if action != "read" or report_type not in {
            "students", "attendance", "results", "fee_invoices", "fee_payments",
            "lms_submissions", "lms_quiz_attempts",
        }:
            raise PermissionDenied("This dataset is not available to student or parent accounts.")
        return school

    required_module = REPORT_PERMISSION_MODULES.get(report_type)
    if not has_school_permission(request.user, "reports", action, school):
        raise PermissionDenied("Your role does not allow this Reports & Analytics action.")
    if required_module and not has_school_permission(request.user, required_module, action, school):
        raise PermissionDenied(f"Your role does not allow this action on {required_module} data.")
    return school


def _teacher_data_context(request, report_type, prompt):
    """Aggregate academic records only for classes/subjects assigned to this teacher."""
    from django.db.models import Count, Avg
    from academics.models import SchoolUser, TeacherSubjectAssignment, ClassSection

    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None or membership.role != "teacher":
        raise PermissionDenied("An active teacher membership is required.")

    assignments = TeacherSubjectAssignment.objects.filter(
        teacher=membership, school=school,
        class_section__school=school, subject__school=school,
        academic_year__school=school,
    )
    section_ids = list(assignments.values_list("class_section_id", flat=True).distinct())
    # A homeroom teacher may access the class they are explicitly assigned to lead.
    section_ids += list(ClassSection.objects.filter(
        school=school, class_teacher=membership
    ).values_list("pk", flat=True))
    section_ids = list(set(section_ids))
    if not section_ids:
        raise PermissionDenied("No assigned classes are available for AI analysis.")

    data = {"assigned_class_count": len(section_ids)}
    if report_type == "students":
        from academics.models import Student
        qs = Student.objects.filter(school=school, is_active=True, current_class_id__in=section_ids)
        data["record_count"] = qs.count()
        data["by_class"] = list(qs.values("current_class__class_level__name", "current_class__section_name").annotate(total=Count("id")).order_by("current_class__class_level__name"))
    elif report_type == "attendance":
        from attendance.models import AttendanceRecord
        qs = AttendanceRecord.objects.filter(
            session__school=school, session__class_section_id__in=section_ids
        )
        data["record_count"] = qs.count()
        data["by_status"] = dict(qs.values("status").annotate(total=Count("id")).values_list("status", "total"))
        data["by_class"] = list(qs.values("session__class_section__class_level__name").annotate(total=Count("id")).order_by("session__class_section__class_level__name"))
    elif report_type == "results":
        from results.models import StudentResult
        assigned_subject_ids = assignments.values_list("subject_id", flat=True).distinct()
        qs = StudentResult.objects.filter(
            class_section__school=school, class_section_id__in=section_ids,
            status__in=("approved", "locked"),
        ).filter(subject_id__in=assigned_subject_ids)
        data["record_count"] = qs.count()
        data["by_subject"] = list(qs.values("subject__name").annotate(
            records=Count("id"), average=Avg("total_score")
        ).order_by("subject__name"))
        data["instruction"] = "Only approved results for subjects assigned to this teacher are included."
    else:
        raise PermissionDenied("Teachers may use AI analysis only for assigned-class student, attendance and approved-result summaries.")

    return {
        "school": school.name, "dataset": report_type.replace("_", " ").title(),
        "scope": "Only classes and subjects explicitly assigned to this teacher.",
        "data": data,
        "instruction": "Aggregate academic information only. Do not reveal individual learner identities or infer data outside the assigned classes and subjects.",
    }


def build_school_data_context(request, report_type, prompt):
    school = require_ai_dataset_permission(request, report_type, "read")
    from schools.models import SchoolUser
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership and membership.role in {"student", "parent"}:
        return _personal_data_context(request, report_type, prompt)
    if membership and membership.role == "teacher":
        if report_type not in {"students", "attendance", "results"}:
            raise PermissionDenied("Teachers may use AI analysis only for assigned-class academic data.")
        return _teacher_data_context(request, report_type, prompt)
    if report_type in {"admission_applications", "parent_links", "timetable_entries", "supplier_bills", "supplier_payments", "bank_reconciliations", "library_purchase_orders", "notifications", "announcements", "audit_events", "staff_directory"}:
        return _operational_data_context(request, report_type, prompt)
    if report_type == "financial_statements":
        return _financial_data_context(request, prompt)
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

    school = require_ai_dataset_permission(request, report_type, "export")
    required_module = REPORT_PERMISSION_MODULES.get(report_type)
    filters = _prompt_filters(prompt, report_type)
    if report_type == "financial_statements":
        currency_match = re.search(r"\b(USD|ZWG|ZAR|BWP)\b", prompt.upper())
        currency = currency_match.group(1) if currency_match else "USD"
        query = f"currency={currency}&start={filters['date_from'] or date(date.today().year, 1, 1).isoformat()}&end={filters['date_to'] or date.today().isoformat()}"
        base = reverse("finance:financial_reports") + "?" + query
        return {
            "id": None, "label": "Professional Financial Statements",
            "summary": "Profit & Loss and Statement of Financial Position",
            "row_count": None, "date_from": filters["date_from"], "date_to": filters["date_to"],
            "builder_url": base, "excel_url": base + "&format=excel", "pdf_url": base + "&format=pdf",
        }
    from reports.report_builder_views import _require_sensitive_report_access
    _require_sensitive_report_access(request, report_type, school)
    spec = REPORTS.get(report_type)
    if not spec:
        raise PermissionDenied("That report is not available through the current Report Builder.")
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


def get_max_response_tokens():
    try:
        configured = int(os.environ.get("ACADEMIALINK_AI_MAX_TOKENS", "900"))
    except (TypeError, ValueError):
        configured = 900
    return max(128, min(configured, 900))


def _request_completion_single(messages, access):
    """Send a chat completion to the school selected, encrypted-key provider."""
    try:
        api_key = access.get_provider_api_key()
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    provider = (access.provider_name or "openrouter").strip().lower()
    model = (access.provider_model or "").strip()
    if not api_key:
        raise RuntimeError("No AI provider key is configured for this school. Open AI Settings and add a key.")
    if not model:
        raise RuntimeError("No AI model is configured. Open AI Settings and select a model.")
    headers = {"Content-Type": "application/json"}
    if provider in {"openrouter", "openai", "groq", "deepseek"}:
        if provider == "openrouter":
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers.update({"Authorization": f"Bearer {api_key}", "HTTP-Referer": os.environ.get("ACADEMIALINK_PUBLIC_URL", "https://academialink-staging.onrender.com"), "X-Title": "AcademiaLink AI"})
        elif provider == "deepseek":
            url = "https://api.deepseek.com/chat/completions"
            headers["Authorization"] = f"Bearer {api_key}"
        elif provider == "groq":
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers.update({
                "Authorization": f"Bearer {api_key}",
                # Identify the server-side client; urllib default signatures can trigger Cloudflare 1010.
                "User-Agent": "AcademiaLink/1.0",
            })
        else:
            url = "https://api.openai.com/v1/chat/completions"
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": get_max_response_tokens()}
    elif provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
        system_parts = [item.get("content", "") for item in messages if item.get("role") == "system"]
        chat_messages = [{"role": item.get("role"), "content": item.get("content", "")} for item in messages if item.get("role") in {"user", "assistant"}]
        payload = {"model": model, "system": "\n\n".join(system_parts), "messages": chat_messages,
            # Current Claude models reject a custom temperature, and the time
            # they spend thinking counts towards the limit on the answer.
            "max_tokens": get_max_response_tokens() + 3000}
    elif provider == "gemini":
        from urllib.parse import quote
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
        headers["x-goog-api-key"] = api_key
        system_parts = [item.get("content", "") for item in messages if item.get("role") == "system"]
        contents = [{"role": "model" if item.get("role") == "assistant" else "user", "parts": [{"text": item.get("content", "")}]} for item in messages if item.get("role") in {"user", "assistant"}]
        payload = {"contents": contents, "generationConfig": {"temperature": 0.2, "maxOutputTokens": get_max_response_tokens()}}
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    else:
        raise RuntimeError("Unsupported AI provider. Choose OpenRouter, OpenAI, Groq, Anthropic, Google Gemini or DeepSeek.")
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=35) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", errors="replace")
        if provider == "groq" and exc.code == 403 and "1010" in detail:
            raise RuntimeError(
                "Groq Cloudflare blocked AcademiaLink (error 1010). The request identifies itself as AcademiaLink; "
                "if this persists, Groq must review the blocked request or allow the server egress IP. "
                "This is not a model or prompt error."
            ) from exc
        raise RuntimeError(f"The {provider} provider returned HTTP {exc.code}. {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"AcademiaLink could not reach {provider}. Please try again later.") from exc
    if provider == "anthropic":
        if data.get("stop_reason") == "refusal":
            raise RuntimeError("Claude declined to answer this question. Try asking it in a different way.")
        answer = "\n".join(item.get("text", "") for item in data.get("content", []) if item.get("type") == "text").strip()
        raw = data.get("usage") or {}
        usage = {"prompt_tokens": raw.get("input_tokens", 0), "completion_tokens": raw.get("output_tokens", 0), "total_tokens": (raw.get("input_tokens", 0) or 0) + (raw.get("output_tokens", 0) or 0)}
    elif provider == "gemini":
        candidates = data.get("candidates") or []
        answer = "\n".join(part.get("text", "") for part in (candidates[0].get("content", {}).get("parts", []) if candidates else [])).strip()
        raw = data.get("usageMetadata") or {}
        usage = {"prompt_tokens": raw.get("promptTokenCount", 0), "completion_tokens": raw.get("candidatesTokenCount", 0), "total_tokens": raw.get("totalTokenCount", 0)}
    else:
        choices = data.get("choices") or []
        answer = (choices[0].get("message", {}).get("content", "") if choices else "").strip()
        usage = data.get("usage") or {}
    if not answer:
        raise RuntimeError(f"The {provider} provider returned an empty response.")
    return answer, usage, model


def request_completion(messages, access):
    """Try active school credentials in priority order, then the legacy single key."""
    credentials = []
    if getattr(access, "pk", None):
        credentials = list(access.provider_credentials.filter(is_active=True).order_by("priority", "created_at"))
    if not credentials:
        return _request_completion_single(messages, access)

    failures = []
    from .models import AIWorkspaceAccess
    for credential in credentials:
        candidate = AIWorkspaceAccess(provider_name=credential.provider, provider_model=credential.model)
        try:
            candidate.set_provider_api_key(credential.get_api_key())
            return _request_completion_single(messages, candidate)
        except (RuntimeError, ValueError) as exc:
            failures.append(f"{credential.provider} ({credential.model}): {str(exc)[:240]}")
    if access.provider_is_configured:
        try:
            return _request_completion_single(messages, access)
        except (RuntimeError, ValueError) as exc:
            failures.append(f"{access.provider_name} (legacy key): {str(exc)[:240]}")
    raise RuntimeError("All configured AI provider keys were tried, but none succeeded. " + " | ".join(failures[:5]))
