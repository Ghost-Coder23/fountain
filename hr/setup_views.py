"""Set-up records that leave and payroll depend on, and staff self-service.

Leave types, leave balances, salary components and salary structures are
required by leave approval and payroll calculation.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from core.services import user_can_access_module
from core.utils import get_default_school

from .forms import (
    DepartmentForm, EmploymentContractForm, JobPositionForm, LeaveBalanceEntryForm, LeaveTypeForm,
    OwnLeaveRequestForm, SalaryComponentForm, SalaryStructureForm, SalaryStructureLineForm,
)
from .models import (
    Department, Employee, EmploymentContract, JobPosition, LeaveBalanceEntry, LeaveRequest,
    LeaveType, PayrollSlip, SalaryComponent, SalaryStructure, SalaryStructureLine,
)
from .payroll_services import FINAL_RUN_STATUSES, _audit_hr, cancel_leave_request
from .views import _can, _employee_scope, _payroll_workspace, _save_form, _workspace


def _form_page(request, *, form, heading, success, back, attributes=None, back_args=()):
    """Show a create/edit form and save it when it is valid."""
    if request.method == "POST" and form.is_valid() and _save_form(form, **(attributes or {})):
        messages.success(request, success)
        return redirect(back, *back_args)
    return render(request, "hr/form.html", {
        "form": form, "page_heading": heading, "cancel_url": reverse(back, args=back_args),
    })


@login_required
@require_http_methods(["GET", "POST"])
def department_edit(request, pk):
    school, member, campuses = _workspace(request, "edit")
    record = get_object_or_404(Department, school=school, pk=pk)
    form = DepartmentForm(request.POST or None, instance=record, school=school, campuses=campuses)
    return _form_page(
        request, form=form, heading="Edit department",
        success="Department updated.", back="hr:department_list",
    )


@login_required
@require_http_methods(["GET", "POST"])
def position_edit(request, pk):
    school, member, campuses = _workspace(request, "edit")
    record = get_object_or_404(JobPosition, school=school, pk=pk)
    form = JobPositionForm(request.POST or None, instance=record, school=school, campuses=campuses)
    return _form_page(
        request, form=form, heading="Edit job position",
        success="Job position updated.", back="hr:position_list",
    )


@login_required
@require_http_methods(["GET", "POST"])
def contract_edit(request, pk):
    """Activate, correct or end a contract. Approved payslips keep their own snapshot."""
    school, member, campuses = _workspace(request, "edit")
    employees = _employee_scope(school, member, campuses, request.user)
    record = get_object_or_404(EmploymentContract, employee__in=employees, pk=pk)
    tracked = ("status", "start_date", "end_date", "base_salary", "currency", "pay_frequency", "salary_structure_id")
    before = {name: str(getattr(record, name)) for name in tracked}
    form = EmploymentContractForm(
        request.POST or None, request.FILES or None, instance=record, school=school, employees=employees,
    )
    if request.method == "POST" and form.is_valid() and _save_form(form):
        after = {name: str(getattr(record, name)) for name in tracked}
        _audit_hr(
            school=school, actor=request.user, action="update",
            summary=f"Updated employment contract {record.contract_number}",
            obj=record, changes={"before": before, "after": after},
        )
        messages.success(request, "Employment contract updated.")
        return redirect("hr:contract_list")
    return render(request, "hr/form.html", {
        "form": form, "page_heading": f"Edit contract {record.contract_number}",
        "cancel_url": reverse("hr:contract_list"),
    })


@login_required
def leave_type_list(request):
    school, member, campuses = _workspace(request)
    rows = [{
        "cells": [item.code, item.name, "Paid" if item.paid else "Unpaid",
                  item.annual_entitlement_days, "Active" if item.active else "Inactive"],
        "url": reverse("hr:leave_type_edit", args=[item.pk]),
    } for item in LeaveType.objects.filter(school=school)]
    return render(request, "hr/setup_list.html", {
        "page_heading": "Leave types", "intro": "Staff can only request leave types listed here.",
        "columns": ["Code", "Leave type", "Pay", "Days per year", "Status"], "rows": rows,
        "can_edit": _can(request, school, "edit"), "can_create": _can(request, school, "create"),
        "create_url": reverse("hr:leave_type_create"), "create_label": "Add leave type",
        "back_url": reverse("hr:leave_list"), "back_label": "Leave requests",
        "empty_message": "No leave types yet. Add the first one so that staff can request leave.",
    })


@login_required
@require_http_methods(["GET", "POST"])
def leave_type_create(request):
    school, member, campuses = _workspace(request, "create")
    return _form_page(
        request, form=LeaveTypeForm(request.POST or None, school=school), heading="Add leave type",
        success="Leave type added.", back="hr:leave_type_list",
    )


@login_required
@require_http_methods(["GET", "POST"])
def leave_type_edit(request, pk):
    school, member, campuses = _workspace(request, "edit")
    record = get_object_or_404(LeaveType, school=school, pk=pk)
    return _form_page(
        request, form=LeaveTypeForm(request.POST or None, instance=record, school=school),
        heading="Edit leave type", success="Leave type updated.", back="hr:leave_type_list",
    )


@login_required
def leave_balance_list(request):
    school, member, campuses = _workspace(request)
    employees = _employee_scope(school, member, campuses, request.user)
    balances = LeaveBalanceEntry.objects.filter(employee__in=employees).order_by().values(
        "employee__employee_number", "employee__first_name", "employee__last_name", "leave_type__name",
    ).annotate(balance=Sum("days")).order_by("employee__last_name", "employee__first_name", "leave_type__name")
    rows = [{"cells": [
        item["employee__employee_number"],
        f"{item['employee__first_name']} {item['employee__last_name']}",
        item["leave_type__name"], item["balance"],
    ]} for item in balances]
    return render(request, "hr/setup_list.html", {
        "page_heading": "Leave balances",
        "intro": "Paid leave can only be approved when the employee has enough days. Approved leave is deducted automatically.",
        "columns": ["Employee no.", "Employee", "Leave type", "Days available"], "rows": rows,
        "can_create": _can(request, school, "create"),
        "create_url": reverse("hr:leave_balance_add"), "create_label": "Add leave days",
        "back_url": reverse("hr:leave_list"), "back_label": "Leave requests",
        "empty_message": "No leave days have been given yet. Add an opening balance or accrual for each employee.",
    })


@login_required
@require_http_methods(["GET", "POST"])
def leave_balance_add(request):
    school, member, campuses = _workspace(request, "create")
    employees = _employee_scope(school, member, campuses, request.user)
    return _form_page(
        request, form=LeaveBalanceEntryForm(request.POST or None, employees=employees, school=school),
        heading="Add leave days", success="Leave balance updated.", back="hr:leave_balance_list",
        attributes={"created_by": request.user},
    )


@login_required
def salary_component_list(request):
    school, member, campuses = _payroll_workspace(request)
    rows = [{
        "cells": [item.code, item.name, item.get_category_display(),
                  "Yes" if item.taxable else "No", "Yes" if item.pensionable else "No",
                  "Active" if item.active else "Inactive"],
        "url": reverse("hr:salary_component_edit", args=[item.pk]),
    } for item in SalaryComponent.objects.filter(school=school)]
    return render(request, "hr/setup_list.html", {
        "page_heading": "Salary components",
        "intro": "Allowances, bonuses and deductions. Basic salary comes from the contract; statutory deductions come from the statutory rules.",
        "columns": ["Code", "Component", "Category", "Taxable", "Pensionable", "Status"], "rows": rows,
        "can_edit": _can(request, school, "edit"), "can_create": _can(request, school, "create"),
        "create_url": reverse("hr:salary_component_create"), "create_label": "Add component",
        "back_url": reverse("hr:salary_structure_list"), "back_label": "Salary structures",
        "empty_message": "No salary components yet.",
    })


@login_required
@require_http_methods(["GET", "POST"])
def salary_component_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    return _form_page(
        request, form=SalaryComponentForm(request.POST or None, school=school), heading="Add salary component",
        success="Salary component added.", back="hr:salary_component_list",
    )


@login_required
@require_http_methods(["GET", "POST"])
def salary_component_edit(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    record = get_object_or_404(SalaryComponent, school=school, pk=pk)
    return _form_page(
        request, form=SalaryComponentForm(request.POST or None, instance=record, school=school),
        heading="Edit salary component", success="Salary component updated.", back="hr:salary_component_list",
    )


@login_required
def salary_structure_list(request):
    school, member, campuses = _payroll_workspace(request)
    rows = [{
        "cells": [item.code, item.name, item.get_pay_frequency_display(), item.lines.count(),
                  "Active" if item.active else "Inactive"],
        "url": reverse("hr:salary_structure_detail", args=[item.pk]), "url_label": "Open",
    } for item in SalaryStructure.objects.filter(school=school)]
    return render(request, "hr/setup_list.html", {
        "page_heading": "Salary structures",
        "intro": "Each contract needs a salary structure. A structure without lines pays basic salary only.",
        "columns": ["Code", "Structure", "Pay frequency", "Lines", "Status"], "rows": rows,
        "can_edit": True, "can_create": _can(request, school, "create"),
        "create_url": reverse("hr:salary_structure_create"), "create_label": "Add structure",
        "back_url": reverse("hr:salary_component_list"), "back_label": "Salary components",
        "empty_message": "No salary structures yet. Add one before creating contracts.",
    })


@login_required
@require_http_methods(["GET", "POST"])
def salary_structure_create(request):
    school, member, campuses = _payroll_workspace(request, "create")
    return _form_page(
        request, form=SalaryStructureForm(request.POST or None, school=school), heading="Add salary structure",
        success="Salary structure added.", back="hr:salary_structure_list",
    )


@login_required
def salary_structure_detail(request, pk):
    school, member, campuses = _payroll_workspace(request)
    structure = get_object_or_404(SalaryStructure, school=school, pk=pk)
    rows = []
    for line in structure.lines.select_related("component"):
        if line.amount_type == "percent_basic":
            amount = f"{line.amount.normalize():f}% of basic"
        else:
            amount = f"{line.currency} {line.amount:.2f}"
        until = f" to {line.effective_to:%d %b %Y}" if line.effective_to else " onwards"
        rows.append({
            "cells": [
                line.component.name, line.component.get_category_display(), amount,
                f"{line.effective_from:%d %b %Y}{until}", "Active" if line.active else "Inactive",
            ],
            "url": reverse("hr:salary_structure_line_edit", args=[line.pk]),
        })
    can_edit = _can(request, school, "edit")
    return render(request, "hr/setup_list.html", {
        "page_heading": structure.name,
        "intro": structure.description or "Amounts added to basic salary for every contract on this structure.",
        "columns": ["Component", "Category", "Amount", "Effective", "Status"], "rows": rows,
        "can_edit": can_edit, "can_create": _can(request, school, "create"),
        "create_url": reverse("hr:salary_structure_line_add", args=[structure.pk]), "create_label": "Add line",
        "extra_url": reverse("hr:salary_structure_edit", args=[structure.pk]) if can_edit else "",
        "extra_label": "Edit structure",
        "back_url": reverse("hr:salary_structure_list"), "back_label": "Salary structures",
        "empty_message": "No lines yet. Contracts on this structure are paid basic salary only.",
    })


@login_required
@require_http_methods(["GET", "POST"])
def salary_structure_edit(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    record = get_object_or_404(SalaryStructure, school=school, pk=pk)
    return _form_page(
        request, form=SalaryStructureForm(request.POST or None, instance=record, school=school),
        heading="Edit salary structure", success="Salary structure updated.",
        back="hr:salary_structure_detail", back_args=(record.pk,),
    )


@login_required
@require_http_methods(["GET", "POST"])
def salary_structure_line_add(request, pk):
    school, member, campuses = _payroll_workspace(request, "create")
    structure = get_object_or_404(SalaryStructure, school=school, pk=pk)
    return _form_page(
        request, form=SalaryStructureLineForm(request.POST or None, structure=structure),
        heading=f"Add line · {structure.name}", success="Structure line added.",
        back="hr:salary_structure_detail", back_args=(structure.pk,),
    )


@login_required
@require_http_methods(["GET", "POST"])
def salary_structure_line_edit(request, pk):
    school, member, campuses = _payroll_workspace(request, "edit")
    line = get_object_or_404(SalaryStructureLine.objects.select_related("structure"), structure__school=school, pk=pk)
    return _form_page(
        request, form=SalaryStructureLineForm(request.POST or None, instance=line, structure=line.structure),
        heading=f"Edit line · {line.structure.name}", success="Structure line updated.",
        back="hr:salary_structure_detail", back_args=(line.structure_id,),
    )


# --- Staff self-service -----------------------------------------------------

def _own_employee(request):
    """The signed-in person's own employee record; no HR permission is needed."""
    school = get_default_school()
    if not school or not user_can_access_module(user=request.user, school=school, module_key="hr-payroll"):
        raise PermissionDenied("HR & Payroll is not active for this school.")
    employee = Employee.objects.filter(
        school=school, school_user__user=request.user, school_user__is_active=True,
    ).first()
    if employee is None:
        raise PermissionDenied("Your login is not linked to an employee record. Ask the school office to link it.")
    return employee


