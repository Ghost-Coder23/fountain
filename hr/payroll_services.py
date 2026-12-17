import calendar
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from schools.models import School, SchoolUser

from .models import (
    EmployeePayItem, EmployeePayrollProfile, EmployeeLoan, EmployeeLoanRepayment, EmploymentContract, PayrollLine, PayrollPayment,
    PayrollAccountingMapping, PayrollExchangeRate, PayrollPaymentBatch, PayrollRun, PayrollSlip, SalaryStructureLine, StatutoryRuleSet,
    StaffAttendance, WorkEntry, LeaveRequest, OvertimeRequest, PayrollWorkCalendarDay,
)


def _audit_hr(*, school, actor, action, summary, obj=None, changes=None, campus=None):
    from audittrail.services import record_event
    record_event(
        school=school, actor=actor, action=action, module="hr-payroll",
        summary=summary, obj=obj, changes=changes or {}, campus=campus,
    )


def _payroll_calendar_context(*, school, period):
    total_calendar_days = (period.end_date - period.start_date).days + 1
    calendar_rows = list(PayrollWorkCalendarDay.objects.filter(
        school=school, calendar_date__range=(period.start_date, period.end_date),
    ).order_by("calendar_date"))
    if calendar_rows:
        if len(calendar_rows) != total_calendar_days:
            raise ValidationError(
                "The dated payroll calendar must contain exactly one entry for every date in the pay period."
            )
        working_rows = [row for row in calendar_rows if row.day_type == "working"]
        if not working_rows:
            raise ValidationError("The payroll calendar contains no working days in this period.")
        if period.scheduled_working_days is not None and period.scheduled_working_days != Decimal(len(working_rows)):
            raise ValidationError(
                "The payroll period working-day divisor does not match the dated school calendar."
            )
        return {
            "has_calendar": True,
            "working_dates": [row.calendar_date for row in working_rows],
            "hours_by_date": {
                row.calendar_date: (
                    Decimal(row.standard_hours) if row.standard_hours is not None
                    else Decimal(period.standard_hours_per_day or 0)
                )
                for row in working_rows
            },
            "scheduled_working_days": Decimal(len(working_rows)),
        }
    if period.scheduled_working_days is None or period.scheduled_working_days <= 0:
        raise ValidationError(
            "Configure a complete dated school calendar or the payroll period working-day divisor before calculating."
        )
    if period.scheduled_working_days != period.scheduled_working_days.to_integral_value():
        raise ValidationError("Attendance-based proration requires a whole-number working-day divisor.")
    return {
        "has_calendar": False, "working_dates": None, "hours_by_date": {},
        "scheduled_working_days": period.scheduled_working_days,
    }


def effective_rule_set(*, school, authority, code, currency_scope, on_date):
    """Return the approved rule version applicable on a payroll date."""
    return StatutoryRuleSet.objects.filter(
        school=school, authority=authority, code=code, currency_scope=currency_scope,
        status="approved", effective_from__lte=on_date,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)).order_by("-effective_from", "-id").first()


FINAL_RUN_STATUSES = ("approved", "posted", "paid")


def _one_off_item_is_due(*, item, period_start, run):
    """A one-off amount is paid in one payroll only, not in every later period."""
    if item.reference:
        paid = PayrollLine.objects.filter(
            employee=item.employee, source="employee_pay_item",
            component_code=item.component.code, source_reference=item.reference,
            run__status__in=FINAL_RUN_STATUSES,
        )
        if run is not None:
            paid = paid.exclude(run=run)
        return not paid.exists()
    return period_start is None or item.start_date >= period_start


def build_employee_pay_lines(*, contract, on_date, basic_salary_amount=None, period_start=None, run=None):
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
        "amount": Decimal(basic_salary_amount if basic_salary_amount is not None else contract.base_salary).quantize(Decimal("0.01")),
        "currency": contract.currency, "taxable": True, "pensionable": True,
        "source": "contract", "prorate": False,
    }]
    structure_lines = SalaryStructureLine.objects.filter(
        structure=contract.salary_structure, active=True, effective_from__lte=on_date,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)).select_related(
        "component"
    ).order_by("sequence", "id")
    for item in structure_lines:
        amount = item.amount
        if item.amount_type == "percent_basic":
            amount = Decimal(basic_salary_amount if basic_salary_amount is not None else contract.base_salary) * amount / Decimal("100")
        lines.append({
            "code": item.component.code, "label": item.component.name,
            "category": item.component.category, "amount": amount.quantize(Decimal("0.01")),
            "currency": item.currency, "taxable": item.component.taxable,
            "pensionable": item.component.pensionable, "source": "salary_structure",
            "prorate": item.amount_type == "fixed",
        })

    pay_items = EmployeePayItem.objects.filter(
        employee=contract.employee, active=True, start_date__lte=on_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=on_date)).select_related(
        "component"
    ).order_by("component__code", "id")
    for item in pay_items:
        if not item.is_recurring and not _one_off_item_is_due(item=item, period_start=period_start, run=run):
            continue
        lines.append({
            "code": item.component.code, "label": item.component.name,
            "category": item.component.category, "amount": Decimal(item.amount).quantize(Decimal("0.01")),
            "currency": item.currency, "taxable": item.component.taxable,
            "pensionable": item.component.pensionable, "source": "employee_pay_item",
            "reference": item.reference, "prorate": True,
        })
    return lines


def _ensure_only_final_run(run):
    """Every run covers all staff, so a second one for the period would pay them twice."""
    other = PayrollRun.objects.filter(
        period_id=run.period_id, status__in=FINAL_RUN_STATUSES,
    ).exclude(pk=run.pk).first()
    if other:
        raise ValidationError(
            f"Payroll run {other.run_number} is already approved for this period. Void this run instead."
        )


