import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from core.permissions import has_school_permission
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import CampusUserAssignment, SchoolUser
from finance.models import JournalEntry

from .forms import (DepartmentForm, EmployeeForm, EmploymentContractForm, JobPositionForm, LeaveRequestForm, StaffAttendanceForm, OvertimeRequestForm, PayrollPeriodForm, PayrollRunForm, EmployeePayrollProfileForm, StatutoryRuleSetForm, StatutoryRuleItemForm, PayrollExchangeRateForm, PayrollAccountingMappingForm, EmployeeLoanForm, PayrollWorkCalendarDayForm, PayrollCalendarImportForm, SalaryAdjustmentRequestForm)
from .models import (Department, Employee, EmployeeCampusAssignment, EmploymentContract, JobPosition, LeaveRequest, LeaveType, SalaryStructure, StaffAttendance, OvertimeRequest, PayrollPeriod, PayrollRun, PayrollSlip, PayrollPaymentBatch, PayrollPayment, EmployeePayrollProfile, StatutoryRuleSet, StatutoryRuleItem, PayrollExchangeRate, PayrollAccountingMapping, EmployeeLoan, PayrollWorkCalendarDay, SalaryAdjustmentRequest, PayrollJournalReversalRequest)
from .payroll_services import calculate_payroll_run, void_payroll_run, review_leave_request, cancel_leave_request, record_staff_attendance, update_staff_attendance, review_overtime_request, mark_payroll_run_reviewed, approve_payroll_run, payroll_currency_summary, prepare_payroll_payment_batch, mark_payroll_payment_paid, post_payroll_run_to_accounting, approve_employee_loan, statutory_remittance_due_date, decide_salary_adjustment, cancel_salary_adjustment, request_payroll_journal_reversal, decide_payroll_journal_reversal


def _workspace(request, action="read"):
    school = get_default_school()
    if not school or not user_can_access_module(user=request.user, school=school, module_key="hr-payroll"):
        raise PermissionDenied("HR & Payroll is not active for this school or your role cannot access it.")
    member = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if member is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")
    if not request.user.is_superuser and not has_school_permission(request.user, "hr-payroll", action, school):
        raise PermissionDenied("Your role does not permit this HR & Payroll action.")
    campuses = school.campuses.filter(is_active=True)
    if member and member.role not in {"admin", "headmaster"} and not request.user.is_superuser:
        campus_ids = CampusUserAssignment.objects.filter(
            school_user=member, is_active=True
        ).values_list("campus_id", flat=True)
        campuses = campuses.filter(pk__in=campus_ids)
    return school, member, campuses


def _save_form(form, **attributes):
    """Save a validated form and show any refusal by the model on the form itself."""
    record = form.save(commit=False)
    for name, value in attributes.items():
        setattr(record, name, value)
    try:
        with transaction.atomic():
            record.save()
    except ValidationError as exc:
        form.add_error(None, exc.messages)
        return None
    return record


def _posted_pk(request, name):
    value = request.POST.get(name, "")
    return int(value) if value.isdigit() else 0


def _can(request, school, action):
    return request.user.is_superuser or has_school_permission(request.user, "hr-payroll", action, school)


def _employee_scope(school, member, campuses, user):
    records = Employee.objects.filter(school=school).select_related(
        "primary_campus", "department", "position", "school_user__user"
    )
    if user.is_superuser or (member and member.role in {"admin", "headmaster"}):
        return records
    campus_ids = list(campuses.values_list("pk", flat=True))
    if not campus_ids:
        return records.none()
    return records.filter(
        Q(primary_campus_id__in=campus_ids)
        | Q(campus_assignments__campus_id__in=campus_ids, campus_assignments__is_active=True)
    ).distinct()


@login_required
def dashboard(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    today = timezone.localdate()
    active_rule_codes = set(StatutoryRuleSet.objects.filter(
        school=school, status="approved", effective_from__lte=today,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today)).values_list("authority", "code"))
    required_rules = {
        ("zimra", "PAYE"): "ZIMRA PAYE",
        ("zimra", "AIDS_LEVY"): "ZIMRA AIDS levy",
        ("nssa", "PENSION"): "NSSA pension",
        ("nec", "LEVY"): "Education NEC levy",
        ("apwcs", "APWCS"): "APWCS",
    }
    setup_checks = [
        {"label": "Employee records", "ready": employees.filter(status="active").exists(), "url": reverse("hr:employee_list"), "action": "Open employees"},
        {"label": "Departments", "ready": Department.objects.filter(school=school, is_active=True).exists(), "url": reverse("hr:department_list"), "action": "Manage departments"},
        {"label": "Job positions", "ready": JobPosition.objects.filter(school=school, is_active=True).exists(), "url": reverse("hr:position_list"), "action": "Manage positions"},
        {"label": "Active employment contracts", "ready": EmploymentContract.objects.filter(employee__in=employees, status="active").exists(), "url": reverse("hr:contract_list"), "action": "Manage contracts"},
        {"label": "Salary structures", "ready": SalaryStructure.objects.filter(school=school, active=True).exists(), "url": reverse("hr:salary_structure_list"), "action": "Configure salaries"},
        {"label": "Leave types", "ready": LeaveType.objects.filter(school=school, active=True).exists(), "url": reverse("hr:leave_type_list"), "action": "Configure leave"},
        {"label": "Approved statutory schedules", "ready": all(code in active_rule_codes for code in required_rules), "url": reverse("hr:statutory_rule_list"), "action": "Review statutory rules", "detail": ", ".join(label for code, label in required_rules.items() if code not in active_rule_codes)},
        {"label": "School payroll calendar", "ready": PayrollWorkCalendarDay.objects.filter(school=school).exists(), "url": reverse("hr:payroll_calendar"), "action": "Configure calendar"},
        {"label": "Payroll accounting mapping", "ready": PayrollAccountingMapping.objects.filter(school=school).exists(), "url": reverse("hr:payroll_accounting_mapping"), "action": "Map accounts"},
    ]
    return render(request, "hr/dashboard.html", {
        "employee_count": employees.filter(status="active").count(),
        "department_count": Department.objects.filter(school=school, is_active=True).count(),
        "position_count": JobPosition.objects.filter(school=school, is_active=True).count(),
        "contract_count": EmploymentContract.objects.filter(employee__in=employees, status="active").count(),
        "active_campus_count": campuses.count(),
        "setup_checks": setup_checks,
        "setup_ready_count": sum(1 for check in setup_checks if check["ready"]),
        "setup_check_count": len(setup_checks),
        "can_create": _can(request, school, "create"),
        "can_edit": _can(request, school, "edit"),
        "can_seed_payroll_demo": school.is_demo and (request.user.is_superuser or bool(member and member.role in {"admin", "headmaster"})),
    })


