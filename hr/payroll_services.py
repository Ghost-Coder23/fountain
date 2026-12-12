from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import (
    EmployeePayItem, EmploymentContract, PayrollLine, PayrollPayment,
    PayrollPaymentBatch, PayrollRun, SalaryStructureLine, StatutoryRuleSet,
)


def effective_rule_set(*, school, authority, code, currency_scope, on_date):
    """Return the approved rule version applicable on a payroll date."""
    return StatutoryRuleSet.objects.filter(
        school=school, authority=authority, code=code, currency_scope=currency_scope,
        status="approved", effective_from__lte=on_date,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)).order_by("-effective_from", "-id").first()


def build_employee_pay_lines(*, contract, on_date):
    """Build deterministic, currency-separated contractual lines.

    This stage deliberately does not invent statutory tax calculations. The
    resulting figures are gross contractual components pending approved,
    effective-dated statutory rules and attendance-based proration.
    """
    if contract.status != "active":
        raise ValidationError("Only an active employment contract can be used for payroll.")
    if contract.start_date > on_date or (contract.end_date and contract.end_date < on_date):
        raise ValidationError("The employment contract is not effective on the payroll date.")
    if not contract.salary_structure_id:
        raise ValidationError("Assign a salary structure before calculating employee pay lines.")

    lines = [{
        "code": "BASIC", "label": "Basic salary", "category": "earning",
        "amount": Decimal(contract.base_salary).quantize(Decimal("0.01")),
        "currency": contract.currency, "taxable": True, "pensionable": True,
        "source": "contract",
    }]
    structure_lines = SalaryStructureLine.objects.filter(
        structure=contract.salary_structure, active=True, effective_from__lte=on_date,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)).select_related(
        "component"
    ).order_by("sequence", "id")
    for item in structure_lines:
        amount = item.amount
        if item.amount_type == "percent_basic":
            amount = Decimal(contract.base_salary) * amount / Decimal("100")
        lines.append({
            "code": item.component.code, "label": item.component.name,
            "category": item.component.category, "amount": amount.quantize(Decimal("0.01")),
            "currency": item.currency, "taxable": item.component.taxable,
            "pensionable": item.component.pensionable, "source": "salary_structure",
        })

    pay_items = EmployeePayItem.objects.filter(
        employee=contract.employee, active=True, start_date__lte=on_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=on_date)).select_related(
        "component"
    ).order_by("component__code", "id")
    for item in pay_items:
        lines.append({
            "code": item.component.code, "label": item.component.name,
            "category": item.component.category, "amount": Decimal(item.amount).quantize(Decimal("0.01")),
            "currency": item.currency, "taxable": item.component.taxable,
            "pensionable": item.component.pensionable, "source": "employee_pay_item",
            "reference": item.reference,
        })
    return lines


@transaction.atomic
def calculate_payroll_run(*, run, actor=None):
    """Snapshot eligible contracts into immutable-after-review payroll lines.

    Calculates the contractual component stage only. Statutory tax, attendance
    proration and final net pay must be applied before a run is approved.
    """
    run = PayrollRun.objects.select_for_update().select_related("period", "school").get(pk=run.pk)
    if run.status not in ("draft", "calculated"):
        raise ValidationError("Only draft or previously calculated payroll runs can be recalculated.")
    if run.period.status == "closed":
        raise ValidationError("A closed payroll period cannot be recalculated.")
    PayrollLine.objects.filter(run=run).delete()
    contracts = EmploymentContract.objects.filter(
        employee__school=run.school, status="active", start_date__lte=run.period.end_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=run.period.start_date)).select_related(
        "employee", "salary_structure"
    ).order_by("employee__employee_number")
    count = 0
    for contract in contracts:
        # Contract salary structures are monthly at this stage. Other pay
        # frequencies need attendance/work-entry proration before production use.
        if contract.pay_frequency != "monthly":
            raise ValidationError(
                f"{contract.employee.employee_number} uses {contract.pay_frequency} pay. "
                "Work-entry proration must be configured before this run can be calculated."
            )
        lines = build_employee_pay_lines(contract=contract, on_date=run.period.end_date)
        for line in lines:
            PayrollLine.objects.create(
                run=run, employee=contract.employee, component_code=line["code"],
                component_label=line["label"], category=line["category"],
                amount=line["amount"], currency=line["currency"], taxable=line["taxable"],
                pensionable=line["pensionable"], source=line["source"],
                source_reference=line.get("reference", ""),
            )
            count += 1
    run.status = "calculated"
    run.calculated_at = timezone.now()
    run.calculated_by = actor
    run.save(update_fields=["status", "calculated_at", "calculated_by"])
    return {"run": run, "employee_count": contracts.count(), "line_count": count}