@transaction.atomic
def calculate_payroll_run(*, run, actor=None):
    """Build a school-calendar-attendance-prorated and statutory payroll snapshot.

    The school must configure the working-day divisor for the period and
    complete one attendance record per scheduled working day for every
    employee. Missing attendance is an exception, never silently treated as
    a paid day. Statutory schedules must be approved and effective-dated.
    """
    run = PayrollRun.objects.select_for_update().select_related("period", "school").get(pk=run.pk)
    if run.status not in ("draft", "calculated"):
        raise ValidationError("Only draft or previously calculated payroll runs can be recalculated.")
    if run.period.status == "closed":
        raise ValidationError("A closed payroll period cannot be recalculated.")
    period = run.period
    _ensure_only_final_run(run)
    calendar = _payroll_calendar_context(school=run.school, period=period)
    PayrollLine.objects.filter(run=run).delete()
    contracts = list(EmploymentContract.objects.filter(
        employee__school=run.school, employee__status__in=("active", "on_leave"),
        status="active", start_date__lte=period.end_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=period.start_date)).select_related(
        "employee", "salary_structure"
    ).order_by("employee__employee_number"))
    if not contracts:
        raise ValidationError(
            "No active employment contract covers this payroll period. Add or activate contracts first."
        )
    count = 0
    unpaid_employees = []
    for contract in contracts:
        employee = contract.employee
        period_days = (period.end_date - period.start_date).days + 1
        expected_period_days = {
            "weekly": (6, 8), "fortnightly": (13, 15), "monthly": (26, 35),
        }
        if contract.pay_frequency in expected_period_days:
            lower, upper = expected_period_days[contract.pay_frequency]
            if not lower <= period_days <= upper:
                raise ValidationError(
                    f"{employee.employee_number} is paid {contract.pay_frequency}; "
                    f"the payroll period must cover {lower}–{upper} calendar days."
                )
        if not calendar["has_calendar"] and (
            contract.start_date > period.start_date or (contract.end_date and contract.end_date < period.end_date)
        ):
            raise ValidationError(
                f"{employee.employee_number} has a partial-period contract. Import the complete dated school calendar "
                "to allocate only the employee's contracted working days."
            )
        employee_working_dates = calendar["working_dates"]
        if employee_working_dates is not None:
            employee_working_dates = [
                day for day in employee_working_dates
                if day >= contract.start_date and (contract.end_date is None or day <= contract.end_date)
            ]
            expected_days = Decimal(len(employee_working_dates))
            attendance_qs = StaffAttendance.objects.filter(
                employee=employee, attendance_date__range=(period.start_date, period.end_date),
            )
        else:
            expected_days = calendar["scheduled_working_days"]
            attendance_qs = StaffAttendance.objects.filter(
                employee=employee, attendance_date__range=(period.start_date, period.end_date),
            )
        if expected_days <= 0:
            raise ValidationError(f"{employee.employee_number} has no scheduled working days in this contract period.")
        attendance_count = attendance_qs.count()
        if attendance_count != int(expected_days):
            raise ValidationError(
                f"{employee.employee_number}: expected {int(expected_days)} daily attendance records, "
                f"found {attendance_count}. Complete the attendance register before payroll."
            )
        crossing_leave = LeaveRequest.objects.filter(
            employee=employee, status="approved",
            start_date__lte=period.end_date, end_date__gte=period.start_date,
        ).exclude(start_date__gte=period.start_date, end_date__lte=period.end_date)
        for leave in crossing_leave:
            leave_calendar_days = PayrollWorkCalendarDay.objects.filter(
                school=run.school,
                calendar_date__range=(leave.start_date, leave.end_date),
            ).count()
            expected_leave_calendar_days = (leave.end_date - leave.start_date).days + 1
            if leave_calendar_days != expected_leave_calendar_days:
                raise ValidationError(
                    f"{employee.employee_number} has approved leave crossing a payroll-period boundary "
                    "without a complete dated school calendar for accurate allocation."
                )
        work_entries = WorkEntry.objects.filter(
            employee=employee, work_date__range=(period.start_date, period.end_date),
            approved=True,
        )
        if employee_working_dates is not None:
            work_entries = work_entries.filter(
                Q(work_date__in=employee_working_dates) | Q(source="overtime")
            )
        paid_days = work_entries.aggregate(total=Sum("paid_days"))["total"] or Decimal("0.00")
        if paid_days > expected_days:
            raise ValidationError(
                f"{employee.employee_number}: approved paid days exceed the employee's scheduled working days."
            )
        factor = paid_days / expected_days
        expected_hours = Decimal("0.00")
        if employee_working_dates is not None:
            for day in employee_working_dates:
                hours = calendar["hours_by_date"].get(day, Decimal("0.00"))
                if hours <= 0 and (contract.pay_frequency == "hourly" or period.standard_hours_per_day):
                    raise ValidationError(f"Configure standard hours for {day} in the dated payroll calendar.")
                expected_hours += hours
        elif period.standard_hours_per_day:
            expected_hours = expected_days * period.standard_hours_per_day
        if contract.pay_frequency == "daily":
            basic_salary_amount = Decimal(contract.base_salary) * paid_days
        elif contract.pay_frequency == "hourly":
            if expected_hours <= 0:
                raise ValidationError(
                    f"{employee.employee_number}: configure standard hours for all working days before hourly payroll."
                )
            regular_hours = work_entries.aggregate(total=Sum("regular_hours"))["total"] or Decimal("0.00")
            paid_leave_days = work_entries.filter(source="leave").aggregate(total=Sum("paid_days"))["total"] or Decimal("0.00")
            average_hours_per_day = expected_hours / expected_days
            paid_hours = regular_hours + (paid_leave_days * average_hours_per_day)
            factor = min(Decimal("1.00"), paid_hours / expected_hours)
            basic_salary_amount = Decimal(contract.base_salary) * paid_hours
        else:
            basic_salary_amount = Decimal(contract.base_salary) * factor
        pay_lines = build_employee_pay_lines(
            contract=contract, on_date=period.end_date,
            basic_salary_amount=basic_salary_amount,
            period_start=period.start_date, run=run,
        )
        prorated_lines = []
        for line in pay_lines:
            snapshot = dict(line)
            if snapshot["category"] == "earning" and snapshot.get("prorate", True):
                snapshot["amount"] = (Decimal(snapshot["amount"]) * factor).quantize(Decimal("0.01"))
            prorated_lines.append(snapshot)
        earning_currencies = {
            line["currency"] for line in prorated_lines if line["category"] == "earning"
        }
        active_loans = EmployeeLoan.objects.filter(
            employee=employee, status="approved", start_date__lte=period.end_date,
        ).filter(Q(end_date__isnull=True) | Q(end_date__gte=period.start_date)).order_by("id")
        for loan in active_loans:
            if loan.currency not in earning_currencies:
                raise ValidationError(
                    f"{employee.employee_number} has loan {loan.reference} in {loan.currency}, "
                    "but no earnings are available in that currency for repayment."
                )
            repayment = min(loan.installment_amount, loan.outstanding_balance).quantize(Decimal("0.01"))
            if repayment > 0:
                prorated_lines.append({
                    "code": f"LOAN-{loan.pk}", "label": f"Loan repayment · {loan.description}",
                    "category": "deduction", "amount": repayment,
                    "currency": loan.currency, "taxable": False, "pensionable": False,
                    "source": "loan", "reference": f"LOAN:{loan.pk}",
                })
        overtime_entries = list(WorkEntry.objects.filter(
            employee=employee, source="overtime", approved=True,
            work_date__range=(period.start_date, period.end_date), overtime_hours__gt=0,
        ).order_by("work_date", "id"))
        if overtime_entries:
            if expected_hours <= 0:
                raise ValidationError(
                    f"{employee.employee_number}: configure the standard hours per day before calculating approved overtime."
                )
            overtime_rules = effective_rule_set(
                school=run.school, authority="other", code="OVERTIME",
                currency_scope="BOTH", on_date=period.end_date,
            )
            if overtime_rules is None:
                raise ValidationError("An approved, effective-dated OVERTIME rule set is required to pay overtime.")
            if contract.pay_frequency == "hourly":
                hourly_rate = Decimal(contract.base_salary)
            elif contract.pay_frequency == "daily":
                hourly_rate = Decimal(contract.base_salary) / (expected_hours / expected_days)
            else:
                hourly_rate = Decimal(contract.base_salary) / expected_hours
            for work in overtime_entries:
                try:
                    overtime_id = int(work.reference.split("-", 1)[1])
                except (IndexError, ValueError):
                    raise ValidationError(f"{employee.employee_number}: overtime work entry has no valid request reference.")
                overtime_request = OvertimeRequest.objects.filter(
                    pk=overtime_id, employee=employee, work_date=work.work_date,
                    status="approved",
                ).first()
                if overtime_request is None:
                    raise ValidationError(f"{employee.employee_number}: overtime work entry has no approved request.")
                rate_rule = overtime_rules.items.filter(
                    code=overtime_request.overtime_type.upper(),
                    rule_type="fixed", currency__in=(contract.currency, "BOTH"),
                ).order_by("sequence", "id").first()
                if rate_rule is None or rate_rule.rate_percent is None or Decimal(rate_rule.rate_percent) <= 0:
                    raise ValidationError(
                        f"No approved {overtime_request.overtime_type} overtime multiplier is configured for {contract.currency}."
                    )
                overtime_amount = (
                    hourly_rate * Decimal(work.overtime_hours) *
                    Decimal(rate_rule.rate_percent) / Decimal("100")
                ).quantize(Decimal("0.01"))
                if overtime_amount:
                    prorated_lines.append({
                        "code": f"OVERTIME-{work.pk}",
                        "label": f"Approved {overtime_request.get_overtime_type_display()} overtime",
                        "category": "earning", "amount": overtime_amount,
                        "currency": contract.currency, "taxable": rate_rule.taxable,
                        "pensionable": rate_rule.pensionable, "source": "overtime",
                        "reference": f"OT:{overtime_request.pk}:{overtime_rules.version}",
                    })
        if not any(line["category"] == "earning" and line["amount"] > 0 for line in prorated_lines):
            # A whole period without pay (for example unpaid leave) must not
            # stop everyone else's payroll: there is nothing to tax or pay.
            unpaid_employees.append(employee.employee_number)
            continue
        statutory = calculate_employee_statutory_components(
            contract=contract, earning_lines=prorated_lines, on_date=period.end_date,
        )
        all_lines = prorated_lines + statutory["lines"]
        for line in all_lines:
            PayrollLine.objects.create(
                run=run, employee=employee, component_code=line["code"],
                component_label=line["label"], category=line["category"],
                amount=line["amount"], currency=line["currency"], taxable=line["taxable"],
                pensionable=line["pensionable"], source=line["source"],
                source_reference=line.get("reference", ""),
            )
            count += 1
    run.calculation_version = "academialink-zimbabwe-statutory-v3"
    run.status = "calculated"
    run.calculated_at = timezone.now()
    run.calculated_by = actor
    run.save(update_fields=["calculation_version", "status", "calculated_at", "calculated_by"])
    _audit_hr(
        school=run.school, actor=actor, action="update",
        summary=f"Calculated payroll run {run.run_number}",
        obj=run, changes={
            "status": "calculated", "employee_count": len(contracts) - len(unpaid_employees),
            "line_count": count, "without_earnings": unpaid_employees,
        },
    )
    return {
        "run": run, "employee_count": len(contracts) - len(unpaid_employees),
        "line_count": count, "unpaid_employees": unpaid_employees,
    }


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
    _audit_hr(
        school=run.school, actor=actor, action="update",
        summary=f"Marked payroll run {run.run_number} reviewed",
        obj=run, changes={"status": "reviewed"},
    )
    return run