@login_required
@require_POST
def seed_payroll_demo_data(request):
    school, member, campuses = _payroll_workspace(request, "create")
    if not request.user.is_superuser and (member is None or member.role not in {"admin", "headmaster"}):
        raise PermissionDenied("Only a school administrator can load synthetic payroll test data.")
    try:
        output = io.StringIO()
        call_command(
            "seed_hr_payroll_demo",
            school_subdomain=school.subdomain,
            allow_test_school=True,
            stdout=output,
        )
    except (CommandError, ValidationError) as exc:
        message = str(exc)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:dashboard")
    message = output.getvalue().strip() or "Synthetic HR and payroll test records are ready."
    run = PayrollRun.objects.filter(school=school, run_number__startswith="DEMO-PAY-").order_by("-id").first()
    detail_url = reverse("hr:payroll_run_detail", args=[run.pk]) if run else reverse("hr:payroll_run_list")
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": detail_url})
    messages.success(request, message)
    return redirect(detail_url)


@login_required
def employee_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    return render(request, "hr/employee_list.html", {
        "employees": employees, "page_heading": "Employees",
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_manage_payroll": request.user.is_superuser or bool(member and member.role in {"admin", "headmaster", "central_bursar"}),
    })


@login_required
@require_http_methods(["GET", "POST"])
def employee_create(request):
    school, member, campuses = _workspace(request, "create")
    form = EmployeeForm(request.POST or None, school=school, campuses=campuses)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            employee = _save_form(form, created_by=request.user)
            if employee and employee.primary_campus_id:
                EmployeeCampusAssignment.objects.get_or_create(
                    employee=employee, campus=employee.primary_campus,
                    start_date=employee.hire_date,
                    defaults={"assignment_type": "primary", "is_active": True},
                )
        if employee:
            messages.success(request, "Employee record created.")
            return redirect("hr:employee_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Add employee"})


@login_required
@require_http_methods(["GET", "POST"])
def employee_edit(request, pk):
    school, member, campuses = _workspace(request, "edit")
    employee = get_object_or_404(_employee_scope(school, member, campuses, request.user), pk=pk)
    # Validation writes the submitted values onto the employee, so remember the
    # campus first or a transfer is never noticed.
    previous_campus_id = employee.primary_campus_id
    form = EmployeeForm(request.POST or None, instance=employee, school=school, campuses=campuses)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            record = _save_form(form)
            if record and record.primary_campus_id != previous_campus_id:
                effective_date = timezone.localdate()
                active_primary_assignments = EmployeeCampusAssignment.objects.select_for_update().filter(
                    employee=record, assignment_type="primary", is_active=True,
                ).exclude(campus_id=record.primary_campus_id)
                for assignment in active_primary_assignments:
                    assignment.end_date = max(effective_date, assignment.start_date)
                    assignment.is_active = False
                    assignment.save(update_fields=["end_date", "is_active"])
                if record.primary_campus_id:
                    assignment, created = EmployeeCampusAssignment.objects.get_or_create(
                        employee=record, campus=record.primary_campus,
                        start_date=effective_date,
                        defaults={"assignment_type": "primary", "is_active": True},
                    )
                    if not created and (not assignment.is_active or assignment.end_date):
                        assignment.assignment_type = "primary"
                        assignment.is_active = True
                        assignment.end_date = None
                        assignment.save(update_fields=["assignment_type", "is_active", "end_date"])
        if record:
            messages.success(request, "Employee record updated.")
            return redirect("hr:employee_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Edit employee"})


@login_required
def department_list(request):
    school, member, campuses = _workspace(request)
    records = Department.objects.filter(school=school).select_related("campus", "parent")
    if member and member.role not in {"admin", "headmaster"} and not request.user.is_superuser:
        records = records.filter(Q(campus__in=campuses) | Q(campus__isnull=True))
    return render(request, "hr/department_list.html", {"departments": records, "page_heading": "Departments", "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit")})


@login_required
@require_http_methods(["GET", "POST"])
def department_create(request):
    school, member, campuses = _workspace(request, "create")
    form = DepartmentForm(request.POST or None, school=school, campuses=campuses)
    if request.method == "POST" and form.is_valid() and _save_form(form):
        messages.success(request, "Department created.")
        return redirect("hr:department_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Add department"})


@login_required
def position_list(request):
    school, member, campuses = _workspace(request)
    records = JobPosition.objects.filter(school=school).select_related("campus", "department")
    if member and member.role not in {"admin", "headmaster"} and not request.user.is_superuser:
        records = records.filter(Q(campus__in=campuses) | Q(campus__isnull=True))
    return render(request, "hr/position_list.html", {"positions": records, "page_heading": "Job positions", "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit")})


@login_required
@require_http_methods(["GET", "POST"])
def position_create(request):
    school, member, campuses = _workspace(request, "create")
    form = JobPositionForm(request.POST or None, school=school, campuses=campuses)
    if request.method == "POST" and form.is_valid() and _save_form(form):
        messages.success(request, "Job position created.")
        return redirect("hr:position_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Add job position"})


