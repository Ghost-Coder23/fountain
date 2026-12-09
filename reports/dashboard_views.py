from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Avg, Count, Sum
from django.shortcuts import render

from academics.models import Student
from attendance.models import AttendanceRecord
from core.utils import get_default_school
from fees.models import FeeInvoice
from results.models import StudentResult
from schools.models import CampusUserAssignment, SchoolUser


def _report_scope(request):
    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first() if school else None
    if not school or (not request.user.is_superuser and membership is None):
        raise PermissionDenied("You do not have access to this school's reports.")

    campuses = school.campuses.all().order_by("name")
    if membership and membership.role not in {"admin", "headmaster"} and not request.user.is_superuser:
        assigned_ids = list(CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True
        ).values_list("campus_id", flat=True))
        campuses = campuses.filter(id__in=assigned_ids)
    else:
        assigned_ids = list(campuses.values_list("id", flat=True))

    requested_campus = request.GET.get("campus", "").strip()
    campus = campuses.filter(pk=requested_campus).first() if requested_campus else None
    if requested_campus and campus is None:
        raise PermissionDenied("You do not have access to the selected campus.")
    return school, membership, campuses, campus, assigned_ids


@login_required
def dashboard(request):
    """School-scoped visual reporting overview."""
    school, membership, campuses, campus, assigned_ids = _report_scope(request)
    today = date.today()

    students = Student.objects.filter(school=school, is_active=True)
    attendance = AttendanceRecord.objects.filter(session__school=school)
    invoices = FeeInvoice.objects.filter(school=school, is_void=False)
    results = StudentResult.objects.filter(
        class_section__school=school, status__in=("approved", "locked")
    )

    if membership and membership.role not in {"admin", "headmaster"} and not request.user.is_superuser:
        students = students.filter(current_class__campus_id__in=assigned_ids)
        attendance = attendance.filter(session__class_section__campus_id__in=assigned_ids)
        invoices = invoices.filter(student__current_class__campus_id__in=assigned_ids)
        results = results.filter(class_section__campus_id__in=assigned_ids)
    if campus:
        students = students.filter(current_class__campus=campus)
        attendance = attendance.filter(session__class_section__campus=campus)
        invoices = invoices.filter(student__current_class__campus=campus)
        results = results.filter(class_section__campus=campus)

    total_students = students.count()
    total_invoices = invoices.count()
    total_invoiced = invoices.aggregate(value=Sum("amount"))["value"] or 0
    total_collected = invoices.aggregate(value=Sum("amount_paid"))["value"] or 0
    total_outstanding = invoices.aggregate(value=Sum("balance"))["value"] or 0

    # Keep currencies separate: combining USD and ZWG into one total would be misleading.
    finance_by_currency = list(invoices.values("currency").annotate(
        invoiced=Sum("amount"), collected=Sum("amount_paid"), outstanding=Sum("balance")
    ).order_by("currency"))

    status_labels = [
        ("present", "Present"), ("absent", "Absent"),
        ("late", "Late"), ("excused", "Excused"),
    ]
    attendance_total = attendance.count()
    attendance_status = []
    for key, label in status_labels:
        count = attendance.filter(status=key).count()
        attendance_status.append({
            "label": label, "count": count,
            "percent": round(count * 100 / attendance_total, 1) if attendance_total else 0,
        })

    invoice_status_labels = [
        ("paid", "Paid"), ("partial", "Partially paid"),
        ("unpaid", "Unpaid"), ("overdue", "Overdue"),
    ]
    invoice_status = []
    for key, label in invoice_status_labels:
        count = invoices.filter(status=key).count()
        invoice_status.append({
            "label": label, "count": count,
            "percent": round(count * 100 / total_invoices, 1) if total_invoices else 0,
        })

    class_rows = list(students.filter(current_class__isnull=False).values(
        "current_class__class_level__name", "current_class__section_name"
    ).annotate(count=Count("id")).order_by(
        "current_class__class_level__order", "current_class__section_name"
    )[:10])
    class_chart = [{
        "label": f'{row["current_class__class_level__name"]} {row["current_class__section_name"]}',
        "count": row["count"],
    } for row in class_rows]
    max_class_count = max((item["count"] for item in class_chart), default=0)
    for item in class_chart:
        item["percent"] = round(item["count"] * 100 / max_class_count, 1) if max_class_count else 0

    term_rows = list(results.values("term__name", "term__start_date").annotate(
        average=Avg("total_score"), learners=Count("student_id", distinct=True)
    ).order_by("-term__start_date")[:6])
    term_rows.reverse()
    performance_chart = [{
        "label": row["term__name"],
        "average": round(row["average"] or 0, 1),
        "learners": row["learners"],
    } for row in term_rows]

    month_start = today - timedelta(days=180)
    attendance_trend = []
    for offset in range(5, -1, -1):
        month_index = today.month - offset
        year = today.year + (month_index - 1) // 12
        month = (month_index - 1) % 12 + 1
        start = date(year, month, 1)
        next_month = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
        month_records = attendance.filter(session__date__gte=start, session__date__lt=next_month)
        total = month_records.count()
        present = month_records.filter(status__in=("present", "late")).count()
        attendance_trend.append({
            "label": start.strftime("%b"),
            "percent": round(present * 100 / total, 1) if total else 0,
            "count": total,
        })

    return render(request, "reports/dashboard.html", {
        "school": school, "campuses": campuses, "selected_campus": campus,
        "total_students": total_students, "total_invoices": total_invoices,
        "total_invoiced": total_invoiced, "total_collected": total_collected,
        "total_outstanding": total_outstanding, "finance_by_currency": finance_by_currency,
        "attendance_total": attendance_total, "attendance_status": attendance_status,
        "invoice_status": invoice_status, "class_chart": class_chart,
        "performance_chart": performance_chart, "attendance_trend": attendance_trend,
        "report_period_label": "Last 6 months",
    })