@transaction.atomic
def approve_payroll_run(*, run, actor):
    run = PayrollRun.objects.select_for_update().select_related("period", "school").get(pk=run.pk)
    if run.status != "reviewed":
        raise ValidationError("A payroll run must be reviewed before approval.")
    if run.reviewed_by_id == actor.pk:
        raise ValidationError("The reviewer and approver must be different people.")
    if run.calculation_version != "academialink-zimbabwe-statutory-v3":
        raise ValidationError("This payroll run does not contain a complete statutory calculation snapshot.")
    if not run.lines.exists():
        raise ValidationError("A payroll run with no lines cannot be approved.")

    _ensure_only_final_run(run)

    # Clear the model ordering: ordering columns join the SELECT and make
    # distinct() return the same employee once per payroll line.
    line_employee_ids = list(run.lines.order_by().values_list("employee_id", flat=True).distinct())
    if not line_employee_ids:
        raise ValidationError("A payroll run with no employee earnings cannot be approved.")

    for employee_id in line_employee_ids:
        employee_lines = list(run.lines.filter(employee_id=employee_id).select_related("employee"))
        employee = employee_lines[0].employee
        currencies = sorted({line.currency for line in employee_lines})
        for line in employee_lines:
            if line.source == "loan":
                try:
                    loan_id = int(line.source_reference.split(":", 1)[1])
                except (IndexError, ValueError):
                    raise ValidationError("A loan deduction line has an invalid loan reference.")
                loan = EmployeeLoan.objects.select_for_update().get(
                    pk=loan_id, employee=employee, status="approved",
                )
                EmployeeLoanRepayment.objects.create(
                    loan=loan, payroll_run=run, amount=line.amount, currency=line.currency,
                )
                if loan.outstanding_balance == 0:
                    loan.status = "settled"
                    loan.save(update_fields=["status"])
        lines_snapshot = [{
            "code": line.component_code,
            "label": line.component_label,
            "category": line.category,
            "amount": str(Decimal(line.amount).quantize(Decimal("0.01"))),
            "currency": line.currency,
            "taxable": line.taxable,
            "pensionable": line.pensionable,
            "source": line.source,
            "source_reference": line.source_reference,
        } for line in employee_lines]
        totals = {}
        for currency in currencies:
            gross = sum(
                (Decimal(line.amount) for line in employee_lines
                 if line.currency == currency and line.category == "earning"),
                Decimal("0.00"),
            )
            deductions = sum(
                (Decimal(line.amount) for line in employee_lines
                 if line.currency == currency and line.category == "deduction"),
                Decimal("0.00"),
            )
            employer_cost = sum(
                (Decimal(line.amount) for line in employee_lines
                 if line.currency == currency and line.category == "employer"),
                Decimal("0.00"),
            )
            net = (gross - deductions).quantize(Decimal("0.01"))
            if net < 0:
                raise ValidationError(
                    f"{employee.employee_number} has deductions exceeding earnings in {currency}."
                )
            totals[currency] = {
                "gross": str(gross.quantize(Decimal("0.01"))),
                "employee_deductions": str(deductions.quantize(Decimal("0.01"))),
                "net_pay": str(net),
                "employer_contributions": str(employer_cost.quantize(Decimal("0.01"))),
            }
        if not any(Decimal(item["gross"]) > 0 for item in totals.values()):
            raise ValidationError(f"{employee.employee_number} has no gross earnings in this payroll run.")
        PayrollSlip.objects.create(
            run=run, employee=employee,
            lines_snapshot=lines_snapshot,
            totals_snapshot={
                "employee_number": employee.employee_number,
                "employee_name": employee.display_name,
                "period": run.period.name,
                "period_start": run.period.start_date.isoformat(),
                "period_end": run.period.end_date.isoformat(),
                "payment_date": run.period.payment_date.isoformat(),
                "currencies": totals,
                "calculation_version": run.calculation_version,
            },
        )

    run.status = "approved"
    run.approved_by = actor
    run.approved_at = timezone.now()
    run.save(update_fields=["status", "approved_by", "approved_at"])
    _audit_hr(
        school=run.school, actor=actor, action="update",
        summary=f"Approved payroll run {run.run_number} and generated {run.payslips.count()} payslips",
        obj=run, changes={"status": "approved", "payslip_count": run.payslips.count()},
    )
    return run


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


def _settle_run_if_fully_paid(run):
    """Close a posted run once every currency with net pay has been paid."""
    if run.status != "posted":
        return
    for currency, totals in payroll_currency_summary(run).items():
        if totals["gross_earnings"] - totals["employee_deductions"] <= 0:
            continue
        if not run.payment_batches.filter(currency=currency, status="paid").exists():
            return
    run.status = "paid"
    run.save(update_fields=["status"])


@transaction.atomic
def void_payroll_run(*, run, actor, reason):
    """Cancel a wrong payroll run so that the period can be run again."""
    from finance.models import JournalEntry

    run = PayrollRun.objects.select_for_update().select_related("school").get(pk=run.pk)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Enter the reason for voiding this payroll run.")
    if run.status in ("paid", "void"):
        raise ValidationError(f"A {run.get_status_display().lower()} payroll run cannot be voided.")
    if PayrollPayment.objects.filter(batch__run=run, status="paid").exists():
        raise ValidationError("Employees have already been paid from this run, so it cannot be voided.")
    if run.status == "posted" and JournalEntry.objects.filter(
        school=run.school, source="hr_payroll",
        source_object_id__startswith=f"{run.pk}:", status="posted",
    ).exists():
        raise ValidationError("Reverse this run's accounting journals before voiding it.")
    settled = EmployeeLoan.objects.filter(repayments__payroll_run=run, status="settled").first()
    if settled:
        raise ValidationError(
            f"Loan {settled.reference} was settled by this run and cannot be reopened, so the run cannot be voided."
        )
    run.payment_batches.exclude(status="paid").update(status="cancelled")
    previous = run.status
    run.status = "void"
    run.notes = f"{run.notes}\nVoided: {reason}".strip()
    run.save(update_fields=["status", "notes"])
    _audit_hr(
        school=run.school, actor=actor, action="update",
        summary=f"Voided payroll run {run.run_number}",
        obj=run, changes={"from": previous, "status": "void", "reason": reason},
    )
    return run