@login_required
def contract_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = EmploymentContract.objects.filter(employee__in=employees).select_related("employee")
    return render(request, "hr/contract_list.html", {"contracts": records, "page_heading": "Employment contracts", "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit")})


@login_required
@require_http_methods(["GET", "POST"])
def contract_create(request):
    school, member, campuses = _workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = EmploymentContractForm(request.POST or None, request.FILES or None, school=school, employees=employees)
    if request.method == "POST" and form.is_valid() and _save_form(form, created_by=request.user):
        messages.success(request, "Employment contract created.")
        return redirect("hr:contract_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Add employment contract"})


def _payroll_workspace(request, action="read"):
    school, member, campuses = _workspace(request, action)
    if not request.user.is_superuser and member is None:
        raise PermissionDenied("An active school membership is required for payroll access.")
    # _workspace has already enforced the exact HR module action permission.
    # This intentionally supports custom roles with explicitly granted access.
    return school, member, campuses


def _require_schoolwide_payroll_scope(request, member):
    """Campus-assigned staff cannot inspect or operate a school-wide payroll run.

    PayrollRun is currently a school-wide object. Until runs can be partitioned
    safely by campus, only central school roles (or unassigned custom-role
    operators with explicit HR permissions) may access run-level payroll data.
    """
    if request.user.is_superuser or (member and member.role in {"admin", "headmaster", "central_bursar"}):
        return
    if member and CampusUserAssignment.objects.filter(
        school_user=member, is_active=True,
    ).exists():
        raise PermissionDenied(
            "School-wide payroll is restricted to central payroll operators. "
            "Campus-scoped payroll runs are not yet available."
        )


@login_required
def leave_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = LeaveRequest.objects.filter(employee__in=employees).select_related("employee", "leave_type", "reviewed_by")
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Leave management",
        "columns": [("Employee", "employee"), ("Leave type", "leave_type"), ("From", "start_date"), ("To", "end_date"), ("Days", "requested_days"), ("Status", "get_status_display")],
        "empty_message": "No leave requests have been submitted.", "create_url": "hr:leave_create", "create_label": "Submit leave request", "action_type": "leave",
    })


@login_required
def staff_attendance_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = StaffAttendance.objects.filter(employee__in=employees).select_related("employee", "campus", "recorded_by")
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Staff attendance",
        "columns": [("Employee", "employee"), ("Date", "attendance_date"), ("Campus", "campus"), ("Status", "get_status_display"), ("Hours", "hours_worked")],
        "empty_message": "No staff attendance has been recorded.", "create_url": "hr:staff_attendance_create", "create_label": "Record attendance", "action_type": "attendance",
    })


@login_required
def overtime_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = OvertimeRequest.objects.filter(employee__in=employees).select_related("employee", "reviewed_by")
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Overtime requests",
        "columns": [("Employee", "employee"), ("Date", "work_date"), ("Hours", "hours"), ("Status", "get_status_display"), ("Reviewed by", "reviewed_by")],
        "empty_message": "No overtime requests have been submitted.", "create_url": "hr:overtime_create", "create_label": "Submit overtime", "action_type": "overtime",
    })


@login_required
@require_http_methods(["GET", "POST"])
def payroll_calendar(request):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    if request.method == "POST" and request.POST.get("action") == "create":
        form = PayrollWorkCalendarDayForm(request.POST)
        if form.is_valid():
            day = form.save(commit=False)
            day.school = school
            day.created_by = request.user
            try:
                day.full_clean()
                day.save()
            except ValidationError as exc:
                form.add_error(None, exc.messages)
            else:
                messages.success(request, "School payroll calendar day saved.")
                return redirect("hr:payroll_calendar")
        import_form = PayrollCalendarImportForm()
    elif request.method == "POST" and request.POST.get("action") == "import":
        form = PayrollWorkCalendarDayForm()
        import_form = PayrollCalendarImportForm(request.POST, request.FILES)
        if import_form.is_valid():
            upload = import_form.cleaned_data["file"]
            if upload.size > 2 * 1024 * 1024:
                import_form.add_error("file", "Calendar CSV must not exceed 2 MB.")
            else:
                try:
                    decoded = upload.read().decode("utf-8-sig")
                    reader = csv.DictReader(io.StringIO(decoded))
                    required = {"date", "day_type"}
                    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
                        raise ValidationError("CSV must contain date and day_type columns.")
                    rows = list(reader)
                    if not rows or len(rows) > 400:
                        raise ValidationError("Upload between 1 and 400 calendar rows per file.")
                    seen = set()
                    with transaction.atomic():
                        for row in rows:
                            calendar_date = date.fromisoformat((row.get("date") or "").strip())
                            if calendar_date in seen:
                                raise ValidationError(f"Duplicate calendar date {calendar_date} in the uploaded file.")
                            seen.add(calendar_date)
                            day_type = (row.get("day_type") or "").strip().lower()
                            standard_hours_raw = (row.get("standard_hours") or "").strip()
                            standard_hours = Decimal(standard_hours_raw) if standard_hours_raw else None
                            day = PayrollWorkCalendarDay.objects.filter(
                                school=school, calendar_date=calendar_date,
                            ).first() or PayrollWorkCalendarDay(school=school, calendar_date=calendar_date)
                            day.day_type = day_type
                            day.standard_hours = standard_hours
                            day.description = (row.get("description") or "").strip()[:160]
                            day.created_by = request.user
                            day.full_clean()
                            day.save()
                except (UnicodeDecodeError, csv.Error, ValueError, InvalidOperation, ValidationError) as exc:
                    import_form.add_error("file", exc.messages if isinstance(exc, ValidationError) else f"Check the file: {exc}")
                else:
                    from audittrail.services import record_event
                    record_event(
                        school=school, actor=request.user, action="create", module="hr-payroll",
                        summary="Imported dated school payroll calendar",
                        changes={"row_count": len(rows)},
                    )
                    messages.success(request, f"Imported {len(rows)} dated payroll calendar entries.")
                    return redirect("hr:payroll_calendar")
        form = PayrollWorkCalendarDayForm()
    else:
        form = PayrollWorkCalendarDayForm()
        import_form = PayrollCalendarImportForm()
    records = PayrollWorkCalendarDay.objects.filter(school=school).order_by("-calendar_date")
    return render(request, "hr/payroll_calendar.html", {
        "form": form, "import_form": import_form, "records": records,
        "page_heading": "School payroll calendar",
    })