@login_required
def my_employment(request):
    employee = _own_employee(request)
    balances = employee.leave_ledger.order_by().values("leave_type__name").annotate(
        balance=Sum("days"),
    ).order_by("leave_type__name")
    return render(request, "hr/my_employment.html", {
        "employee": employee, "balances": balances,
        "leave_requests": employee.leave_requests.select_related("leave_type"),
        "payslips": employee.payslips.filter(
            run__status__in=FINAL_RUN_STATUSES,
        ).select_related("run__period").order_by("-run__period__start_date"),
    })


@login_required
@require_http_methods(["GET", "POST"])
def my_leave_request(request):
    employee = _own_employee(request)
    return _form_page(
        request, form=OwnLeaveRequestForm(request.POST or None, employee=employee),
        heading="Request leave", success="Leave request sent for approval.", back="hr:my_employment",
    )


@login_required
@require_POST
def my_leave_cancel(request, pk):
    employee = _own_employee(request)
    leave = get_object_or_404(LeaveRequest, employee=employee, pk=pk)
    if leave.status != "pending":
        messages.error(request, "Only pending requests can be cancelled. Ask the school office to cancel approved leave.")
        return redirect("hr:my_employment")
    try:
        cancel_leave_request(request=leave, actor=request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Leave request cancelled.")
    return redirect("hr:my_employment")


@login_required
def my_payslip(request, pk):
    employee = _own_employee(request)
    slip = get_object_or_404(
        PayrollSlip.objects.select_related("run"),
        employee=employee, run__status__in=FINAL_RUN_STATUSES, pk=pk,
    )
    return render(request, "hr/payroll_slip_detail.html", {"slip": slip, "back_url": reverse("hr:my_employment")})