@transaction.atomic
def prepare_payroll_payment_batch(*, run, currency, payment_method="bank", actor=None):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status not in ("approved", "posted", "paid"):
        raise ValidationError("Payments can only be prepared from a fully approved payroll run.")
    if run.journal_reversal_requests.filter(status__in=("pending", "approved")).exists():
        raise ValidationError("Payment preparation is blocked while a payroll journal reversal is pending or completed.")
    if currency not in ("USD", "ZWG"):
        raise ValidationError("Choose USD or ZiG for the payment batch.")
    if payment_method not in dict(PayrollPaymentBatch._meta.get_field("payment_method").choices):
        raise ValidationError("Choose a valid payment method.")
    other = run.payment_batches.filter(currency=currency).exclude(
        payment_method=payment_method,
    ).exclude(status="cancelled").first()
    if other:
        # A register covers every employee, so a second one for the same
        # currency would pay everybody twice. Switch the method instead.
        if other.payments.filter(status="paid").exists():
            raise ValidationError(
                f"{currency} salaries in this run are already being paid by {other.get_payment_method_display().lower()}."
            )
        previous_method = other.payment_method
        other.payment_method = payment_method
        other.status = "ready"
        other.save(update_fields=["payment_method", "status"])
        _audit_hr(
            school=run.school, actor=actor, action="update",
            summary=f"Changed the {currency} payment method for {run.run_number}",
            obj=other, changes={"from": previous_method, "to": payment_method},
        )
        return other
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
            net = ((row["gross"] or Decimal("0.00")) - deductions.get(row["employee_id"], Decimal("0.00"))).quantize(Decimal("0.01"))
            if net < 0:
                raise ValidationError("Employee deductions exceed earnings. Resolve the payroll lines before payment.")
            if net > 0:
                PayrollPayment.objects.create(
                    batch=batch, employee_id=row["employee_id"], amount=net,
                    currency=currency, status="pending",
                )
    if not batch.payments.exists():
        raise ValidationError(f"No positive net payments are due in {currency} for this payroll run.")
    if batch.status == "draft":
        batch.status = "ready"
        batch.save(update_fields=["status"])
    if created:
        _audit_hr(
            school=run.school, actor=actor, action="create",
            summary=f"Prepared {currency} payroll payment register for {run.run_number}",
            obj=batch, changes={"currency": currency, "payment_method": payment_method},
        )
    return batch


@transaction.atomic
def mark_payroll_payment_paid(*, payment, reference, paid_at=None, actor=None):
    payment = PayrollPayment.objects.select_for_update().select_related("batch", "employee").get(pk=payment.pk)
    if payment.status != "pending" or payment.batch.status == "cancelled":
        raise ValidationError("Only pending payroll payments can be marked paid.")
    if payment.batch.run.journal_reversal_requests.filter(status__in=("pending", "approved")).exists():
        raise ValidationError("Payment is blocked while a payroll journal reversal is pending or completed.")
    normalized_reference = (reference or "").strip()
    if not normalized_reference:
        raise ValidationError("A payment reference is required.")
    # Serialize payment-reference checks per school so two concurrent
    # payment confirmations cannot reuse the same bank/mobile-money reference.
    School.objects.select_for_update().get(pk=payment.batch.run.school_id)
    duplicate_reference = PayrollPayment.objects.filter(
        batch__run__school_id=payment.batch.run.school_id,
        status="paid",
        payment_reference__iexact=normalized_reference,
    ).exclude(pk=payment.pk).exists()
    if duplicate_reference:
        raise ValidationError(
            "This payment reference has already been used for another paid employee payment in this school."
        )
    payment.status = "paid"
    payment.payment_reference = normalized_reference[:100]
    payment.paid_at = paid_at or timezone.now()
    payment.save(update_fields=["status", "payment_reference", "paid_at"])
    _audit_hr(
        school=payment.batch.run.school, actor=actor, action="update",
        summary=f"Marked payroll payment {payment.pk} paid",
        obj=payment, changes={"status": "paid", "currency": payment.currency},
    )
    batch = payment.batch
    if not batch.payments.filter(status="pending").exists():
        batch.status = "paid"
        batch.completed_at = timezone.now()
        batch.save(update_fields=["status", "completed_at"])
        _settle_run_if_fully_paid(batch.run)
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
        conflicting_attendance = StaffAttendance.objects.filter(
            employee=leave.employee,
            attendance_date__range=(leave.start_date, leave.end_date),
            status__in=("present", "late", "remote"),
        ).exists()
        if conflicting_attendance:
            raise ValidationError("Approved paid leave cannot overlap attendance already marked as worked.")
        if leave.leave_type.paid:
            leave_calendar = list(PayrollWorkCalendarDay.objects.filter(
                school=leave.employee.school,
                calendar_date__range=(leave.start_date, leave.end_date),
            ).order_by("calendar_date"))
            expected_calendar_dates = (leave.end_date - leave.start_date).days + 1
            if len(leave_calendar) == expected_calendar_dates:
                remaining_days = Decimal(leave.requested_days)
                working_dates = [day.calendar_date for day in leave_calendar if day.day_type == "working"]
                for work_date in working_dates:
                    if remaining_days <= 0:
                        break
                    allocated_days = min(Decimal("1.00"), remaining_days)
                    WorkEntry.objects.create(
                        employee=leave.employee, work_date=work_date,
                        source="leave", paid_days=allocated_days,
                        approved=True, reference=f"LEAVE-{leave.pk}-{work_date.isoformat()}",
                        created_by=reviewer,
                    )
                    remaining_days -= allocated_days
                if remaining_days > 0:
                    raise ValidationError("The dated school calendar does not contain enough working days for this paid leave request.")
            else:
                WorkEntry.objects.create(
                    employee=leave.employee, work_date=leave.start_date,
                    source="leave", paid_days=leave.requested_days,
                    approved=True, reference=f"LEAVE-{leave.pk}", created_by=reviewer,
                )
    leave.status = "approved"
    leave.reviewed_by = reviewer
    leave.reviewed_at = timezone.now()
    leave.review_note = review_note
    leave.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    _audit_hr(
        school=leave.employee.school, actor=reviewer, action="update",
        summary=f"Approved leave request for {leave.employee.employee_number}",
        obj=leave, changes={"status": "approved", "leave_type": leave.leave_type.code},
    )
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
    _audit_hr(
        school=leave.employee.school, actor=reviewer, action="update",
        summary=f"Rejected leave request for {leave.employee.employee_number}",
        obj=leave, changes={"status": "rejected"},
    )
    return leave


def _ensure_dates_not_in_final_payroll(*, school_id, start_date, end_date):
    run = PayrollRun.objects.filter(
        school_id=school_id, status__in=FINAL_RUN_STATUSES,
        period__start_date__lte=end_date, period__end_date__gte=start_date,
    ).first()
    if run:
        raise ValidationError(f"Payroll run {run.run_number} already used these dates and is approved.")


@transaction.atomic
def cancel_leave_request(*, request, actor, note=""):
    """Cancel pending leave, or approved leave that no approved payroll has used."""
    leave = LeaveRequest.objects.select_for_update().select_related("employee", "leave_type").get(pk=request.pk)
    if leave.status not in ("pending", "approved"):
        raise ValidationError("Only pending or approved leave can be cancelled.")
    previous = leave.status
    if previous == "approved":
        _ensure_dates_not_in_final_payroll(
            school_id=leave.employee.school_id, start_date=leave.start_date, end_date=leave.end_date,
        )
        taken = LeaveBalanceEntry.objects.filter(
            employee=leave.employee, leave_type=leave.leave_type,
            entry_type="taken", reference=f"LEAVE-{leave.pk}",
        ).aggregate(total=Sum("days"))["total"]
        if taken:
            LeaveBalanceEntry.objects.create(
                employee=leave.employee, leave_type=leave.leave_type,
                entry_date=timezone.localdate(), days=-taken, entry_type="reversal",
                reference=f"LEAVE-{leave.pk}", note="Approved leave cancelled", created_by=actor,
            )
        WorkEntry.objects.filter(employee=leave.employee, source="leave").filter(
            Q(reference=f"LEAVE-{leave.pk}") | Q(reference__startswith=f"LEAVE-{leave.pk}-")
        ).delete()
    leave.status = "cancelled"
    if note:
        leave.review_note = note
    leave.save(update_fields=["status", "review_note"])
    _audit_hr(
        school=leave.employee.school, actor=actor, action="update",
        summary=f"Cancelled leave request for {leave.employee.employee_number}",
        obj=leave, changes={"from": previous, "status": "cancelled"},
    )
    return leave