@login_required
def payroll_period_list(request):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    records = PayrollPeriod.objects.filter(school=school)
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Payroll periods",
        "columns": [("Period", "name"), ("Start", "start_date"), ("End", "end_date"), ("Payment date", "payment_date"), ("Status", "get_status_display")],
        "empty_message": "No payroll periods have been configured.", "create_url": "hr:payroll_period_create", "create_label": "Create payroll period", "action_type": "period",
    })


@login_required
def payroll_run_list(request):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    records = PayrollRun.objects.filter(school=school).select_related("period", "calculated_by", "reviewed_by", "approved_by")
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Payroll runs",
        "columns": [("Run", "run_number"), ("Period", "period"), ("Status", "get_status_display"), ("Calculated", "calculated_at"), ("Reviewed", "reviewed_at")],
        "empty_message": "No payroll runs have been created.", "create_url": "hr:payroll_run_create", "create_label": "Create payroll run", "action_type": "run",
    })



@login_required
@require_http_methods(["GET", "POST"])
def leave_create(request):
    school, member, campuses = _workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = LeaveRequestForm(request.POST or None, employees=employees, school=school)
    if request.method == "POST" and form.is_valid():
        leave = form.save()
        messages.success(request, "Leave request submitted for review.")
        return redirect("hr:leave_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Submit leave request"})


@login_required
@require_POST
def leave_review(request, pk):
    school, member, campuses = _workspace(request, "approve")
    employees = _employee_scope(school, member, campuses, request.user)
    leave = get_object_or_404(LeaveRequest.objects.filter(employee__in=employees), pk=pk)
    decision = request.POST.get("decision")
    if decision not in ("approve", "reject"):
        messages.error(request, "Choose approve or reject.")
        return redirect("hr:leave_list")
    try:
        review_leave_request(request=leave, reviewer=request.user, approve=decision == "approve", review_note=request.POST.get("review_note", ""))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Leave request {'approved' if decision == 'approve' else 'rejected'}.")
    return redirect("hr:leave_list")


@login_required
@require_POST
def leave_cancel(request, pk):
    school, member, campuses = _workspace(request, "approve")
    employees = _employee_scope(school, member, campuses, request.user)
    leave = get_object_or_404(LeaveRequest.objects.filter(employee__in=employees), pk=pk)
    try:
        cancel_leave_request(request=leave, actor=request.user, note=request.POST.get("review_note", ""))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Leave request cancelled.")
    return redirect("hr:leave_list")


@login_required
@require_http_methods(["GET", "POST"])
def staff_attendance_create(request):
    school, member, campuses = _workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = StaffAttendanceForm(request.POST or None, employees=employees, campuses=campuses)
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data
        try:
            record_staff_attendance(
                employee=values["employee"], attendance_date=values["attendance_date"],
                status=values["status"], recorded_by=request.user, campus=values["campus"],
                check_in=values["check_in"], check_out=values["check_out"],
                hours_worked=values["hours_worked"], notes=values["notes"],
            )
        except ValidationError as exc:
            form.add_error(None, exc.messages)
        else:
            messages.success(request, "Staff attendance recorded.")
            return redirect("hr:staff_attendance_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Record staff attendance"})


@login_required
@require_http_methods(["GET", "POST"])
def staff_attendance_edit(request, pk):
    school, member, campuses = _workspace(request, "edit")
    employees = _employee_scope(school, member, campuses, request.user)
    entry = get_object_or_404(StaffAttendance.objects.filter(employee__in=employees), pk=pk)
    form = StaffAttendanceForm(request.POST or None, instance=entry, employees=employees, campuses=campuses)
    form.fields["employee"].disabled = True
    if request.method == "POST" and form.is_valid():
        try:
            update_staff_attendance(entry=form.save(commit=False), actor=request.user)
        except ValidationError as exc:
            form.add_error(None, exc.messages)
        else:
            messages.success(request, "Staff attendance corrected.")
            return redirect("hr:staff_attendance_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Correct staff attendance"})


@login_required
@require_http_methods(["GET", "POST"])
def staff_attendance_register(request):
    """Record one day for all staff; payroll needs a record per person per working day."""
    school, member, campuses = _workspace(request, "create")
    raw_date = request.POST.get("date") or request.GET.get("date")
    try:
        day = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        messages.error(request, "Enter a valid date.")
        return redirect("hr:staff_attendance_register")
    recorded = StaffAttendance.objects.filter(attendance_date=day).values("employee_id")
    employees = _employee_scope(school, member, campuses, request.user).filter(
        status__in=("active", "on_leave"), hire_date__lte=day,
    ).exclude(pk__in=recorded)
    rows = [{"employee": employee, "status": "present", "hours": "8", "error": ""} for employee in employees]
    if request.method == "POST":
        valid_statuses = dict(StaffAttendance.STATUSES)
        saved, failed = 0, 0
        for row in rows:
            employee = row["employee"]
            row["status"] = request.POST.get(f"status_{employee.pk}", "")
            row["hours"] = (request.POST.get(f"hours_{employee.pk}") or "0").strip()
            if not row["status"]:
                continue
            try:
                if row["status"] not in valid_statuses:
                    raise ValidationError("Choose a valid status.")
                worked = row["status"] in ("present", "late", "remote")
                hours = Decimal(row["hours"]) if worked else Decimal("0.00")
                if worked and not (Decimal("0") < hours <= Decimal("24")):
                    raise ValidationError("Enter the hours worked.")
                record_staff_attendance(
                    employee=employee, attendance_date=day, status=row["status"],
                    recorded_by=request.user, campus=employee.primary_campus, hours_worked=hours,
                )
            except InvalidOperation:
                row["error"], failed = "Enter the hours as a number.", failed + 1
            except ValidationError as exc:
                row["error"], failed = " ".join(exc.messages), failed + 1
            else:
                row["saved"] = True
                saved += 1
        if saved:
            messages.success(request, f"Attendance recorded for {saved} employee(s) on {day:%d %b %Y}.")
        if not failed:
            return redirect("hr:staff_attendance_list")
        rows = [row for row in rows if not row.get("saved")]
    return render(request, "hr/attendance_register.html", {
        "rows": rows, "day": day, "statuses": StaffAttendance.STATUSES,
        "page_heading": "Daily staff register",
    })