@transaction.atomic
def mark_payroll_run_reviewed(*, run, actor):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status != "calculated":
        raise ValidationError("Only a calculated payroll run can be marked reviewed.")
    if not run.lines.exists():
        raise ValidationError("A payroll run with no lines cannot be reviewed.")
    run.status = "reviewed"
    run.reviewed_by = actor
    run.reviewed_at = timezone.now()
    run.save(update_fields=["status", "reviewed_by", "reviewed_at"])
    return run


@transaction.atomic
def approve_payroll_run(*, run, actor):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status != "reviewed":
        raise ValidationError("A payroll run must be reviewed before approval.")
    if run.reviewed_by_id == actor.pk:
        raise ValidationError("The reviewer and approver must be different people.")
    # Never label a contractual-only preview as a final payroll approval.
    raise ValidationError(
        "Final approval is disabled until attendance proration and approved "
        "ZIMRA, NSSA, NEC and APWCS calculations are available for this period."
    )


def payroll_currency_summary(run):
    """Return separate gross, employee-deduction and employer-cost totals."""
    rows = run.lines.values("currency", "category").annotate(total=Sum("amount")).order_by("currency", "category")
    result = {}
    for row in rows:
        result.setdefault(row["currency"], {
            "gross_earnings": Decimal("0.00"),
            "employee_deductions": Decimal("0.00"),
            "employer_contributions": Decimal("0.00"),
        })
        key = {
            "earning": "gross_earnings",
            "deduction": "employee_deductions",
            "employer": "employer_contributions",
        }[row["category"]]
        result[row["currency"]][key] += row["total"] or Decimal("0.00")
    return result


@transaction.atomic
def prepare_payroll_payment_batch(*, run, currency, payment_method="bank", actor=None):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status not in ("approved", "posted", "paid"):
        raise ValidationError("Payments can only be prepared from a fully approved payroll run.")
    if currency not in ("USD", "ZWG"):
        raise ValidationError("Choose USD or ZiG for the payment batch.")
    batch, created = PayrollPaymentBatch.objects.get_or_create(
        run=run, currency=currency, payment_method=payment_method,
        defaults={"created_by": actor, "status": "draft"},
    )
    if created:
        totals = run.lines.filter(currency=currency, category="earning").values("employee_id").annotate(
            gross=Sum("amount")
        )
        deductions = {
            row["employee_id"]: row["total"]
            for row in run.lines.filter(currency=currency, category="deduction").values("employee_id").annotate(total=Sum("amount"))
        }
        for row in totals:
            net = (row["gross"] or Decimal("0.00")) - deductions.get(row["employee_id"], Decimal("0.00"))
            if net < 0:
                raise ValidationError("Employee deductions exceed earnings. Resolve the payroll lines before payment.")
            if net > 0:
                PayrollPayment.objects.create(
                    batch=batch, employee_id=row["employee_id"], amount=net,
                    currency=currency, status="pending",
                )
    return batch