@transaction.atomic
def update_staff_attendance(*, entry, actor):
    """Save a corrected attendance record and the paid day that payroll reads from it."""
    stored = StaffAttendance.objects.select_for_update().get(pk=entry.pk)
    _ensure_dates_not_in_final_payroll(
        school_id=entry.employee.school_id,
        start_date=min(stored.attendance_date, entry.attendance_date),
        end_date=max(stored.attendance_date, entry.attendance_date),
    )
    before = {"attendance_date": stored.attendance_date.isoformat(), "status": stored.status, "hours_worked": str(stored.hours_worked)}
    entry.full_clean()
    entry.save()
    WorkEntry.objects.filter(source="attendance", reference=f"ATT-{entry.pk}").delete()
    _create_attendance_work_entry(entry, actor)
    _audit_hr(
        school=entry.employee.school, actor=actor, action="update",
        summary=f"Corrected staff attendance for {entry.employee.employee_number}",
        obj=entry, campus=entry.campus, changes={
            "before": before,
            "after": {"attendance_date": entry.attendance_date.isoformat(), "status": entry.status, "hours_worked": str(entry.hours_worked)},
        },
    )
    return entry


def _create_attendance_work_entry(entry, actor):
    if entry.status in ("present", "late", "remote") and entry.hours_worked > 0:
        WorkEntry.objects.create(
            employee=entry.employee, work_date=entry.attendance_date, source="attendance",
            regular_hours=entry.hours_worked, paid_days=Decimal("1.00"),
            approved=True, reference=f"ATT-{entry.pk}", created_by=actor,
        )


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
    _audit_hr(
        school=employee.school, actor=recorded_by, action="create",
        summary=f"Recorded staff attendance for {employee.employee_number}",
        obj=entry, campus=campus, changes={"attendance_date": attendance_date.isoformat(), "status": status},
    )
    _create_attendance_work_entry(entry, recorded_by)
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
    _audit_hr(
        school=overtime.employee.school, actor=reviewer, action="update",
        summary=f"{'Approved' if approve else 'Rejected'} overtime request for {overtime.employee.employee_number}",
        obj=overtime, changes={"status": overtime.status, "overtime_type": overtime.overtime_type},
    )
    if approve:
        WorkEntry.objects.create(
            employee=overtime.employee, work_date=overtime.work_date,
            source="overtime", overtime_hours=overtime.hours,
            approved=True, reference=f"OT-{overtime.pk}", created_by=reviewer,
        )
    return overtime


def _progressive_tax_amount(taxable_income, bands):
    """Calculate progressive PAYE from approved marginal bands.

    Each band's threshold_from is inclusive and threshold_to is exclusive;
    a null threshold_to represents the final open-ended band. No statutory
    values are embedded in this function.
    """
    taxable_income = Decimal(taxable_income).quantize(Decimal("0.01"))
    if taxable_income < 0:
        raise ValidationError("Taxable income cannot be negative.")
    ordered = sorted(bands, key=lambda item: (
        Decimal(item.threshold_from or 0), item.sequence, item.pk or 0
    ))
    if not ordered:
        raise ValidationError("The approved PAYE rule set has no tax bands.")
    cursor = Decimal("0")
    tax = Decimal("0")
    for index, band in enumerate(ordered):
        lower = Decimal(band.threshold_from or 0)
        upper = Decimal(band.threshold_to) if band.threshold_to is not None else None
        if lower != cursor:
            raise ValidationError("PAYE tax bands must be contiguous and start at zero.")
        if upper is not None and upper <= lower:
            raise ValidationError("PAYE tax band upper thresholds must exceed lower thresholds.")
        if upper is None and index != len(ordered) - 1:
            raise ValidationError("Only the final PAYE tax band may be open-ended.")
        slice_end = taxable_income if upper is None else min(taxable_income, upper)
        taxable_slice = max(Decimal("0"), slice_end - lower)
        rate = Decimal(band.rate_percent or 0) / Decimal("100")
        tax += taxable_slice * rate
        if upper is None:
            cursor = slice_end
        else:
            cursor = upper
        if upper is None or taxable_income <= upper:
            break
    if taxable_income > cursor:
        raise ValidationError("PAYE tax bands do not cover the employee's taxable income.")
    return tax.quantize(Decimal("0.01"))


def calculate_paye_from_approved_rules(*, school, taxable_by_currency, on_date, eligible_credit_codes=None):
    """Calculate PAYE/Aids Levy from approved, effective-dated ZIMRA rules.

    For mixed USD/ZiG remuneration, ZiG taxable income is converted to USD
    using the approved USD-to-ZWG rate effective on the payroll date; the
    USD table is used and the resulting liability is apportioned back to the
    original remuneration currencies. This follows the ZIMRA mixed-currency
    treatment. The caller must pass taxable amounts after approved exemptions
    and allowable deductions.
    """
    if set(taxable_by_currency) - {"USD", "ZWG"}:
        raise ValidationError("PAYE supports only USD and ZiG remuneration.")
    raw_amounts = {
        currency: Decimal(value).quantize(Decimal("0.01"))
        for currency, value in taxable_by_currency.items()
    }
    if any(value < 0 for value in raw_amounts.values()):
        raise ValidationError("Taxable remuneration cannot be negative.")
    amounts = {currency: value for currency, value in raw_amounts.items() if value > 0}
    if not amounts:
        raise ValidationError("PAYE requires positive taxable remuneration in USD and/or ZiG.")
    mixed = len(amounts) == 2
    table_currency = "USD" if mixed or "USD" in amounts else "ZWG"
    table = effective_rule_set(
        school=school, authority="zimra", code="PAYE",
        currency_scope=table_currency, on_date=on_date,
    )
    levy_rules = effective_rule_set(
        school=school, authority="zimra", code="AIDS_LEVY",
        currency_scope=table_currency, on_date=on_date,
    )
    if table is None or levy_rules is None:
        raise ValidationError(
            f"Approved, effective-dated ZIMRA PAYE and AIDS Levy rules are required for {table_currency}."
        )

    bands = list(table.items.filter(rule_type="tax_band", currency__in=(table_currency, "BOTH")))
    eligible_credit_codes = set(eligible_credit_codes or [])
    credits = list(table.items.filter(
        rule_type="credit", currency__in=(table_currency, "BOTH"),
        code__in=eligible_credit_codes,
    ))
    levy_item = levy_rules.items.filter(
        rule_type="levy", currency__in=(table_currency, "BOTH"), rate_percent__isnull=False,
    ).first()
    if levy_item is None:
        raise ValidationError("The approved AIDS Levy rule set must contain a levy rate.")

    exchange_rate = None
    if mixed:
        exchange_rate = PayrollExchangeRate.objects.filter(
            school=school, base_currency="USD", quote_currency="ZWG",
            status="approved", effective_date__lte=on_date,
        ).order_by("-effective_date", "-id").first()
        if exchange_rate is None:
            raise ValidationError("An approved USD-to-ZiG exchange rate is required for mixed-currency PAYE.")
        rate = Decimal(exchange_rate.rate)
        taxable_usd = amounts["USD"] + (amounts["ZWG"] / rate)
    else:
        rate = None
        taxable_usd = amounts[table_currency]

    tax_before_credits = _progressive_tax_amount(taxable_usd, bands)
    credit_total = sum(
        (Decimal(item.fixed_amount or 0) for item in credits),
        Decimal("0.00"),
    )
    credits_applied = min(tax_before_credits, credit_total).quantize(Decimal("0.01"))
    tax_after_credits = max(Decimal("0.00"), tax_before_credits - credits_applied).quantize(Decimal("0.01"))
    levy_rate = Decimal(levy_item.rate_percent) / Decimal("100")
    aids_levy = (tax_after_credits * levy_rate).quantize(Decimal("0.01"))
    total_tax = tax_after_credits + aids_levy

    if mixed:
        total_taxable_usd = taxable_usd
        usd_share = amounts["USD"] / total_taxable_usd

        def apportion_component(component_amount):
            usd_amount = (component_amount * usd_share).quantize(Decimal("0.01"))
            zig_usd_amount = component_amount - usd_amount
            return {
                "USD": usd_amount,
                "ZWG": (zig_usd_amount * rate).quantize(Decimal("0.01")),
            }

        currency_paye_liabilities = apportion_component(tax_after_credits)
        currency_aids_levy_liabilities = apportion_component(aids_levy)
        currency_liabilities = {
            currency: currency_paye_liabilities[currency] + currency_aids_levy_liabilities[currency]
            for currency in ("USD", "ZWG")
        }
    else:
        currency_paye_liabilities = {table_currency: tax_after_credits}
        currency_aids_levy_liabilities = {table_currency: aids_levy}
        currency_liabilities = {table_currency: total_tax}

    return {
        "table_currency": table_currency,
        "mixed_currency": mixed,
        "taxable_income_table_currency": taxable_usd.quantize(Decimal("0.01")),
        "paye_before_credits": tax_before_credits,
        "credits_available": credit_total.quantize(Decimal("0.01")),
        "credits_applied": credits_applied,
        "paye_after_credits": tax_after_credits,
        "aids_levy_rate_percent": Decimal(levy_item.rate_percent),
        "aids_levy": aids_levy,
        "total_tax_table_currency": total_tax,
        "currency_liabilities": currency_liabilities,
        "currency_paye_liabilities": currency_paye_liabilities,
        "currency_aids_levy_liabilities": currency_aids_levy_liabilities,
        "rule_versions": {
            "paye": table.version,
            "aids_levy": levy_rules.version,
            "exchange_rate": exchange_rate.effective_date.isoformat() if exchange_rate else None,
        },
    }