@login_required
@require_http_methods(["GET", "POST"])
def overtime_create(request):
    school, member, campuses = _workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = OvertimeRequestForm(request.POST or None, employees=employees)
    if request.method == "POST" and form.is_valid() and _save_form(form, requested_by=request.user):
        messages.success(request, "Overtime request submitted for approval.")
        return redirect("hr:overtime_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Submit overtime request"})


@login_required
@require_POST
def overtime_review(request, pk):
    school, member, campuses = _workspace(request, "approve")
    employees = _employee_scope(school, member, campuses, request.user)
    overtime = get_object_or_404(OvertimeRequest.objects.filter(employee__in=employees), pk=pk)
    decision = request.POST.get("decision")
    if decision not in ("approve", "reject"):
        messages.error(request, "Choose approve or reject.")
        return redirect("hr:overtime_list")
    try:
        review_overtime_request(
            request=overtime, reviewer=request.user, approve=decision == "approve",
            review_note=request.POST.get("review_note", ""),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Overtime request {'approved' if decision == 'approve' else 'rejected'}.")
    return redirect("hr:overtime_list")


@login_required
@require_http_methods(["GET", "POST"])
def payroll_period_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    _require_schoolwide_payroll_scope(request, member)
    form = PayrollPeriodForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid() and _save_form(form):
        messages.success(request, "Payroll period created.")
        return redirect("hr:payroll_period_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Create payroll period"})


@login_required
@require_http_methods(["GET", "POST"])
def payroll_run_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    _require_schoolwide_payroll_scope(request, member)
    form = PayrollRunForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid() and _save_form(form):
        messages.success(request, "Payroll run created in draft.")
        return redirect("hr:payroll_run_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Create payroll run"})


@login_required
def payroll_run_detail(request, pk):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(
        PayrollRun.objects.select_related("period", "calculated_by", "reviewed_by"),
        school=school, pk=pk,
    )
    lines = run.lines.select_related("employee").order_by(
        "employee__last_name", "employee__first_name", "currency", "category", "component_code"
    )
    return render(request, "hr/payroll_run_detail.html", {
        "run": run,
        "is_synthetic_demo_run": bool(getattr(school, "is_demo", False) and run.run_number.startswith("DEMO-PAY-")),
        "lines": lines,
        "currency_summary": payroll_currency_summary(run),
        "employee_count": lines.order_by().values("employee_id").distinct().count(),
        "line_count": lines.count(),
        "is_final_payroll": run.status in ("approved", "posted", "paid"),
        "can_approve_reversal": request.user.is_superuser or has_school_permission(request.user, "hr-payroll", "approve", school),
        "can_edit_payroll": request.user.is_superuser or has_school_permission(request.user, "hr-payroll", "edit", school),
        "can_approve_payroll": request.user.is_superuser or has_school_permission(request.user, "hr-payroll", "approve", school),
        "can_export_payroll": _can(request, school, "export"),
        "can_create_payroll": _can(request, school, "create"),
        "payslips": run.payslips.select_related("employee").all(),
        "payment_batches": run.payment_batches.order_by("currency", "payment_method"),
        "journal_entries": JournalEntry.objects.filter(
            school=school, source="hr_payroll",
            source_object_id__startswith=f"{run.pk}:", status="posted",
        ).exclude(
            pk__in=PayrollJournalReversalRequest.objects.filter(payroll_run=run).values("journal_entry_id"),
        ).prefetch_related("lines", "reversal_entries").order_by("entry_date", "id"),
        "reversal_requests": run.journal_reversal_requests.select_related(
            "journal_entry", "requested_by", "decided_by", "reversal_entry",
        ).all(),
    })