@transaction.atomic
def mark_payroll_payment_paid(*, payment, reference, paid_at=None):
    payment = PayrollPayment.objects.select_for_update().select_related("batch", "employee").get(pk=payment.pk)
    if payment.status != "pending":
        raise ValidationError("Only pending payroll payments can be marked paid.")
    if not reference.strip():
        raise ValidationError("A payment reference is required.")
    payment.status = "paid"
    payment.payment_reference = reference.strip()[:100]
    payment.paid_at = paid_at or timezone.now()
    payment.save(update_fields=["status", "payment_reference", "paid_at"])
    batch = payment.batch
    if not batch.payments.filter(status="pending").exists():
        batch.status = "paid"
        batch.completed_at = timezone.now()
        batch.save(update_fields=["status", "completed_at"])
    return payment


from .models import (
    LeaveBalanceEntry, LeaveRequest, OvertimeRequest, StaffAttendance, WorkEntry,
)


@transaction.atomic
def approve_leave_request(*, request, reviewer, review_note=""):
    leave = LeaveRequest.objects.select_for_update().select_related("employee", "leave_type").get(pk=request.pk)
    if leave.status != "pending":
        raise ValidationError("Only pending leave requests can be reviewed.")
    if leave.employee.school_id != leave.leave_type.school_id:
        raise ValidationError("Employee and leave type must belong to the same school.")
    if leave.leave_type.paid:
        balance = LeaveBalanceEntry.objects.filter(
            employee=leave.employee, leave_type=leave.leave_type,
        ).aggregate(total=Sum("days"))["total"] or Decimal("0.00")
        if balance < leave.requested_days:
            raise ValidationError(
                f"Insufficient leave balance. Available: {balance} days; requested: {leave.requested_days}."
            )
        LeaveBalanceEntry.objects.create(
            employee=leave.employee, leave_type=leave.leave_type,
            entry_date=leave.start_date, days=-leave.requested_days,
            entry_type="taken", reference=f"LEAVE-{leave.pk}",
            note=f"Approved leave {leave.start_date} to {leave.end_date}",
            created_by=reviewer,
        )
    leave.status = "approved"
    leave.reviewed_by = reviewer
    leave.reviewed_at = timezone.now()
    leave.review_note = review_note
    leave.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    return leave


@transaction.atomic
def review_leave_request(*, request, reviewer, approve, review_note=""):
    if approve:
        return approve_leave_request(request=request, reviewer=reviewer, review_note=review_note)
    leave = LeaveRequest.objects.select_for_update().get(pk=request.pk)
    if leave.status != "pending":
        raise ValidationError("Only pending leave requests can be reviewed.")
    leave.status = "rejected"
    leave.reviewed_by = reviewer
    leave.reviewed_at = timezone.now()
    leave.review_note = review_note
    leave.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    return leave


@transaction.atomic
def record_staff_attendance(*, employee, attendance_date, status, recorded_by, campus=None,
                             check_in=None, check_out=None, hours_worked=Decimal("0.00"), notes=""):
    entry = StaffAttendance(
        employee=employee, campus=campus, attendance_date=attendance_date,
        status=status, recorded_by=recorded_by, check_in=check_in,
        check_out=check_out, hours_worked=hours_worked, notes=notes,
    )
    entry.full_clean()
    entry.save()
    if status in ("present", "late", "remote") and hours_worked > 0:
        WorkEntry.objects.create(
            employee=employee, work_date=attendance_date, source="attendance",
            regular_hours=hours_worked, paid_days=Decimal("1.00"),
            approved=True, reference=f"ATT-{entry.pk}", created_by=recorded_by,
        )
    return entry


@transaction.atomic
def review_overtime_request(*, request, reviewer, approve, review_note=""):
    overtime = OvertimeRequest.objects.select_for_update().select_related("employee").get(pk=request.pk)
    if overtime.status != "pending":
        raise ValidationError("Only pending overtime requests can be reviewed.")
    overtime.status = "approved" if approve else "rejected"
    overtime.reviewed_by = reviewer
    overtime.reviewed_at = timezone.now()
    overtime.review_note = review_note
    overtime.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    if approve:
        WorkEntry.objects.create(
            employee=overtime.employee, work_date=overtime.work_date,
            source="overtime", overtime_hours=overtime.hours,
            approved=True, reference=f"OT-{overtime.pk}", created_by=reviewer,
        )
    return overtime