def calculate_contributions_from_approved_rules(
    *, school, authority, code, currency_scope, bases_by_currency, on_date,
    institution_classification="", grade="", rule_type="contribution",
):
    """Calculate employee/employer contributions from an approved rule schedule.

    The rule item carries the effective rates and optional earnings ceiling.
    Education NEC schedules must be selected by both employer classification
    and employee grade so that a generic or neighbouring school category is
    never applied by accident.
    """
    if authority == "nec" and (not institution_classification or not grade):
        raise ValidationError("Education NEC contributions require the employer classification and employee grade.")
    if rule_type not in {"contribution", "levy"}:
        raise ValidationError("Contribution rules must be configured as contribution or levy items.")
    if set(bases_by_currency) - {"USD", "ZWG"}:
        raise ValidationError("Contributions support only USD and ZiG remuneration.")

    rule_set = effective_rule_set(
        school=school, authority=authority, code=code,
        currency_scope=currency_scope, on_date=on_date,
    )
    if rule_set is None:
        raise ValidationError(
            f"An approved, effective-dated {authority.upper()} rule set ({code}) is required."
        )

    results = {}
    for currency, raw_base in bases_by_currency.items():
        base = Decimal(raw_base).quantize(Decimal("0.01"))
        if base < 0:
            raise ValidationError("Contribution assessment bases cannot be negative.")
        if base == 0:
            continue
        candidates = rule_set.items.filter(
            rule_type=rule_type, currency__in=(currency, "BOTH"),
        )
        if authority == "nec":
            candidates = candidates.filter(
                institution_classification=institution_classification,
                grade=grade,
            )
        else:
            candidates = candidates.filter(
                institution_classification__in=("", institution_classification),
                grade__in=("", grade),
            )
        item = next(iter(candidates.filter(currency=currency)), None) or candidates.order_by("sequence", "id").first()
        if item is None:
            raise ValidationError(
                f"No {authority.upper()} {code} rule applies to {currency} remuneration"
                + (f" for {institution_classification}, grade {grade}." if authority == "nec" else ".")
            )
        ceiling = Decimal(item.ceiling_amount) if item.ceiling_amount is not None else None
        assessable = min(base, ceiling) if ceiling is not None else base
        employee_rate = Decimal(item.employee_rate_percent or 0)
        employer_rate = Decimal(item.employer_rate_percent or 0)
        if employee_rate > 100 or employer_rate > 100:
            raise ValidationError("Contribution rates cannot exceed 100 percent.")
        results[currency] = {
            "base": base,
            "assessable_base": assessable,
            "ceiling": ceiling,
            "employee_rate_percent": employee_rate,
            "employer_rate_percent": employer_rate,
            "employee_amount": (assessable * employee_rate / Decimal("100")).quantize(Decimal("0.01")),
            "employer_amount": (assessable * employer_rate / Decimal("100")).quantize(Decimal("0.01")),
            "rule_version": rule_set.version,
            "rule_item": item.code,
        }
    return {"authority": authority, "code": code, "results": results}



def statutory_remittance_due_date(*, rule_set, period_end):
    """Return the configured remittance due date; never invent a statutory deadline."""
    if rule_set.remittance_frequency == "manual" or not rule_set.remittance_due_day:
        return None
    month_index = period_end.year * 12 + (period_end.month - 1) + int(rule_set.remittance_month_offset or 0)
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(int(rule_set.remittance_due_day), calendar.monthrange(year, month)[1])
    return date(year, month, day)