@login_required
@require_POST
def payroll_run_calculate(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    try:
        result = calculate_payroll_run(run=run, actor=request.user)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:payroll_run_detail", pk=run.pk)
    message = f"Payroll snapshot calculated for {result['employee_count']} employees."
    if result["unpaid_employees"]:
        message += f" Left out because they earned nothing in this period: {', '.join(result['unpaid_employees'])}."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": reverse("hr:payroll_run_detail", args=[run.pk])})
    messages.success(request, message)
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_run_review(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    try:
        mark_payroll_run_reviewed(run=run, actor=request.user)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:payroll_run_detail", pk=run.pk)
    message = "Payroll run marked reviewed. A different authorised user must approve it."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": reverse("hr:payroll_run_detail", args=[run.pk])})
    messages.success(request, message)
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_run_approve(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    try:
        approve_payroll_run(run=run, actor=request.user)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:payroll_run_detail", pk=run.pk)
    message = "Payroll approved and immutable employee payslips generated."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": reverse("hr:payroll_run_detail", args=[run.pk])})
    messages.success(request, message)
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_run_void(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    try:
        void_payroll_run(run=run, actor=request.user, reason=request.POST.get("reason", ""))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Payroll run voided. You can create a new run for the same period.")
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_journal_reversal_request(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    from finance.models import JournalEntry
    entry = get_object_or_404(
        JournalEntry, school=school, pk=_posted_pk(request, "journal_entry_id"),
        source="hr_payroll", source_object_id__startswith=f"{run.pk}:",
    )
    try:
        reversal_request = request_payroll_journal_reversal(
            run=run, journal_entry=entry, actor=request.user,
            reason=request.POST.get("reason", ""),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Payroll journal reversal submitted for independent approval.")
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_journal_reversal_decide(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    reversal_request = get_object_or_404(
        PayrollJournalReversalRequest, pk=pk, payroll_run__school=school,
    )
    try:
        decide_payroll_journal_reversal(
            request_id=reversal_request.pk, actor=request.user,
            decision=request.POST.get("decision", ""),
            note=request.POST.get("decision_note", ""),
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Payroll journal reversal decision recorded.")
    return redirect("hr:payroll_run_detail", pk=reversal_request.payroll_run_id)


@login_required
@require_http_methods(["GET", "POST"])
def payroll_accounting_mapping(request):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    mapping = PayrollAccountingMapping.objects.filter(school=school).first() or PayrollAccountingMapping(school=school)
    form = PayrollAccountingMappingForm(request.POST or None, instance=mapping, school=school)
    if request.method == "POST" and form.is_valid():
        if _save_form(form):
            messages.success(request, "Payroll accounting mappings saved.")
            return redirect("hr:dashboard")
    return render(request, "hr/form.html", {
        "form": form, "page_heading": "Payroll accounting mapping",
    })


@login_required
@require_POST
def payroll_remittance_export(request, pk):
    school, member, campuses = _payroll_workspace(request, "export")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(
        PayrollRun, school=school, pk=pk, status__in=("approved", "posted", "paid"),
    )
    component_rules = {
        "PAYE": ("zimra", "PAYE"),
        "AIDS_LEVY": ("zimra", "AIDS_LEVY"),
        "NSSA_EE": ("nssa", "PENSION"),
        "NSSA_ER": ("nssa", "PENSION"),
        "NEC_EE": ("nec", "LEVY"),
        "NEC_ER": ("nec", "LEVY"),
        "APWCS_ER": ("apwcs", "APWCS"),
        "UNION_DUES": ("other", "UNION_DUES"),
    }
    grouped = {}
    for line in run.lines.filter(source="statutory").order_by("component_code", "currency"):
        rule_identity = component_rules.get(line.component_code)
        if not rule_identity:
            continue
        authority, rule_code = rule_identity
        key = (authority, rule_code, line.currency, line.source_reference)
        bucket = grouped.setdefault(key, {
            "authority": authority, "rule_code": rule_code,
            "currency": line.currency, "component": line.component_code,
            "employee_amount": Decimal("0.00"), "employer_amount": Decimal("0.00"),
            "source_reference": line.source_reference,
        })
        if line.category == "deduction":
            bucket["employee_amount"] += line.amount
        elif line.category == "employer":
            bucket["employer_amount"] += line.amount
    if not grouped:
        messages.error(request, "No statutory liabilities exist in this approved payroll run.")
        return redirect("hr:payroll_run_detail", pk=run.pk)

    export_rows = []
    for bucket in grouped.values():
        version = bucket["source_reference"].split()[-1].split(":", 1)[0]
        rule_set = StatutoryRuleSet.objects.filter(
            school=school, authority=bucket["authority"], code=bucket["rule_code"],
            version=version, status="approved",
        ).order_by("-effective_from").first()
        if rule_set is None:
            messages.error(
                request,
                f"Approved rule version {version} for {bucket['authority']} {bucket['rule_code']} was not found.",
            )
            return redirect("hr:payroll_run_detail", pk=run.pk)
        due_date = statutory_remittance_due_date(
            rule_set=rule_set, period_end=run.period.end_date,
        )
        employee_amount = bucket["employee_amount"].quantize(Decimal("0.01"))
        employer_amount = bucket["employer_amount"].quantize(Decimal("0.01"))
        export_rows.append([
            run.run_number, bucket["authority"].upper(), bucket["rule_code"],
            bucket["component"], bucket["currency"], f"{employee_amount:.2f}",
            f"{employer_amount:.2f}", f"{employee_amount + employer_amount:.2f}",
            due_date.isoformat() if due_date else "Not configured",
            rule_set.get_remittance_frequency_display(), version,
            rule_set.source_reference or rule_set.source_title,
        ])
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="academialink-remittances-{run.run_number}.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "Payroll run", "Authority", "Rule code", "Component", "Currency",
        "Employee amount", "Employer amount", "Total remittance",
        "Due date (configured)", "Frequency", "Rule version", "Rule source",
    ])
    writer.writerows(export_rows)
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="export", module="hr-payroll",
        summary=f"Exported statutory remittance schedule for {run.run_number}",
        obj=run, changes={"remittance_groups": len(grouped)},
    )
    return response


@login_required
@require_POST
def payroll_statutory_export(request, pk):
    school, member, campuses = _payroll_workspace(request, "export")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(
        PayrollRun, school=school, pk=pk, status__in=("approved", "posted", "paid"),
    )
    lines = run.lines.filter(source="statutory").select_related("employee").order_by(
        "component_code", "currency", "employee__employee_number",
    )
    if not lines.exists():
        messages.error(request, "No statutory lines exist in this approved payroll run.")
        return redirect("hr:payroll_run_detail", pk=run.pk)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="academialink-statutory-{run.run_number}.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "Payroll run", "Employee number", "Employee name", "Component",
        "Description", "Currency", "Amount", "Rule reference",
    ])
    for line in lines:
        writer.writerow([
            run.run_number, line.employee.employee_number, line.employee.display_name,
            line.component_code, line.component_label, line.currency,
            f"{line.amount:.2f}", line.source_reference,
        ])
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="export", module="hr-payroll",
        summary=f"Exported statutory register for payroll {run.run_number}",
        obj=run, changes={"statutory_line_count": lines.count()},
    )
    return response


@login_required
@require_POST
def payroll_run_post(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    try:
        entries = post_payroll_run_to_accounting(run=run, actor=request.user)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:payroll_run_detail", pk=run.pk)
    message = f"Payroll posted to Accounting in {len(entries)} balanced journal entry/entries."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": reverse("hr:payroll_run_detail", args=[run.pk])})
    messages.success(request, message)
    return redirect("hr:payroll_run_detail", pk=run.pk)


@login_required
@require_POST
def payroll_payment_batch_create(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    run = get_object_or_404(PayrollRun, school=school, pk=pk)
    currency = request.POST.get("currency", "")
    payment_method = request.POST.get("payment_method", "bank")
    try:
        batch = prepare_payroll_payment_batch(
            run=run, currency=currency, payment_method=payment_method, actor=request.user,
        )
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("hr:payroll_run_detail", pk=run.pk)
    message = f"{currency} payment register prepared."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "detail_url": reverse("hr:payroll_run_detail", args=[run.pk])})
    messages.success(request, message)
    return redirect("hr:payroll_payment_batch_detail", pk=batch.pk)


@login_required
def payroll_payment_batch_detail(request, pk):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    batch = get_object_or_404(
        PayrollPaymentBatch.objects.select_related("run", "run__period"),
        pk=pk, run__school=school,
    )
    payments = batch.payments.select_related("employee").order_by("employee__last_name", "employee__first_name")
    return render(request, "hr/payroll_payment_batch_detail.html", {
        "batch": batch, "payments": payments,
    })


@login_required
@require_POST
def payroll_payment_batch_export(request, pk):
    school, member, campuses = _payroll_workspace(request, "export")
    _require_schoolwide_payroll_scope(request, member)
    batch = get_object_or_404(PayrollPaymentBatch, pk=pk, run__school=school)
    if batch.status not in ("ready", "exported"):
        messages.error(request, "Only ready payment batches can be exported.")
        return redirect("hr:payroll_payment_batch_detail", pk=batch.pk)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="academialink-payments-{batch.run.run_number}-{batch.currency}.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "Employee number", "Employee name", "Currency", "Net amount",
        "Payment method", "Bank", "Branch", "Account name", "Masked account reference",
    ])
    for payment in batch.payments.select_related("employee").order_by("employee__employee_number"):
        profile = EmployeePayrollProfile.objects.filter(employee=payment.employee).first()
        writer.writerow([
            payment.employee.employee_number, payment.employee.display_name,
            payment.currency, f"{payment.amount:.2f}", batch.payment_method,
            profile.bank_name if profile else "",
            profile.bank_branch if profile else "",
            profile.account_name if profile else "",
            profile.masked_account_reference if profile else "",
        ])
    batch.status = "exported"
    if not batch.reference:
        batch.reference = f"REGISTER-{batch.pk}-{timezone.now():%Y%m%d%H%M%S}"
    batch.save(update_fields=["status", "reference"])
    from audittrail.services import record_event
    record_event(
        school=school, actor=request.user, action="export", module="hr-payroll",
        summary=f"Exported {batch.currency} payroll payment register",
        obj=batch, changes={"currency": batch.currency, "payment_count": batch.payments.count()},
    )
    return response