def calculate_employee_statutory_components(*, contract, earning_lines, on_date):
    """Compose an employee's Zimbabwe statutory payroll components from approved rules.

    This calculates PAYE/Aids Levy, NSSA, education NEC, APWCS and authorised
    union dues. It deliberately accepts already-prorated earning lines; the
    payroll run must not call it until its school calendar and work-entry
    proration stage has produced those lines.
    """
    school = contract.employee.school
    employee = contract.employee
    profile = EmployeePayrollProfile.objects.filter(employee=employee).first()

    taxable_by_currency = {}
    pensionable_by_currency = {}
    gross_by_currency = {}
    for line in earning_lines:
        if line.get("category") != "earning":
            continue
        currency = line["currency"]
        amount = Decimal(line["amount"]).quantize(Decimal("0.01"))
        if amount < 0:
            raise ValidationError("Payroll earning components cannot be negative.")
        gross_by_currency[currency] = gross_by_currency.get(currency, Decimal("0.00")) + amount
        if line.get("taxable"):
            taxable_by_currency[currency] = taxable_by_currency.get(currency, Decimal("0.00")) + amount
        if line.get("pensionable"):
            pensionable_by_currency[currency] = pensionable_by_currency.get(currency, Decimal("0.00")) + amount

    statutory_lines = []
    summaries = {}

    if any(amount > 0 for amount in taxable_by_currency.values()):
        paye = calculate_paye_from_approved_rules(
            school=school, taxable_by_currency=taxable_by_currency, on_date=on_date,
            eligible_credit_codes=profile.tax_credit_codes if profile else [],
        )
        summaries["paye"] = paye
        for currency, amount in paye["currency_paye_liabilities"].items():
            if amount:
                statutory_lines.append({
                    "code": "PAYE", "label": "PAYE", "category": "deduction",
                    "amount": amount, "currency": currency, "taxable": False,
                    "pensionable": False, "source": "statutory",
                    "reference": f"ZIMRA PAYE {paye['rule_versions']['paye']}",
                })
        for currency, amount in paye["currency_aids_levy_liabilities"].items():
            if amount:
                statutory_lines.append({
                    "code": "AIDS_LEVY", "label": "AIDS Levy", "category": "deduction",
                    "amount": amount, "currency": currency, "taxable": False,
                    "pensionable": False, "source": "statutory",
                    "reference": f"ZIMRA AIDS Levy {paye['rule_versions']['aids_levy']}",
                })

    def append_contribution_lines(*, code, label, result, employee_code=None, employer_code=None):
        for currency, amounts in result["results"].items():
            if amounts["employee_amount"]:
                statutory_lines.append({
                    "code": employee_code or f"{code}_EE",
                    "label": f"{label} (employee)", "category": "deduction",
                    "amount": amounts["employee_amount"], "currency": currency,
                    "taxable": False, "pensionable": False, "source": "statutory",
                    "reference": f"{result['authority']} {code} {amounts['rule_version']}:{amounts['rule_item']}",
                })
            if amounts["employer_amount"]:
                statutory_lines.append({
                    "code": employer_code or f"{code}_ER",
                    "label": f"{label} (employer)", "category": "employer",
                    "amount": amounts["employer_amount"], "currency": currency,
                    "taxable": False, "pensionable": False, "source": "statutory",
                    "reference": f"{result['authority']} {code} {amounts['rule_version']}:{amounts['rule_item']}",
                })

    if pensionable_by_currency:
        dob = employee.date_of_birth
        if dob is None:
            raise ValidationError(
                f"{employee.employee_number} needs a date of birth before NSSA eligibility can be assessed."
            )
        age = on_date.year - dob.year - ((on_date.month, on_date.day) < (dob.month, dob.day))
        if age < 65:
            nssa = calculate_contributions_from_approved_rules(
                school=school, authority="nssa", code="PENSION",
                currency_scope="BOTH", bases_by_currency=pensionable_by_currency,
                on_date=on_date,
            )
            summaries["nssa"] = nssa
            append_contribution_lines(code="NSSA", label="NSSA pension", result=nssa)

    if gross_by_currency:
        if not contract.nec_classification or not contract.nec_grade:
            raise ValidationError(
                f"{employee.employee_number} needs an education NEC classification and grade before payroll can be finalised."
            )
        nec = calculate_contributions_from_approved_rules(
            school=school, authority="nec", code="LEVY", currency_scope="BOTH",
            bases_by_currency=gross_by_currency, on_date=on_date,
            institution_classification=contract.nec_classification,
            grade=contract.nec_grade, rule_type="levy",
        )
        summaries["nec"] = nec
        append_contribution_lines(code="NEC", label="Education NEC levy", result=nec)

        apwcs_category = profile.apwcs_category if profile else ""
        apwcs = calculate_contributions_from_approved_rules(
            school=school, authority="apwcs", code="APWCS", currency_scope="BOTH",
            bases_by_currency=gross_by_currency, on_date=on_date,
            institution_classification=apwcs_category, rule_type="contribution",
        )
        if any(item["employee_amount"] for item in apwcs["results"].values()):
            raise ValidationError("APWCS rules must be employer-funded; employee rates must be zero.")
        summaries["apwcs"] = apwcs
        append_contribution_lines(code="APWCS", label="APWCS", result=apwcs)

    if profile and profile.union_member and profile.union_stop_order_authorised and gross_by_currency:
        union = calculate_contributions_from_approved_rules(
            school=school, authority="other", code="UNION_DUES", currency_scope="BOTH",
            bases_by_currency=gross_by_currency, on_date=on_date,
            rule_type="contribution",
        )
        if any(item["employer_amount"] for item in union["results"].values()):
            raise ValidationError("Union dues rules must not create employer contributions.")
        summaries["union_dues"] = union
        append_contribution_lines(
            code="UNION_DUES", label="Authorised union dues", result=union,
            employee_code="UNION_DUES",
        )

    return {"lines": statutory_lines, "summaries": summaries}



@transaction.atomic
def approve_employee_loan(*, loan, approver):
    loan = EmployeeLoan.objects.select_for_update().get(pk=loan.pk)
    if loan.status != "draft":
        raise ValidationError("Only draft employee loans can be approved.")
    if loan.created_by_id == approver.pk:
        raise ValidationError("The loan creator and approver must be different people.")
    loan.status = "approved"
    loan.approved_by = approver
    loan.approved_at = timezone.now()
    loan.save(update_fields=["status", "approved_by", "approved_at"])
    _audit_hr(
        school=loan.employee.school, actor=approver, action="update",
        summary=f"Approved employee loan {loan.reference}",
        obj=loan, changes={"status": "approved", "currency": loan.currency},
    )
    return loan


@transaction.atomic
def post_payroll_run_to_accounting(*, run, actor=None):
    """Post balanced, currency- and campus-specific payroll journals once."""
    run = PayrollRun.objects.select_for_update().select_related("school", "period").get(pk=run.pk)
    from finance.models import JournalEntry
    if run.status == "posted":
        return list(JournalEntry.objects.filter(
            school=run.school, source="hr_payroll",
            source_object_id__startswith=f"{run.pk}:",
        ).order_by("entry_date", "id"))
    if run.status != "approved":
        raise ValidationError("Only an approved payroll run can be posted to Accounting.")
    mapping = PayrollAccountingMapping.objects.filter(school=run.school).select_related(
        "journal", "salary_expense_account", "employer_contribution_expense_account",
        "payroll_payable_account", "statutory_payable_account", "other_deduction_payable_account",
    ).first()
    if mapping is None:
        raise ValidationError("Configure the school's Payroll-to-Accounting account mapping before posting.")
    member = SchoolUser.objects.filter(user=actor, school=run.school, is_active=True).first() if actor else None

    grouped = {}
    for line in run.lines.select_related("employee", "employee__primary_campus").order_by(
        "currency", "employee__primary_campus_id", "employee__employee_number",
    ):
        campus = line.employee.primary_campus
        key = (line.currency, campus.pk if campus else None)
        bucket = grouped.setdefault(key, {
            "currency": line.currency, "campus": campus,
            "gross": Decimal("0.00"), "statutory_deductions": Decimal("0.00"),
            "other_deductions": Decimal("0.00"), "employer": Decimal("0.00"),
        })
        amount = Decimal(line.amount).quantize(Decimal("0.01"))
        if line.category == "earning":
            bucket["gross"] += amount
        elif line.category == "deduction":
            if line.source == "statutory":
                bucket["statutory_deductions"] += amount
            else:
                bucket["other_deductions"] += amount
        elif line.category == "employer":
            bucket["employer"] += amount

    from finance.services import post_entry
    entries = []
    for (currency, campus_id), bucket in grouped.items():
        gross = bucket["gross"].quantize(Decimal("0.01"))
        statutory_deductions = bucket["statutory_deductions"].quantize(Decimal("0.01"))
        other_deductions = bucket["other_deductions"].quantize(Decimal("0.01"))
        employer = bucket["employer"].quantize(Decimal("0.01"))
        deductions = statutory_deductions + other_deductions
        net = (gross - deductions).quantize(Decimal("0.01"))
        if net < 0:
            raise ValidationError(f"Payroll deductions exceed gross earnings for {currency} campus allocation.")
        journal_lines = []
        if gross:
            journal_lines.append({
                "account": mapping.salary_expense_account, "debit": gross,
                "credit": Decimal("0.00"), "description": "Gross payroll earnings",
            })
        if employer:
            journal_lines.append({
                "account": mapping.employer_contribution_expense_account, "debit": employer,
                "credit": Decimal("0.00"), "description": "Employer payroll contributions",
            })
        if net:
            journal_lines.append({
                "account": mapping.payroll_payable_account, "debit": Decimal("0.00"),
                "credit": net, "description": "Net employee pay payable",
            })
        statutory_liability = statutory_deductions + employer
        if statutory_liability:
            journal_lines.append({
                "account": mapping.statutory_payable_account, "debit": Decimal("0.00"),
                "credit": statutory_liability, "description": "Statutory employee and employer liabilities",
            })
        if other_deductions:
            if mapping.other_deduction_payable_account_id is None:
                raise ValidationError("Configure an other-deduction payable account before posting loans or non-statutory deductions.")
            journal_lines.append({
                "account": mapping.other_deduction_payable_account, "debit": Decimal("0.00"),
                "credit": other_deductions, "description": "Employee loan and other deductions payable",
            })
        if len(journal_lines) < 2:
            continue
        source_id = f"{run.pk}:{currency}:{campus_id or 'central'}"
        entry = post_entry(
            school=run.school, journal=mapping.journal,
            description=f"Payroll {run.run_number} · {currency}" + (f" · Campus {campus_id}" if campus_id else ""),
            currency=currency, lines=journal_lines, actor=member,
            campus=bucket["campus"],
            reference=f"PAY-{run.pk}-{currency}-{campus_id or 'CENTRAL'}",
            source="hr_payroll", source_object_id=source_id,
            entry_date=run.period.payment_date,
        )
        entries.append(entry)

    if not entries:
        raise ValidationError("No non-zero payroll journal lines were available to post.")
    run.status = "posted"
    run.posted_at = timezone.now()
    run.journal_reference = f"PAYROLL-{run.pk}"
    run.save(update_fields=["status", "posted_at", "journal_reference"])
    _audit_hr(
        school=run.school, actor=actor, action="update",
        summary=f"Posted payroll run {run.run_number} to Accounting",
        obj=run, changes={"status": "posted", "journal_entries": len(entries)},
    )
    _settle_run_if_fully_paid(run)
    return entries


@transaction.atomic
def request_payroll_journal_reversal(*, run, journal_entry, actor, reason):
    """Create a maker-checker request; never mutate the original journal."""
    from finance.models import JournalEntry
    from .models import PayrollJournalReversalRequest

    locked_run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    entry = JournalEntry.objects.select_for_update().get(pk=journal_entry.pk, school=locked_run.school)
    if locked_run.status != "posted":
        raise ValidationError("Only posted payroll runs with no completed employee payments can request an accrual reversal.")
    if entry.source != "hr_payroll" or not entry.source_object_id.startswith(f"{locked_run.pk}:"):
        raise ValidationError("Select a payroll journal belonging to this run.")
    if entry.status != "posted" or entry.reversal_entries.exists():
        raise ValidationError("This journal has already been reversed or is not posted.")
    if PayrollJournalReversalRequest.objects.filter(journal_entry=entry).exists():
        raise ValidationError("A reversal request already exists for this payroll journal.")
    request = PayrollJournalReversalRequest(
        payroll_run=locked_run, journal_entry=entry,
        reason=(reason or "").strip(), requested_by=actor,
    )
    request.full_clean()
    request.save()
    _audit_hr(
        school=locked_run.school, actor=actor, action="create",
        summary=f"Requested reversal of payroll journal {entry.reference or entry.pk}",
        obj=request, changes={"journal_entry_id": entry.pk, "reason": request.reason},
    )
    return request


@transaction.atomic
def decide_payroll_journal_reversal(*, request_id, actor, decision, note=""):
    """Approve/reject a payroll accrual reversal using an independent approver."""
    from finance.models import JournalEntry
    from finance.services import reverse_entry
    from .models import PayrollJournalReversalRequest

    reversal_request = PayrollJournalReversalRequest.objects.select_for_update().select_related(
        "payroll_run", "journal_entry",
    ).get(pk=request_id)
    if reversal_request.status != "pending":
        raise ValidationError("This payroll journal reversal request has already been decided.")
    if reversal_request.requested_by_id == actor.pk:
        raise ValidationError("The requester cannot approve or reject their own reversal request.")
    if decision not in ("approve", "reject"):
        raise ValidationError("Choose approve or reject.")
    reversal_request.decided_by = actor
    reversal_request.decided_at = timezone.now()
    reversal_request.decision_note = (note or "").strip()
    if decision == "approve":
        member = SchoolUser.objects.filter(
            user=actor, school=reversal_request.payroll_run.school, is_active=True,
        ).first()
        if member is None and not actor.is_superuser:
            raise ValidationError("The approver must be an active member of this school.")
        if reversal_request.payroll_run.status != "posted":
            raise ValidationError("Only posted, unpaid payroll accruals can be reversed.")
        locked_entry = JournalEntry.objects.select_for_update().get(
            pk=reversal_request.journal_entry_id,
        )
        reversal = reverse_entry(
            entry=locked_entry, actor=member,
            reason=reversal_request.reason,
            entry_date=timezone.localdate(),
        )
        locked_entry.refresh_from_db()
        reversal_request.journal_entry = locked_entry
        reversal_request.status = "approved"
        reversal_request.reversal_entry = reversal
    else:
        reversal_request.status = "rejected"
    reversal_request.save()
    _audit_hr(
        school=reversal_request.payroll_run.school, actor=actor, action="update",
        summary=f"{'Approved' if decision == 'approve' else 'Rejected'} payroll journal reversal request",
        obj=reversal_request,
        changes={
            "status": reversal_request.status,
            "journal_entry_id": reversal_request.journal_entry_id,
            "reversal_entry_id": reversal_request.reversal_entry_id,
            "decision_note": reversal_request.decision_note,
        },
    )
    return reversal_request

@transaction.atomic
def decide_salary_adjustment(*, request_id, actor, decision, note=""):
    """Approve or reject a pending salary adjustment with a distinct approver."""
    from .models import SalaryAdjustmentRequest

    adjustment = SalaryAdjustmentRequest.objects.select_for_update().select_related(
        "employee", "component"
    ).get(pk=request_id)
    if adjustment.status != "pending":
        raise ValidationError("Only pending salary adjustments can be decided.")
    if adjustment.requested_by_id == actor.pk:
        raise ValidationError("The requester cannot approve or reject their own salary adjustment.")
    if decision not in {"approve", "reject"}:
        raise ValidationError("Decision must be approve or reject.")

    now = timezone.now()
    if decision == "approve":
        pay_item = EmployeePayItem.objects.create(
            employee=adjustment.employee,
            component=adjustment.component,
            amount=adjustment.amount,
            currency=adjustment.currency,
            start_date=adjustment.effective_from,
            end_date=adjustment.effective_to,
            is_recurring=adjustment.is_recurring,
            active=True,
            reference=f"ADJ-{adjustment.pk}",
            notes=f"Approved adjustment request #{adjustment.pk}. {adjustment.reason}",
            created_by=actor,
        )
        adjustment.status = "approved"
        adjustment.pay_item = pay_item
    else:
        adjustment.status = "rejected"
    adjustment.decided_by = actor
    adjustment.decided_at = now
    adjustment.decision_note = note.strip()
    adjustment.save()
    _audit_hr(
        school=adjustment.employee.school, actor=actor,
        action=f"salary_adjustment_{decision}",
        summary=f"Salary adjustment request #{adjustment.pk} {decision}d.",
        obj=adjustment,
        changes={"status": adjustment.status, "amount": str(adjustment.amount),
                 "currency": adjustment.currency, "effective_from": adjustment.effective_from.isoformat()},
        campus=adjustment.employee.primary_campus,
    )
    return adjustment


@transaction.atomic
def cancel_salary_adjustment(*, request_id, actor):
    """Allow only the original requester to cancel their still-pending request."""
    from .models import SalaryAdjustmentRequest

    adjustment = SalaryAdjustmentRequest.objects.select_for_update().select_related(
        "employee"
    ).get(pk=request_id)
    if adjustment.status != "pending":
        raise ValidationError("Only pending salary adjustment requests can be cancelled.")
    if adjustment.requested_by_id != actor.pk:
        raise ValidationError("Only the original requester can cancel this request.")
    adjustment.status = "cancelled"
    adjustment.decided_by = actor
    adjustment.decided_at = timezone.now()
    adjustment.decision_note = "Cancelled by requester."
    adjustment.save()
    _audit_hr(
        school=adjustment.employee.school, actor=actor,
        action="salary_adjustment_cancelled",
        summary=f"Salary adjustment request #{adjustment.pk} cancelled.",
        obj=adjustment,
        campus=adjustment.employee.primary_campus,
    )
    return adjustment