@login_required
@require_POST
def payroll_payment_mark_paid(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    payment = get_object_or_404(PayrollPayment, pk=pk, batch__run__school=school)
    try:
        mark_payroll_payment_paid(
            payment=payment, reference=request.POST.get("reference", ""),
            actor=request.user,
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Payment marked paid with the supplied external reference.")
    return redirect("hr:payroll_payment_batch_detail", pk=payment.batch_id)


@login_required
def payroll_slip_detail(request, pk):
    school, member, campuses = _workspace(request)
    slip = get_object_or_404(
        PayrollSlip.objects.select_related("run", "run__period", "employee"),
        pk=pk, run__school=school,
    )
    if member and member.role not in {"admin", "headmaster", "central_bursar"} and not request.user.is_superuser:
        if slip.employee.school_user_id != member.pk:
            raise PermissionDenied("You may only view your own payslip.")
    return render(request, "hr/payroll_slip_detail.html", {
        "slip": slip, "back_url": reverse("hr:payroll_run_detail", args=[slip.run_id]),
    })



@login_required
@require_http_methods(["GET", "POST"])
def employee_payroll_profile(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    employee = get_object_or_404(_employee_scope(school, member, campuses, request.user), pk=pk)
    profile = EmployeePayrollProfile.objects.filter(employee=employee).first() or EmployeePayrollProfile(employee=employee)
    form = EmployeePayrollProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Restricted payroll profile updated.")
        return redirect("hr:employee_list")
    return render(request, "hr/form.html", {
        "form": form, "page_heading": f"Payroll profile · {employee.display_name}",
    })


@login_required
def loan_list(request):
    school, member, campuses = _payroll_workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = EmployeeLoan.objects.filter(employee__in=employees).select_related(
        "employee", "created_by", "approved_by",
    )
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Employee loans & advances",
        "columns": [("Employee", "employee"), ("Reference", "reference"), ("Description", "description"), ("Principal", "principal_amount"), ("Outstanding", "outstanding_balance"), ("Currency", "currency"), ("Status", "get_status_display")],
        "empty_message": "No employee loans or advances have been recorded.",
        "create_url": "hr:loan_create", "create_label": "Record loan / advance",
        "action_type": "loan",
    })


@login_required
@require_http_methods(["GET", "POST"])
def loan_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = EmployeeLoanForm(request.POST or None, employees=employees)
    if request.method == "POST" and form.is_valid() and _save_form(form, created_by=request.user):
        messages.success(request, "Loan or advance saved as a draft. A different authorised user must approve it before payroll deduction.")
        return redirect("hr:loan_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Record employee loan / advance"})


@login_required
@require_POST
def loan_review(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    loan = get_object_or_404(EmployeeLoan, pk=pk, employee__school=school, status="draft")
    try:
        approve_employee_loan(loan=loan, approver=request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Employee loan approved. Scheduled deductions will appear in payroll runs.")
    return redirect("hr:loan_list")


@login_required
def statutory_rule_list(request):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    records = StatutoryRuleSet.objects.filter(school=school).prefetch_related("items")
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Statutory rule sets",
        "columns": [("Authority", "get_authority_display"), ("Code", "code"), ("Version", "version"), ("Currency", "get_currency_scope_display"), ("Effective from", "effective_from"), ("Status", "get_status_display")],
        "empty_message": "No statutory schedules have been configured.", "create_url": "hr:statutory_rule_create", "create_label": "Add rule set", "action_type": "statutory",
    })


@login_required
@require_http_methods(["GET", "POST"])
def statutory_rule_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    _require_schoolwide_payroll_scope(request, member)
    form = StatutoryRuleSetForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        rule_set = _save_form(form)
        if rule_set:
            messages.success(request, "Draft statutory rule set created. Add its rule items before approval.")
            return redirect("hr:statutory_rule_item_create", pk=rule_set.pk)
    return render(request, "hr/form.html", {"form": form, "page_heading": "Create statutory rule set"})


@login_required
@require_http_methods(["GET", "POST"])
def statutory_rule_item_create(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    _require_schoolwide_payroll_scope(request, member)
    rule_set = get_object_or_404(StatutoryRuleSet, school=school, pk=pk, status="draft")
    form = StatutoryRuleItemForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.rule_set = rule_set
        try:
            item.save()
        except ValidationError as exc:
            form.add_error(None, exc.messages)
        else:
            messages.success(request, "Statutory rule item added.")
            return redirect("hr:statutory_rule_list")
    return render(request, "hr/form.html", {
        "form": form, "page_heading": f"Add rule item · {rule_set.name}",
    })


@login_required
@require_POST
def statutory_rule_approve(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    rule_set = get_object_or_404(StatutoryRuleSet, school=school, pk=pk, status="draft")
    if not rule_set.items.exists():
        messages.error(request, "A statutory rule set must contain at least one rule item before approval.")
        return redirect("hr:statutory_rule_list")
    rule_set.status = "approved"
    rule_set.approved_by = request.user
    rule_set.approved_at = timezone.now()
    try:
        rule_set.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Statutory rule set approved and locked.")
    return redirect("hr:statutory_rule_list")


@login_required
def payroll_exchange_rate_list(request):
    school, member, campuses = _payroll_workspace(request)
    _require_schoolwide_payroll_scope(request, member)
    records = PayrollExchangeRate.objects.filter(school=school)
    return render(request, "hr/operations_list.html", {
        "can_create": _can(request, school, "create"), "can_edit": _can(request, school, "edit"),
        "can_approve": _can(request, school, "approve"),
        "records": records, "page_heading": "Payroll exchange rates",
        "columns": [("Pair", "base_currency"), ("Effective date", "effective_date"), ("Rate", "rate"), ("Source", "source"), ("Status", "get_status_display")],
        "empty_message": "No payroll exchange rates have been configured.", "create_url": "hr:exchange_rate_create", "create_label": "Add exchange rate", "action_type": "exchange",
    })


@login_required
@require_http_methods(["GET", "POST"])
def exchange_rate_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    _require_schoolwide_payroll_scope(request, member)
    form = PayrollExchangeRateForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid() and _save_form(form):
        messages.success(request, "Draft exchange rate saved. It must be approved before mixed-currency payroll can use it.")
        return redirect("hr:exchange_rate_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Add payroll exchange rate"})


@login_required
@require_POST
def exchange_rate_approve(request, pk):
    school, member, campuses = _payroll_workspace(request, "approve")
    _require_schoolwide_payroll_scope(request, member)
    rate = get_object_or_404(PayrollExchangeRate, school=school, pk=pk, status="draft")
    rate.status = "approved"
    rate.approved_by = request.user
    rate.approved_at = timezone.now()
    try:
        rate.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Exchange rate approved and locked.")
    return redirect("hr:exchange_rate_list")



@login_required
def salary_adjustment_list(request):
    school, member, campuses = _payroll_workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    records = SalaryAdjustmentRequest.objects.filter(
        employee__in=employees
    ).select_related("employee", "component", "requested_by", "decided_by")
    return render(request, "hr/salary_adjustment_list.html", {
        "records": records, "page_heading": "Salary adjustments",
        "action_type": "salary_adjustment",
        "create_url": "hr:salary_adjustment_create",
        "create_label": "Request adjustment",
        "can_decide": request.user.is_superuser or has_school_permission(request.user, "hr-payroll", "approve", school),
    })


@login_required
@require_http_methods(["GET", "POST"])
def salary_adjustment_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    form = SalaryAdjustmentRequestForm(request.POST or None, employees=employees, school=school)
    if request.method == "POST" and form.is_valid() and _save_form(form, requested_by=request.user):
        messages.success(request, "Salary adjustment submitted for independent approval. It will not affect payroll until approved.")
        return redirect("hr:salary_adjustment_list")
    return render(request, "hr/form.html", {"form": form, "page_heading": "Request salary adjustment"})


@login_required
@require_POST
def salary_adjustment_decide(request, pk):
    school, member, campuses = _payroll_workspace(
        request, "create" if request.POST.get("decision") == "cancel" else "approve"
    )
    record = get_object_or_404(
        SalaryAdjustmentRequest.objects.select_related("employee"),
        pk=pk, employee__school=school,
    )
    try:
        if request.POST.get("decision") == "cancel":
            cancel_salary_adjustment(request_id=record.pk, actor=request.user)
            messages.success(request, "Salary adjustment request cancelled.")
        else:
            decide_salary_adjustment(
                request_id=record.pk, actor=request.user,
                decision=request.POST.get("decision", ""),
                note=request.POST.get("decision_note", ""),
            )
            messages.success(request, "Salary adjustment decision recorded.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("hr:salary_adjustment_list")
