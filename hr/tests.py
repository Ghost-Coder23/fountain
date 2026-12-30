from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from unittest.mock import patch

from schools.models import Campus, CampusUserAssignment, School, SchoolUser

from .models import Department, Employee, EmployeeCampusAssignment, EmploymentContract, JobPosition


class HRFoundationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="HR Test School", subdomain="hr-test-school", email="hr@example.test", status="active")
        self.campus = self.school.campuses.get(code="MAIN")
        self.user = get_user_model().objects.create_user(username="hr-teacher")
        self.membership = SchoolUser.objects.create(user=self.user, school=self.school, role="teacher")
        self.department = Department.objects.create(school=self.school, code="ACA", name="Academics", campus=self.campus)
        self.position = JobPosition.objects.create(school=self.school, department=self.department, code="TCH", title="Teacher", campus=self.campus, grade="B1")
        self.employee = Employee.objects.create(
            school=self.school, school_user=self.membership, employee_number="EMP-001",
            first_name="Tariro", last_name="Moyo", hire_date=date(2024, 1, 8),
            primary_campus=self.campus, department=self.department, position=self.position,
        )
        from core.models import ModuleDefinition, SchoolModule
        module, _ = ModuleDefinition.objects.get_or_create(key="hr-payroll", defaults={"name": "HR & Payroll"})
        SchoolModule.objects.update_or_create(
            school=self.school, module=module, defaults={"is_installed": True, "is_enabled": True},
        )

    def test_employee_links_existing_school_user(self):
        self.assertEqual(self.employee.user, self.user)
        self.assertEqual(self.employee.display_name, "Tariro Moyo")

    def test_employee_number_is_unique_per_school(self):
        with self.assertRaises(ValidationError):
            Employee.objects.create(
                school=self.school, employee_number="EMP-001", first_name="Other",
                last_name="Person", hire_date=date(2025, 1, 1),
            )

    def test_employee_rejects_cross_school_campus(self):
        other = School.objects.create(name="Other HR School", subdomain="other-hr-school", email="other@example.test", status="active")
        with self.assertRaises(ValidationError):
            Employee.objects.create(
                school=self.school, employee_number="EMP-002", first_name="Other",
                last_name="Person", hire_date=date(2025, 1, 1),
                primary_campus=other.campuses.get(code="MAIN"),
            )

    def test_employee_rejects_school_membership_from_another_school(self):
        other = School.objects.create(name="Other HR School 2", subdomain="other-hr-school-2", email="other2@example.test", status="active")
        other_user = get_user_model().objects.create_user(username="other-hr-user")
        other_membership = SchoolUser.objects.create(user=other_user, school=other, role="teacher")
        with self.assertRaises(ValidationError):
            Employee.objects.create(
                school=self.school, school_user=other_membership, employee_number="EMP-003",
                first_name="Wrong", last_name="School", hire_date=date(2025, 1, 1),
            )

    def test_contract_accepts_usd_and_zwg_and_validates_dates(self):
        usd = EmploymentContract.objects.create(
            employee=self.employee, contract_number="CON-001", contract_type="permanent",
            start_date=date(2024, 1, 8), base_salary=Decimal("650.00"), currency="USD",
            status="active", nec_classification="Independent B - Private Schools", nec_grade="B1",
        )
        zwg = EmploymentContract.objects.create(
            employee=self.employee, contract_number="CON-002", contract_type="fixed_term",
            start_date=date(2025, 1, 1), end_date=date(2025, 12, 31),
            base_salary=Decimal("18000.00"), currency="ZWG",
        )
        self.assertEqual(usd.currency, "USD")
        self.assertEqual(zwg.currency, "ZWG")
        with self.assertRaises(ValidationError):
            EmploymentContract.objects.create(
                employee=self.employee, contract_number="CON-003", start_date=date(2025, 2, 1),
                end_date=date(2025, 1, 1), base_salary=Decimal("100.00"),
            )

    def test_contract_salary_cannot_be_negative(self):
        with self.assertRaises(ValidationError):
            EmploymentContract.objects.create(
                employee=self.employee, contract_number="CON-004", start_date=date(2025, 1, 1),
                base_salary=Decimal("-1.00"),
            )

    def test_campus_assignment_is_school_scoped_and_date_validated(self):
        assignment = EmployeeCampusAssignment.objects.create(
            employee=self.employee, campus=self.campus, assignment_type="primary",
            start_date=date(2024, 1, 9),
        )
        self.assertTrue(assignment.is_active)
        other = School.objects.create(name="Third HR School", subdomain="third-hr-school", email="third@example.test", status="active")
        with self.assertRaises(ValidationError):
            EmployeeCampusAssignment.objects.create(
                employee=self.employee, campus=other.campuses.get(code="MAIN"),
                start_date=date(2024, 1, 8),
            )

from django.utils import timezone

from .models import (
    EmployeePayItem, PayrollExchangeRate, SalaryComponent, SalaryStructure,
    SalaryStructureLine, StatutoryRuleItem, StatutoryRuleSet,
    EmployeePayrollProfile, LeaveType, LeaveRequest, LeaveBalanceEntry,
    PayrollPeriod, PayrollRun, PayrollLine, PayrollSlip, PayrollAccountingMapping, EmployeeLoan, EmployeeLoanRepayment, PayrollWorkCalendarDay, PayrollPaymentBatch, PayrollPayment, PayrollJournalReversalRequest,
    StaffAttendance, OvertimeRequest, WorkEntry,
)
from .payroll_services import (build_employee_pay_lines, effective_rule_set, calculate_payroll_run, mark_payroll_run_reviewed, approve_payroll_run, payroll_currency_summary, review_leave_request, record_staff_attendance, review_overtime_request, calculate_paye_from_approved_rules, calculate_contributions_from_approved_rules, calculate_employee_statutory_components, prepare_payroll_payment_batch, mark_payroll_payment_paid, post_payroll_run_to_accounting, approve_employee_loan, request_payroll_journal_reversal, decide_payroll_journal_reversal)


class LegacyCurrencyCompatibilityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Legacy Currency School", subdomain="legacy-currency-school",
            email="legacy-currency@example.test", status="active",
        )
        self.campus = self.school.campuses.get(code="MAIN")
        self.employee = Employee.objects.create(
            school=self.school, employee_number="LEGACY-001",
            first_name="Legacy", last_name="Employee",
            hire_date=date(2020, 1, 1), primary_campus=self.campus,
        )

    def test_legacy_zwl_contract_remains_editable_but_new_contracts_use_iso_currency(self):
        # Simulate a historical database row. Model validation correctly rejects
        # ZWL for new records, while the edit form must preserve an existing code.
        EmploymentContract.objects.bulk_create([EmploymentContract(
            employee=self.employee, contract_number="CON-LEGACY-ZWL",
            start_date=date(2020, 1, 1), base_salary=Decimal("500.00"),
            currency="ZWL", status="active",
        )])
        legacy = EmploymentContract.objects.get(contract_number="CON-LEGACY-ZWL")
        from .forms import EmploymentContractForm
        employees = Employee.objects.filter(school=self.school)
        edit_form = EmploymentContractForm(
            instance=legacy, school=self.school, employees=employees,
        )
        new_form = EmploymentContractForm(
            school=self.school, employees=employees,
        )
        self.assertIn(("ZWL", "ZWL"), list(edit_form.fields["currency"].choices))
        self.assertNotIn("ZWL", dict(new_form.fields["currency"].choices))
        self.assertIn("ZWG", dict(new_form.fields["currency"].choices))


class PayrollConfigurationTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        self.component = SalaryComponent.objects.create(
            school=self.school, code="HOUSE", name="Housing allowance",
            category="earning", taxable=True, pensionable=False,
        )
        self.structure = SalaryStructure.objects.create(
            school=self.school, code="MONTHLY", name="Monthly school staff",
        )
        self.contract = EmploymentContract.objects.create(
            employee=self.employee, contract_number="PAY-001", contract_type="permanent",
            start_date=date(2024, 1, 8), base_salary=Decimal("1000.00"),
            currency="USD", status="active", salary_structure=self.structure,
        )

    def test_structure_line_and_employee_pay_item_are_school_scoped(self):
        line = SalaryStructureLine.objects.create(
            structure=self.structure, component=self.component, amount_type="percent_basic",
            amount=Decimal("10"), currency="USD", effective_from=date(2025, 1, 1),
        )
        self.assertEqual(line.amount_type, "percent_basic")
        other = School.objects.create(name="Pay Other School", subdomain="pay-other-school", email="payother@example.test", status="active")
        foreign_component = SalaryComponent.objects.create(
            school=other, code="TRAVEL", name="Travel", category="earning",
        )
        with self.assertRaises(ValidationError):
            SalaryStructureLine.objects.create(
                structure=self.structure, component=foreign_component, amount=Decimal("10"),
                effective_from=date(2025, 1, 1),
            )
        with self.assertRaises(ValidationError):
            EmployeePayItem.objects.create(
                employee=self.employee, component=foreign_component, amount=Decimal("10"),
                currency="USD", start_date=date(2025, 1, 1),
            )

    def test_salary_preview_keeps_currency_lines_separate(self):
        SalaryStructureLine.objects.create(
            structure=self.structure, component=self.component, amount_type="percent_basic",
            amount=Decimal("10"), currency="USD", effective_from=date(2025, 1, 1),
        )
        zwg_component = SalaryComponent.objects.create(
            school=self.school, code="TRANS-ZWG", name="ZWG transport", category="earning",
        )
        EmployeePayItem.objects.create(
            employee=self.employee, component=zwg_component, amount=Decimal("5000.00"),
            currency="ZWG", start_date=date(2025, 1, 1),
        )
        lines = build_employee_pay_lines(contract=self.contract, on_date=date(2025, 2, 1))
        self.assertEqual([(x["code"], x["amount"], x["currency"]) for x in lines], [
            ("BASIC", Decimal("1000.00"), "USD"),
            ("HOUSE", Decimal("100.00"), "USD"),
            ("TRANS-ZWG", Decimal("5000.00"), "ZWG"),
        ])

    def test_salary_preview_rejects_contract_without_structure(self):
        self.contract.salary_structure = None
        self.contract.save()
        with self.assertRaises(ValidationError):
            build_employee_pay_lines(contract=self.contract, on_date=date(2025, 2, 1))

    def test_statutory_rule_set_requires_source_and_approval_metadata(self):
        rule_set = StatutoryRuleSet(
            school=self.school, authority="nssa", code="NPS", name="NSSA pension",
            version="2026-01", currency_scope="USD", effective_from=date(2026, 1, 1),
            source_title="Official NSSA schedule", status="approved",
        )
        with self.assertRaises(ValidationError):
            rule_set.save()
        rule_set.status = "draft"
        rule_set.save()
        item = StatutoryRuleItem.objects.create(
            rule_set=rule_set, code="EMPLOYEE", label="Employee share",
            rule_type="contribution", currency="USD", employee_rate_percent=Decimal("4.5"),
        )
        self.assertEqual(item.employee_rate_percent, Decimal("4.50000"))

    def test_approved_statutory_rule_is_immutable_and_selected_by_date(self):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority="nssa", code="NPS", name="NSSA pension",
            version="2026-01", currency_scope="USD", effective_from=date(2026, 1, 1),
            source_title="Official NSSA schedule",
        )
        rule_set.status = "approved"
        rule_set.approved_by = self.user
        rule_set.approved_at = timezone.now()
        rule_set.save()
        self.assertEqual(effective_rule_set(
            school=self.school, authority="nssa", code="NPS",
            currency_scope="USD", on_date=date(2026, 3, 1),
        ), rule_set)
        rule_set.name = "Changed after approval"
        with self.assertRaises(ValidationError):
            rule_set.save()
        with self.assertRaises(ValidationError):
            StatutoryRuleItem.objects.create(
                rule_set=rule_set, code="NEW", label="New item", rule_type="levy",
            )

    def test_minimum_wage_rule_requires_nec_classification_and_grade(self):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority="nec", code="WAGES", name="Education minimum wages",
            version="draft-1", currency_scope="BOTH", effective_from=date(2026, 1, 1),
            source_title="Applicable NEC collective bargaining agreement",
        )
        with self.assertRaises(ValidationError):
            StatutoryRuleItem.objects.create(
                rule_set=rule_set, code="MIN", label="Minimum wage", rule_type="minimum_wage",
            )
        valid = StatutoryRuleItem.objects.create(
            rule_set=rule_set, code="MIN-B1", label="Grade B1 minimum",
            rule_type="minimum_wage", institution_classification="Independent day urban",
            grade="B1", currency="USD", fixed_amount=Decimal("500"),
        )
        self.assertEqual(valid.grade, "B1")

    def test_exchange_rate_requires_direction_and_approval(self):
        rate = PayrollExchangeRate.objects.create(
            school=self.school, base_currency="USD", quote_currency="ZWG",
            effective_date=date(2026, 1, 1), rate=Decimal("25.00000000"),
            source="Test source",
        )
        self.assertEqual(rate.base_currency, "USD")
        rate.status = "approved"
        rate.approved_by = self.user
        rate.approved_at = timezone.now()
        rate.save()
        rate.rate = Decimal("26.00000000")
        with self.assertRaises(ValidationError):
            rate.save()


class PayrollProfileAndLeaveLedgerTests(HRFoundationTests):
    def test_payroll_profile_requires_union_membership_for_stop_order(self):
        profile = EmployeePayrollProfile(
            employee=self.employee, union_stop_order_authorised=True, union_member=False,
        )
        with self.assertRaises(ValidationError):
            profile.save()
        profile.union_member = True
        profile.save()
        self.assertTrue(self.employee.payroll_profile.union_stop_order_authorised)

    def test_leave_request_rejects_cross_school_leave_type_and_invalid_dates(self):
        leave_type = LeaveType.objects.create(
            school=self.school, code="ANNUAL", name="Annual leave",
            annual_entitlement_days=Decimal("30"),
        )
        request = LeaveRequest(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 3, 10), end_date=date(2026, 3, 9),
            requested_days=Decimal("2"),
        )
        with self.assertRaises(ValidationError):
            request.full_clean()
        other = School.objects.create(name="Leave Other School", subdomain="leave-other-school", email="leaveother@example.test", status="active")
        foreign_type = LeaveType.objects.create(school=other, code="ANNUAL", name="Annual leave")
        request.end_date = date(2026, 3, 11)
        request.leave_type = foreign_type
        with self.assertRaises(ValidationError):
            request.full_clean()

    def test_leave_ledger_is_signed_and_append_only(self):
        leave_type = LeaveType.objects.create(
            school=self.school, code="ANNUAL", name="Annual leave",
        )
        opening = LeaveBalanceEntry.objects.create(
            employee=self.employee, leave_type=leave_type,
            entry_date=date(2026, 1, 1), days=Decimal("24.00"),
            entry_type="opening", created_by=self.user,
        )
        taken = LeaveBalanceEntry.objects.create(
            employee=self.employee, leave_type=leave_type,
            entry_date=date(2026, 2, 1), days=Decimal("-2.00"),
            entry_type="taken", reference="LEAVE-001",
        )
        self.assertEqual(opening.days + taken.days, Decimal("22.00"))
        with self.assertRaises(ValidationError):
            opening.save()
        with self.assertRaises(ValidationError):
            opening.delete()
        with self.assertRaises(ValidationError):
            LeaveBalanceEntry.objects.create(
                employee=self.employee, leave_type=leave_type,
                entry_date=date(2026, 2, 2), days=Decimal("1.00"),
                entry_type="taken",
            )


class PayrollRunWorkflowTests(PayrollConfigurationTests):
    def setUp(self):
        super().setUp()
        self.period = PayrollPeriod.objects.create(
            school=self.school, name="February 2026",
            start_date=date(2026, 2, 1), end_date=date(2026, 2, 28),
            payment_date=date(2026, 3, 5), scheduled_working_days=Decimal("1.00"),
        )
        self.employee.date_of_birth = date(1985, 6, 1)
        self.employee.save()
        self.contract.nec_classification = "Independent day urban"
        self.contract.nec_grade = "B1"
        self.contract.save()
        EmployeePayrollProfile.objects.create(employee=self.employee, apwcs_category="Education")
        self._create_approved_rule("zimra", "PAYE", "USD", [
            {"code": "BAND", "label": "All income", "rule_type": "tax_band",
             "currency": "USD", "threshold_from": Decimal("0"),
             "rate_percent": Decimal("10")},
        ])
        self._create_approved_rule("zimra", "AIDS_LEVY", "USD", [
            {"code": "AIDS", "label": "AIDS Levy", "rule_type": "levy",
             "currency": "USD", "rate_percent": Decimal("3")},
        ])
        self._create_approved_rule("nssa", "PENSION", "BOTH", [
            {"code": "NSSA-USD", "label": "NSSA", "rule_type": "contribution",
             "currency": "USD", "employee_rate_percent": Decimal("4.5"),
             "employer_rate_percent": Decimal("4.5"), "ceiling_amount": Decimal("700")},
        ])
        self._create_approved_rule("nec", "LEVY", "BOTH", [
            {"code": "NEC-B1", "label": "NEC", "rule_type": "levy",
             "currency": "USD", "employee_rate_percent": Decimal("2"),
             "employer_rate_percent": Decimal("2"),
             "institution_classification": "Independent day urban", "grade": "B1"},
        ])
        self._create_approved_rule("apwcs", "APWCS", "BOTH", [
            {"code": "APWCS-EDU", "label": "APWCS", "rule_type": "contribution",
             "currency": "USD", "employee_rate_percent": Decimal("0"),
             "employer_rate_percent": Decimal("1")},
        ])
        record_staff_attendance(
            employee=self.employee, attendance_date=date(2026, 2, 2),
            status="present", recorded_by=self.user, campus=self.campus,
            hours_worked=Decimal("8.00"),
        )
        self.run = PayrollRun.objects.create(
            school=self.school, period=self.period, run_number="PAY-2026-02",
        )

    def _create_approved_rule(self, authority, code, currency_scope, items):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority=authority, code=code,
            name=f"{authority.upper()} {code}", version=f"TEST-{authority}-{code}",
            currency_scope=currency_scope, effective_from=date(2026, 1, 1),
            source_title="Synthetic payroll workflow test schedule",
            source_reference="TEST-ONLY",
        )
        for item in items:
            StatutoryRuleItem.objects.create(rule_set=rule_set, **item)
        rule_set.status = "approved"
        rule_set.approved_by = self.user
        rule_set.approved_at = timezone.now()
        rule_set.save()

    def test_approved_employee_loan_is_deducted_and_repaid_once_on_payroll_approval(self):
        loan = EmployeeLoan.objects.create(
            employee=self.employee, reference="ADV-001",
            description="Emergency salary advance",
            principal_amount=Decimal("200.00"),
            installment_amount=Decimal("100.00"),
            currency="USD", start_date=date(2026, 2, 1),
            created_by=self.user,
        )
        approver = get_user_model().objects.create_user(username="loan-approver")
        approve_employee_loan(loan=loan, approver=approver)
        calculate_payroll_run(run=self.run, actor=self.user)
        loan_line = self.run.lines.get(employee=self.employee, source="loan")
        self.assertEqual(loan_line.amount, Decimal("100.00"))
        reviewed = mark_payroll_run_reviewed(run=self.run, actor=self.user)
        payroll_approver = get_user_model().objects.create_user(username="loan-payroll-approver")
        approved = approve_payroll_run(run=reviewed, actor=payroll_approver)
        repayment = EmployeeLoanRepayment.objects.get(loan=loan, payroll_run=approved)
        self.assertEqual(repayment.amount, Decimal("100.00"))
        loan.refresh_from_db()
        self.assertEqual(loan.outstanding_balance, Decimal("100.00"))
        self.assertEqual(loan.status, "approved")
        loan.principal_amount = Decimal("500.00")
        with self.assertRaisesMessage(ValidationError, "immutable"):
            loan.save()
        with self.assertRaisesMessage(ValidationError, "bulk updates"):
            EmployeeLoan.objects.filter(pk=loan.pk).update(principal_amount=Decimal("500.00"))
        with self.assertRaisesMessage(ValidationError, "cannot be deleted"):
            loan.delete()

    def test_unapproved_employee_loan_is_not_deducted(self):
        EmployeeLoan.objects.create(
            employee=self.employee, reference="ADV-DRAFT",
            description="Unapproved advance",
            principal_amount=Decimal("200.00"),
            installment_amount=Decimal("100.00"),
            currency="USD", start_date=date(2026, 2, 1),
            created_by=self.user,
        )
        calculate_payroll_run(run=self.run, actor=self.user)
        self.assertFalse(self.run.lines.filter(source="loan").exists())

    def test_payroll_run_snapshots_contract_and_currency_lines(self):
        PayrollStructureLine = SalaryStructureLine
        PayrollStructureLine.objects.create(
            structure=self.structure, component=self.component,
            amount_type="fixed", amount=Decimal("100.00"),
            currency="USD", effective_from=date(2026, 1, 1),
        )
        result = calculate_payroll_run(run=self.run, actor=self.user)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "calculated")
        self.assertEqual(result["employee_count"], 1)
        self.assertEqual(self.run.lines.filter(employee=self.employee).exclude(source="statutory").count(), 2)
        summary = payroll_currency_summary(self.run)
        self.assertEqual(summary["USD"]["gross_earnings"], Decimal("1100.00"))
        self.assertEqual(summary["USD"]["employee_deductions"], Decimal("166.80"))
        self.assertEqual(summary["USD"]["employer_contributions"], Decimal("64.50"))
        self.assertEqual(self.run.calculation_version, "academialink-zimbabwe-statutory-v3")

    def test_payroll_run_prorates_earnings_using_attendance_work_entries(self):
        work = WorkEntry.objects.get(employee=self.employee, source="attendance")
        work.paid_days = Decimal("0.50")
        work.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        basic = self.run.lines.get(employee=self.employee, component_code="BASIC")
        self.assertEqual(basic.amount, Decimal("500.00"))
        self.assertEqual(self.run.lines.get(employee=self.employee, component_code="PAYE").amount, Decimal("50.00"))

    def test_payroll_run_blocks_incomplete_daily_attendance(self):
        StaffAttendance.objects.filter(employee=self.employee).delete()
        WorkEntry.objects.filter(employee=self.employee).delete()
        with self.assertRaisesMessage(ValidationError, "expected 1 daily attendance records"):
            calculate_payroll_run(run=self.run, actor=self.user)

    def test_approved_overtime_is_paid_using_configured_effective_multiplier(self):
        self.period.standard_hours_per_day = Decimal("8.00")
        self.period.save()
        self._create_approved_rule("other", "OVERTIME", "BOTH", [
            {"code": "WEEKDAY", "label": "Weekday overtime 1.5x",
             "rule_type": "fixed", "currency": "USD",
             "rate_percent": Decimal("150"), "taxable": True, "pensionable": False},
        ])
        overtime = OvertimeRequest.objects.create(
            employee=self.employee, work_date=date(2026, 2, 2),
            overtime_type="weekday", hours=Decimal("2.00"),
            reason="Approved test overtime", requested_by=self.user,
        )
        review_overtime_request(
            request=overtime, reviewer=self.user, approve=True,
            review_note="Approved test",
        )
        calculate_payroll_run(run=self.run, actor=self.user)
        overtime_line = self.run.lines.get(employee=self.employee, source="overtime")
        self.assertEqual(overtime_line.amount, Decimal("375.00"))
        self.assertTrue(overtime_line.taxable)
        self.assertFalse(overtime_line.pensionable)

    def test_overtime_blocks_payroll_without_period_hours_or_approved_multiplier(self):
        overtime = OvertimeRequest.objects.create(
            employee=self.employee, work_date=date(2026, 2, 2),
            overtime_type="weekday", hours=Decimal("2.00"),
            reason="Missing rules test", requested_by=self.user,
        )
        review_overtime_request(request=overtime, reviewer=self.user, approve=True)
        with self.assertRaisesMessage(ValidationError, "standard hours per day"):
            calculate_payroll_run(run=self.run, actor=self.user)
        self.period.standard_hours_per_day = Decimal("8.00")
        self.period.save()
        with self.assertRaisesMessage(ValidationError, "OVERTIME rule set"):
            calculate_payroll_run(run=self.run, actor=self.user)

    def test_dated_school_calendar_handles_holidays_and_partial_contracts(self):
        self.contract.start_date = date(2026, 2, 2)
        self.contract.save()
        current = date(2026, 2, 1)
        for day_index in range(28):
            day_type = "working" if current == date(2026, 2, 2) else ("holiday" if current == date(2026, 2, 1) else "weekend")
            PayrollWorkCalendarDay.objects.create(
                school=self.school, calendar_date=current, day_type=day_type,
                standard_hours=Decimal("8.00") if day_type == "working" else None,
                description="Synthetic calendar test",
            )
            current += timedelta(days=1)
        self.period.scheduled_working_days = None
        self.period.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        basic = self.run.lines.get(employee=self.employee, component_code="BASIC")
        self.assertEqual(basic.amount, Decimal("1000.00"))

    def test_incomplete_dated_school_calendar_blocks_payroll(self):
        PayrollWorkCalendarDay.objects.create(
            school=self.school, calendar_date=date(2026, 2, 2),
            day_type="working", standard_hours=Decimal("8.00"),
        )
        with self.assertRaisesMessage(ValidationError, "exactly one entry for every date"):
            calculate_payroll_run(run=self.run, actor=self.user)

    def test_weekly_payroll_uses_the_configured_pay_cycle(self):
        self.contract.pay_frequency = "weekly"
        self.contract.save()
        self.period.end_date = date(2026, 2, 7)
        self.period.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        self.assertEqual(self.run.lines.get(employee=self.employee, component_code="BASIC").amount, Decimal("1000.00"))

    def test_fortnightly_payroll_uses_the_configured_pay_cycle(self):
        self.contract.pay_frequency = "fortnightly"
        self.contract.save()
        self.period.end_date = date(2026, 2, 14)
        self.period.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        self.assertEqual(self.run.lines.get(employee=self.employee, component_code="BASIC").amount, Decimal("1000.00"))

    def test_daily_payroll_uses_paid_days(self):
        self.contract.pay_frequency = "daily"
        self.contract.base_salary = Decimal("100.00")
        self.contract.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        self.assertEqual(self.run.lines.get(employee=self.employee, component_code="BASIC").amount, Decimal("100.00"))

    def test_hourly_payroll_uses_approved_regular_hours(self):
        self.contract.pay_frequency = "hourly"
        self.contract.base_salary = Decimal("20.00")
        self.contract.save()
        self.period.standard_hours_per_day = Decimal("8.00")
        self.period.save()
        calculate_payroll_run(run=self.run, actor=self.user)
        self.assertEqual(self.run.lines.get(employee=self.employee, component_code="BASIC").amount, Decimal("160.00"))

    def test_review_and_maker_checker_approval_generate_immutable_payslip(self):
        with self.assertRaises(ValidationError):
            mark_payroll_run_reviewed(run=self.run, actor=self.user)
        calculate_payroll_run(run=self.run, actor=self.user)
        reviewed = mark_payroll_run_reviewed(run=self.run, actor=self.user)
        self.assertEqual(reviewed.status, "reviewed")
        with self.assertRaisesMessage(ValidationError, "different people"):
            approve_payroll_run(run=reviewed, actor=self.user)
        approver = get_user_model().objects.create_user(username="payroll-approver")
        approved = approve_payroll_run(run=reviewed, actor=approver)
        self.assertEqual(approved.status, "approved")
        self.assertEqual(approved.payslips.count(), 1)
        slip = approved.payslips.get(employee=self.employee)
        self.assertEqual(slip.totals_snapshot["currencies"]["USD"]["gross"], "1000.00")
        self.assertEqual(slip.totals_snapshot["currencies"]["USD"]["net_pay"], "845.50")
        with self.assertRaisesMessage(ValidationError, "immutable"):
            slip.delete()
        with self.assertRaisesMessage(ValidationError, "immutable"):
            PayrollSlip.objects.filter(pk=slip.pk).update(totals_snapshot={})
        batch = prepare_payroll_payment_batch(
            run=approved, currency="USD", payment_method="bank", actor=approver,
        )
        self.assertEqual(batch.status, "ready")
        payment = batch.payments.get(employee=self.employee)
        self.assertEqual(payment.amount, Decimal("845.50"))
        mark_payroll_payment_paid(payment=payment, reference="BANK-REF-001")
        payment.refresh_from_db()
        batch.refresh_from_db()
        self.assertEqual(payment.status, "paid")
        self.assertEqual(batch.status, "paid")

    def test_payroll_period_rejects_overlapping_period(self):
        with self.assertRaises(ValidationError):
            PayrollPeriod.objects.create(
                school=self.school, name="February alternative",
                start_date=date(2026, 2, 15), end_date=date(2026, 3, 15),
                payment_date=date(2026, 3, 20),
            )


class PayrollAccountingPostingTests(PayrollRunWorkflowTests):
    def test_approved_payroll_posts_balanced_currency_journal_once(self):
        calculate_payroll_run(run=self.run, actor=self.user)
        reviewed = mark_payroll_run_reviewed(run=self.run, actor=self.user)
        approver = get_user_model().objects.create_user(username="journal-approver")
        approved = approve_payroll_run(run=reviewed, actor=approver)

        from finance.services import ensure_finance_setup
        accounts = ensure_finance_setup(self.school)
        journal = self.school.finance_journals.get(code="GEN")
        PayrollAccountingMapping.objects.create(
            school=self.school, journal=journal,
            salary_expense_account=accounts["5000"],
            employer_contribution_expense_account=accounts["5000"],
            payroll_payable_account=accounts["2000"],
            statutory_payable_account=accounts["2000"],
        )
        entries = post_payroll_run_to_accounting(run=approved, actor=self.user)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "posted")
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry.status, "posted")
        self.assertEqual(entry.total_debit, entry.total_credit)
        self.assertEqual(entry.total_debit, Decimal("1061.50"))
        again = post_payroll_run_to_accounting(run=self.run, actor=self.user)
        self.assertEqual([item.pk for item in again], [entry.pk])
        self.assertEqual(self.school.finance_entries.filter(source="hr_payroll").count(), 1)

    def test_loan_deductions_post_to_their_separate_payable_account(self):
        loan = EmployeeLoan.objects.create(
            employee=self.employee, reference="ADV-JRN",
            description="Payroll journal loan test",
            principal_amount=Decimal("200.00"),
            installment_amount=Decimal("100.00"),
            currency="USD", start_date=date(2026, 2, 1),
            created_by=self.user,
        )
        loan_approver = get_user_model().objects.create_user(username="loan-journal-approver")
        approve_employee_loan(loan=loan, approver=loan_approver)
        calculate_payroll_run(run=self.run, actor=self.user)
        reviewed = mark_payroll_run_reviewed(run=self.run, actor=self.user)
        payroll_approver = get_user_model().objects.create_user(username="loan-journal-payroll-approver")
        approved = approve_payroll_run(run=reviewed, actor=payroll_approver)
        from finance.services import ensure_finance_setup
        accounts = ensure_finance_setup(self.school)
        PayrollAccountingMapping.objects.create(
            school=self.school, journal=self.school.finance_journals.get(code="GEN"),
            salary_expense_account=accounts["5000"],
            employer_contribution_expense_account=accounts["5000"],
            payroll_payable_account=accounts["2000"],
            statutory_payable_account=accounts["2000"],
            other_deduction_payable_account=accounts["2000"],
        )
        entries = post_payroll_run_to_accounting(run=approved, actor=self.user)
        self.assertEqual(len(entries), 1)
        loan_liability = entries[0].lines.filter(description="Employee loan and other deductions payable").first()
        self.assertIsNotNone(loan_liability)
        self.assertEqual(loan_liability.credit, Decimal("100.00"))
        self.assertEqual(entries[0].total_debit, entries[0].total_credit)

    def test_payroll_posting_requires_school_account_mapping(self):
        calculate_payroll_run(run=self.run, actor=self.user)
        reviewed = mark_payroll_run_reviewed(run=self.run, actor=self.user)
        approver = get_user_model().objects.create_user(username="journal-approver-no-map")
        approved = approve_payroll_run(run=reviewed, actor=approver)
        with self.assertRaisesMessage(ValidationError, "account mapping"):
            post_payroll_run_to_accounting(run=approved, actor=self.user)


class HRTimeAndLeaveWorkflowTests(HRFoundationTests):
    def test_leave_approval_consumes_ledger_balance_once(self):
        leave_type = LeaveType.objects.create(
            school=self.school, code="ANNUAL", name="Annual leave", paid=True,
        )
        LeaveBalanceEntry.objects.create(
            employee=self.employee, leave_type=leave_type,
            entry_date=date(2026, 1, 1), days=Decimal("10.00"), entry_type="opening",
        )
        request = LeaveRequest.objects.create(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 2, 2), end_date=date(2026, 2, 4),
            requested_days=Decimal("3.00"),
        )
        approved = review_leave_request(
            request=request, reviewer=self.user, approve=True, review_note="Approved",
        )
        self.assertEqual(approved.status, "approved")
        balance = sum(LeaveBalanceEntry.objects.filter(
            employee=self.employee, leave_type=leave_type,
        ).values_list("days", flat=True), Decimal("0.00"))
        self.assertEqual(balance, Decimal("7.00"))
        with self.assertRaises(ValidationError):
            review_leave_request(request=approved, reviewer=self.user, approve=True)

    def test_leave_approval_rejects_insufficient_balance(self):
        leave_type = LeaveType.objects.create(
            school=self.school, code="ANNUAL2", name="Annual leave",
        )
        request = LeaveRequest.objects.create(
            employee=self.employee, leave_type=leave_type,
            start_date=date(2026, 2, 2), end_date=date(2026, 2, 5),
            requested_days=Decimal("4.00"),
        )
        with self.assertRaises(ValidationError):
            review_leave_request(request=request, reviewer=self.user, approve=True)
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")

    def test_attendance_creates_approved_work_entry(self):
        attendance = record_staff_attendance(
            employee=self.employee, attendance_date=date(2026, 2, 2),
            status="present", recorded_by=self.user,
            hours_worked=Decimal("8.00"), campus=self.campus,
        )
        self.assertEqual(attendance.status, "present")
        work = WorkEntry.objects.get(employee=self.employee, source="attendance")
        self.assertEqual(work.regular_hours, Decimal("8.00"))
        self.assertTrue(work.approved)

    def test_overtime_requires_approval_before_work_entry(self):
        overtime = OvertimeRequest.objects.create(
            employee=self.employee, work_date=date(2026, 2, 2),
            hours=Decimal("2.50"), reason="Exam supervision",
            requested_by=self.user,
        )
        self.assertFalse(WorkEntry.objects.filter(source="overtime").exists())
        reviewed = review_overtime_request(
            request=overtime, reviewer=self.user, approve=True, review_note="Approved",
        )
        self.assertEqual(reviewed.status, "approved")
        work = WorkEntry.objects.get(employee=self.employee, source="overtime")
        self.assertEqual(work.overtime_hours, Decimal("2.50"))



class PAYECalculationEngineTests(HRFoundationTests):
    def _approved_rule_set(self, *, code, currency_scope, items, version):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority="zimra", code=code,
            name=code.replace("_", " ").title(), version=version,
            currency_scope=currency_scope, effective_from=date(2026, 1, 1),
            source_title="Synthetic test rule set",
            source_reference="TEST-ONLY",
        )
        for item in items:
            StatutoryRuleItem.objects.create(rule_set=rule_set, **item)
        rule_set.status = "approved"
        rule_set.approved_by = self.user
        rule_set.approved_at = timezone.now()
        rule_set.save()
        return rule_set

    def _create_usd_tax_rules(self):
        self._approved_rule_set(
            code="PAYE", currency_scope="USD", version="TEST-USD-1",
            items=[
                {"code": "BAND-1", "label": "0 to 100", "rule_type": "tax_band",
                 "currency": "USD", "threshold_from": Decimal("0"),
                 "threshold_to": Decimal("100"), "rate_percent": Decimal("0")},
                {"code": "BAND-2", "label": "100 to 300", "rule_type": "tax_band",
                 "currency": "USD", "threshold_from": Decimal("100"),
                 "threshold_to": Decimal("300"), "rate_percent": Decimal("20")},
                {"code": "BAND-3", "label": "Above 300", "rule_type": "tax_band",
                 "currency": "USD", "threshold_from": Decimal("300"),
                 "rate_percent": Decimal("25")},
                {"code": "CREDIT", "label": "Test credit", "rule_type": "credit",
                 "currency": "USD", "fixed_amount": Decimal("5.00")},
            ],
        )
        self._approved_rule_set(
            code="AIDS_LEVY", currency_scope="USD", version="TEST-AIDS-1",
            items=[
                {"code": "AIDS", "label": "Test AIDS levy", "rule_type": "levy",
                 "currency": "USD", "rate_percent": Decimal("3.00")},
            ],
        )

    def test_usd_paye_uses_progressive_bands_credits_then_aids_levy(self):
        self._create_usd_tax_rules()
        result = calculate_paye_from_approved_rules(
            school=self.school, taxable_by_currency={"USD": Decimal("400.00")},
            on_date=date(2026, 2, 28), eligible_credit_codes={"CREDIT"},
        )
        self.assertEqual(result["table_currency"], "USD")
        self.assertEqual(result["paye_before_credits"], Decimal("65.00"))
        self.assertEqual(result["credits_applied"], Decimal("5.00"))
        self.assertEqual(result["paye_after_credits"], Decimal("60.00"))
        self.assertEqual(result["aids_levy"], Decimal("1.80"))
        self.assertEqual(result["currency_liabilities"], {"USD": Decimal("61.80")})

    def test_zwg_only_paye_uses_approved_zwg_table_without_exchange_rate(self):
        self._approved_rule_set(
            code="PAYE", currency_scope="ZWG", version="TEST-ZWG-1",
            items=[
                {"code": "ZWG-BAND-1", "label": "0 onward", "rule_type": "tax_band",
                 "currency": "ZWG", "threshold_from": Decimal("0"),
                 "rate_percent": Decimal("10")},
            ],
        )
        self._approved_rule_set(
            code="AIDS_LEVY", currency_scope="ZWG", version="TEST-ZWG-AIDS-1",
            items=[
                {"code": "ZWG-AIDS", "label": "ZWG AIDS levy", "rule_type": "levy",
                 "currency": "ZWG", "rate_percent": Decimal("3.00")},
            ],
        )
        result = calculate_paye_from_approved_rules(
            school=self.school, taxable_by_currency={"ZWG": Decimal("1000.00")},
            on_date=date(2026, 2, 28),
        )
        self.assertEqual(result["table_currency"], "ZWG")
        self.assertFalse(result["mixed_currency"])
        self.assertEqual(result["paye_after_credits"], Decimal("100.00"))
        self.assertEqual(result["aids_levy"], Decimal("3.00"))
        self.assertEqual(result["currency_liabilities"], {"ZWG": Decimal("103.00")})

    def test_mixed_usd_and_zwg_uses_usd_table_and_apportions_liability(self):
        self._create_usd_tax_rules()
        rate = PayrollExchangeRate.objects.create(
            school=self.school, base_currency="USD", quote_currency="ZWG",
            effective_date=date(2026, 2, 1), rate=Decimal("25.00000000"),
            source="Synthetic test rate",
        )
        rate.status = "approved"
        rate.approved_by = self.user
        rate.approved_at = timezone.now()
        rate.save()
        result = calculate_paye_from_approved_rules(
            school=self.school,
            taxable_by_currency={"USD": Decimal("200.00"), "ZWG": Decimal("5000.00")},
            on_date=date(2026, 2, 28), eligible_credit_codes={"CREDIT"},
        )
        self.assertTrue(result["mixed_currency"])
        self.assertEqual(result["table_currency"], "USD")
        self.assertEqual(result["taxable_income_table_currency"], Decimal("400.00"))
        self.assertEqual(result["currency_liabilities"]["USD"], Decimal("30.90"))
        self.assertEqual(result["currency_liabilities"]["ZWG"], Decimal("772.50"))
        self.assertEqual(result["rule_versions"]["paye"], "TEST-USD-1")

    def test_paye_blocks_missing_approved_rule_sets_or_mixed_currency_rate(self):
        with self.assertRaisesMessage(ValidationError, "Approved, effective-dated"):
            calculate_paye_from_approved_rules(
                school=self.school, taxable_by_currency={"USD": Decimal("100.00")},
                on_date=date(2026, 2, 28),
            )
        with self.assertRaisesMessage(ValidationError, "cannot be negative"):
            calculate_paye_from_approved_rules(
                school=self.school, taxable_by_currency={"USD": Decimal("-1.00")},
                on_date=date(2026, 2, 28),
            )
        self._create_usd_tax_rules()
        with self.assertRaisesMessage(ValidationError, "approved USD-to-ZWG exchange rate"):
            calculate_paye_from_approved_rules(
                school=self.school,
                taxable_by_currency={"USD": Decimal("100.00"), "ZWG": Decimal("2500.00")},
                on_date=date(2026, 2, 28),
            )

    def test_paye_rejects_incomplete_tax_band_ranges(self):
        self._approved_rule_set(
            code="PAYE", currency_scope="USD", version="TEST-GAP-1",
            items=[
                {"code": "BAND-1", "label": "0 to 100", "rule_type": "tax_band",
                 "currency": "USD", "threshold_from": Decimal("0"),
                 "threshold_to": Decimal("100"), "rate_percent": Decimal("0")},
                {"code": "BAND-2", "label": "150 onward", "rule_type": "tax_band",
                 "currency": "USD", "threshold_from": Decimal("150"),
                 "rate_percent": Decimal("20")},
            ],
        )
        self._approved_rule_set(
            code="AIDS_LEVY", currency_scope="USD", version="TEST-AIDS-GAP-1",
            items=[
                {"code": "AIDS", "label": "Test AIDS levy", "rule_type": "levy",
                 "currency": "USD", "rate_percent": Decimal("3.00")},
            ],
        )
        with self.assertRaisesMessage(ValidationError, "contiguous and start at zero"):
            calculate_paye_from_approved_rules(
                school=self.school, taxable_by_currency={"USD": Decimal("200.00")},
                on_date=date(2026, 2, 28),
            )



class StatutoryContributionCalculationTests(HRFoundationTests):
    def _approved_schedule(self, *, authority, code, currency_scope, items):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority=authority, code=code,
            name=f"{authority.upper()} {code}", version="TEST-1",
            currency_scope=currency_scope, effective_from=date(2026, 1, 1),
            source_title="Synthetic test schedule", source_reference="TEST-ONLY",
        )
        for item in items:
            StatutoryRuleItem.objects.create(rule_set=rule_set, **item)
        rule_set.status = "approved"
        rule_set.approved_by = self.user
        rule_set.approved_at = timezone.now()
        rule_set.save()
        return rule_set

    def test_nssa_contributions_apply_currency_specific_ceilings(self):
        self._approved_schedule(
            authority="nssa", code="PENSION", currency_scope="BOTH",
            items=[
                {"code": "USD-PENSION", "label": "USD pension", "rule_type": "contribution",
                 "currency": "USD", "employee_rate_percent": Decimal("4.5"),
                 "employer_rate_percent": Decimal("4.5"), "ceiling_amount": Decimal("700.00")},
                {"code": "ZWG-PENSION", "label": "ZWG pension", "rule_type": "contribution",
                 "currency": "ZWG", "employee_rate_percent": Decimal("4.5"),
                 "employer_rate_percent": Decimal("4.5"), "ceiling_amount": Decimal("17500.00")},
            ],
        )
        result = calculate_contributions_from_approved_rules(
            school=self.school, authority="nssa", code="PENSION",
            currency_scope="BOTH",
            bases_by_currency={"USD": Decimal("1000.00"), "ZWG": Decimal("25000.00")},
            on_date=date(2026, 2, 28),
        )
        self.assertEqual(result["results"]["USD"]["assessable_base"], Decimal("700.00"))
        self.assertEqual(result["results"]["USD"]["employee_amount"], Decimal("31.50"))
        self.assertEqual(result["results"]["USD"]["employer_amount"], Decimal("31.50"))
        self.assertEqual(result["results"]["ZWG"]["assessable_base"], Decimal("17500.00"))
        self.assertEqual(result["results"]["ZWG"]["employee_amount"], Decimal("787.50"))

    def test_education_nec_rule_requires_matching_classification_and_grade(self):
        self._approved_schedule(
            authority="nec", code="LEVY", currency_scope="BOTH",
            items=[
                {"code": "INDEPENDENT-URBAN-B1", "label": "Employee and employer levy",
                 "rule_type": "levy", "currency": "USD",
                 "employee_rate_percent": Decimal("2.0"),
                 "employer_rate_percent": Decimal("2.0"),
                 "institution_classification": "Independent day urban", "grade": "B1"},
            ],
        )
        result = calculate_contributions_from_approved_rules(
            school=self.school, authority="nec", code="LEVY",
            currency_scope="BOTH", bases_by_currency={"USD": Decimal("1000.00")},
            on_date=date(2026, 2, 28),
            institution_classification="Independent day urban", grade="B1",
            rule_type="levy",
        )
        self.assertEqual(result["results"]["USD"]["employee_amount"], Decimal("20.00"))
        self.assertEqual(result["results"]["USD"]["employer_amount"], Decimal("20.00"))
        with self.assertRaisesMessage(ValidationError, "No NEC LEVY rule applies"):
            calculate_contributions_from_approved_rules(
                school=self.school, authority="nec", code="LEVY",
                currency_scope="BOTH", bases_by_currency={"USD": Decimal("1000.00")},
                on_date=date(2026, 2, 28),
                institution_classification="Independent day rural", grade="B1",
                rule_type="levy",
            )



class HRPayrollConfigurationViewTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)
        self.workspace_patch = patch(
            "hr.views._payroll_workspace",
            return_value=(self.school, self.membership, self.school.campuses.all()),
        )
        self.workspace_patch.start()
        self.addCleanup(self.workspace_patch.stop)

    def test_employee_payroll_profile_can_be_created_and_union_stop_order_requires_membership(self):
        response = self.client.get(
            reverse("hr:employee_payroll_profile", kwargs={"pk": self.employee.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EmployeePayrollProfile.objects.filter(employee=self.employee).exists())
        response = self.client.post(
            reverse("hr:employee_payroll_profile", kwargs={"pk": self.employee.pk}),
            {
                "tax_identifier": "TAX-TEST",
                "nssa_number": "NSSA-TEST",
                "union_name": "Education Union",
                "union_member": "on",
                "union_stop_order_authorised": "on",
                "bank_name": "Test Bank",
                "bank_branch": "Main",
                "account_name": "Tariro Moyo",
                "masked_account_reference": "****1234",
            },
        )
        self.assertEqual(response.status_code, 302)
        profile = EmployeePayrollProfile.objects.get(employee=self.employee)
        self.assertTrue(profile.union_member)
        self.assertTrue(profile.union_stop_order_authorised)
        self.assertEqual(profile.masked_account_reference, "****1234")

    def test_statutory_rule_set_must_have_items_before_approval_and_is_locked_after(self):
        response = self.client.post(
            reverse("hr:statutory_rule_create"),
            {
                "authority": "zimra", "code": "PAYE", "name": "PAYE USD",
                "version": "2026-test-1", "currency_scope": "USD",
                "effective_from": "2026-01-01", "effective_to": "",
                "source_title": "Test only", "source_reference": "TEST",
                "source_url": "", "publication_date": "",
                "remittance_frequency": "monthly", "remittance_due_day": "10",
                "remittance_month_offset": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        rule_set = StatutoryRuleSet.objects.get(school=self.school, code="PAYE")
        response = self.client.post(
            reverse("hr:statutory_rule_approve", kwargs={"pk": rule_set.pk})
        )
        self.assertEqual(response.status_code, 302)
        rule_set.refresh_from_db()
        self.assertEqual(rule_set.status, "draft")

        response = self.client.post(
            reverse("hr:statutory_rule_item_create", kwargs={"pk": rule_set.pk}),
            {
                "code": "BAND-1", "label": "First band", "rule_type": "tax_band",
                "currency": "USD", "threshold_from": "0", "threshold_to": "100",
                "rate_percent": "0", "employee_rate_percent": "",
                "employer_rate_percent": "", "fixed_amount": "",
                "ceiling_amount": "", "institution_classification": "",
                "grade": "", "sequence": "1", "notes": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse("hr:statutory_rule_approve", kwargs={"pk": rule_set.pk})
        )
        self.assertEqual(response.status_code, 302)
        rule_set.refresh_from_db()
        self.assertEqual(rule_set.status, "approved")
        self.assertEqual(rule_set.approved_by, self.user)
        item = rule_set.items.get()
        item.label = "Changed after approval"
        with self.assertRaises(ValidationError):
            item.save()

    def test_exchange_rate_is_draft_until_approved_then_immutable(self):
        response = self.client.post(
            reverse("hr:exchange_rate_create"),
            {
                "base_currency": "USD", "quote_currency": "ZWG",
                "effective_date": "2026-02-01", "rate": "25.00000000",
                "source": "Test only", "source_url": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        rate = PayrollExchangeRate.objects.get(school=self.school)
        self.assertEqual(rate.status, "draft")
        response = self.client.post(
            reverse("hr:exchange_rate_approve", kwargs={"pk": rate.pk})
        )
        self.assertEqual(response.status_code, 302)
        rate.refresh_from_db()
        self.assertEqual(rate.status, "approved")
        rate.rate = Decimal("26.00000000")
        with self.assertRaises(ValidationError):
            rate.save()


class HRPayrollRolePermissionTests(TestCase):
    def test_central_bursar_has_payroll_access_but_teacher_does_not(self):
        from core.permissions import default_role_permissions
        central = default_role_permissions("central_bursar")["hr-payroll"]
        teacher = default_role_permissions("teacher")["hr-payroll"]
        self.assertTrue(central["access"])
        self.assertTrue(central["read"])
        self.assertTrue(central["approve"])
        self.assertFalse(teacher["access"])
        self.assertFalse(teacher["read"])



class PayrollCalendarImportViewTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])

    def test_calendar_csv_import_creates_working_weekend_and_holiday_days(self):
        upload = SimpleUploadedFile(
            "school-calendar.csv",
            b"date,day_type,standard_hours,description\n"
            b"2026-02-01,holiday,,National holiday\n"
            b"2026-02-02,working,8,School day\n"
            b"2026-02-03,working,7.5,Short day\n",
            content_type="text/csv",
        )
        self.client.force_login(self.user)
        with patch("hr.views._payroll_workspace", return_value=(self.school, self.membership, self.school.campuses.all())):
            response = self.client.post(
                reverse("hr:payroll_calendar"), {"action": "import", "file": upload},
            )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(PayrollWorkCalendarDay.objects.filter(school=self.school).count(), 3)
        short_day = PayrollWorkCalendarDay.objects.get(calendar_date=date(2026, 2, 3))
        self.assertEqual(short_day.standard_hours, Decimal("7.50"))

    def test_calendar_csv_import_rejects_duplicate_dates_atomically(self):
        upload = SimpleUploadedFile(
            "duplicate-calendar.csv",
            b"date,day_type\n2026-02-01,working\n2026-02-01,holiday\n",
            content_type="text/csv",
        )
        self.client.force_login(self.user)
        with patch("hr.views._payroll_workspace", return_value=(self.school, self.membership, self.school.campuses.all())):
            response = self.client.post(
                reverse("hr:payroll_calendar"), {"action": "import", "file": upload},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(PayrollWorkCalendarDay.objects.filter(school=self.school).count(), 0)


class PayrollRunDetailViewTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)
        self.workspace_patch = patch(
            "hr.views._payroll_workspace",
            return_value=(self.school, self.membership, self.school.campuses.all()),
        )
        self.workspace_patch.start()
        self.addCleanup(self.workspace_patch.stop)
        self.period = PayrollPeriod.objects.create(
            school=self.school, name="December 2026",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
            payment_date=date(2026, 12, 31),
        )
        self.run = PayrollRun.objects.create(
            school=self.school, period=self.period, run_number="PR-2026-12",
            status="calculated",
        )
        PayrollLine.objects.create(
            run=self.run, employee=self.employee, component_code="BASIC",
            component_label="Basic salary", category="earning",
            amount=Decimal("650.00"), currency="USD",
            taxable=True, pensionable=True, source="contract",
        )

    def test_payroll_run_detail_shows_currency_summary_and_component_lines(self):
        response = self.client.get(
            reverse("hr:payroll_run_detail", kwargs={"pk": self.run.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["employee_count"], 1)
        self.assertEqual(response.context["line_count"], 1)
        self.assertEqual(
            response.context["currency_summary"]["USD"]["gross_earnings"],
            Decimal("650.00"),
        )
        self.assertFalse(response.context["is_final_payroll"])

    def test_campus_assigned_staff_cannot_access_schoolwide_payroll(self):
        self.membership.role = "teacher"
        self.membership.save(update_fields=["role"])
        CampusUserAssignment.objects.create(
            school_user=self.membership, campus=self.campus, role="bursar",
        )
        detail = self.client.get(
            reverse("hr:payroll_run_detail", kwargs={"pk": self.run.pk})
        )
        self.assertEqual(detail.status_code, 403)
        calculate = self.client.post(
            reverse("hr:payroll_run_calculate", kwargs={"pk": self.run.pk})
        )
        self.assertEqual(calculate.status_code, 403)
        create_run = self.client.get(reverse("hr:payroll_run_create"))
        self.assertEqual(create_run.status_code, 403)
        statutory_rules = self.client.get(reverse("hr:statutory_rule_list"))
        self.assertEqual(statutory_rules.status_code, 403)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "calculated")

    def test_approved_payroll_run_exposes_immutable_payslip(self):
        approver = get_user_model().objects.create_user(username="detail-approver")
        self.run.status = "reviewed"
        self.run.reviewed_by = self.user
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        slip = PayrollSlip.objects.create(
            run=self.run, employee=self.employee,
            lines_snapshot=[{"code": "BASIC", "amount": "650.00", "currency": "USD"}],
            totals_snapshot={
                "employee_number": self.employee.employee_number,
                "employee_name": self.employee.display_name,
                "period": self.period.name,
                "period_start": self.period.start_date.isoformat(),
                "period_end": self.period.end_date.isoformat(),
                "payment_date": self.period.payment_date.isoformat(),
                "currencies": {"USD": {
                    "gross": "650.00", "employee_deductions": "0.00",
                    "net_pay": "650.00", "employer_contributions": "0.00",
                }},
                "calculation_version": "test",
            },
        )
        response = self.client.get(reverse("hr:payroll_run_detail", kwargs={"pk": self.run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_final_payroll"])
        self.assertEqual(response.context["payslips"].get().pk, slip.pk)

    def test_payment_register_export_contains_only_masked_account_data(self):
        approver = get_user_model().objects.create_user(username="export-approver")
        self.run.status = "reviewed"
        self.run.reviewed_by = self.user
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        EmployeePayrollProfile.objects.create(
            employee=self.employee, bank_name="Test Bank",
            bank_branch="Main", account_name="Tariro Moyo",
            masked_account_reference="****1234",
        )
        batch = prepare_payroll_payment_batch(
            run=self.run, currency="USD", payment_method="bank", actor=approver,
        )
        response = self.client.post(
            reverse("hr:payroll_payment_batch_export", kwargs={"pk": batch.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Masked account reference", response.content)
        self.assertIn(b"****1234", response.content)
        self.assertNotIn(b"full_account_number", response.content)
        batch.refresh_from_db()
        self.assertEqual(batch.status, "exported")

    def test_approved_run_exports_configured_statutory_remittance_due_date(self):
        approver = get_user_model().objects.create_user(username="remittance-approver")
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority="zimra", code="PAYE",
            name="Test PAYE", version="TEST-USD-1", currency_scope="USD",
            effective_from=date(2026, 1, 1), source_title="Synthetic test schedule",
            remittance_frequency="monthly", remittance_due_day=10,
            remittance_month_offset=1,
        )
        rule_set.status = "approved"
        rule_set.approved_by = approver
        rule_set.approved_at = timezone.now()
        rule_set.save()
        PayrollLine.objects.create(
            run=self.run, employee=self.employee, component_code="PAYE",
            component_label="PAYE", category="deduction",
            amount=Decimal("65.00"), currency="USD",
            taxable=False, pensionable=False, source="statutory",
            source_reference="ZIMRA PAYE TEST-USD-1",
        )
        self.run.status = "reviewed"
        self.run.reviewed_by = self.user
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        response = self.client.post(
            reverse("hr:payroll_remittance_export", kwargs={"pk": self.run.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"2027-01-10", response.content)
        self.assertIn(b"Monthly", response.content)

    def test_calendar_day_is_locked_after_payroll_approval(self):
        day = PayrollWorkCalendarDay.objects.create(
            school=self.school, calendar_date=date(2026, 12, 2),
            day_type="working", standard_hours=Decimal("8.00"),
        )
        reviewer = get_user_model().objects.create_user(username="calendar-reviewer")
        approver = get_user_model().objects.create_user(username="calendar-approver")
        self.run.status = "reviewed"
        self.run.reviewed_by = reviewer
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        day.day_type = "holiday"
        with self.assertRaisesMessage(ValidationError, "locked"):
            day.save()

    def test_approved_run_exports_statutory_register(self):
        approver = get_user_model().objects.create_user(username="statutory-export-approver")
        PayrollLine.objects.create(
            run=self.run, employee=self.employee, component_code="PAYE",
            component_label="PAYE", category="deduction",
            amount=Decimal("65.00"), currency="USD",
            taxable=False, pensionable=False, source="statutory",
            source_reference="ZIMRA PAYE TEST-1",
        )
        self.run.status = "reviewed"
        self.run.reviewed_by = self.user
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        response = self.client.post(
            reverse("hr:payroll_statutory_export", kwargs={"pk": self.run.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ZIMRA PAYE TEST-1", response.content)
        self.assertIn(b"PAYE", response.content)

    def test_employee_can_view_only_their_own_payslip(self):
        self.membership.role = "teacher"
        self.membership.save(update_fields=["role"])
        approver = get_user_model().objects.create_user(username="slip-approver")
        self.run.status = "reviewed"
        self.run.reviewed_by = approver
        self.run.reviewed_at = timezone.now()
        self.run.save()
        self.run.status = "approved"
        self.run.approved_by = approver
        self.run.approved_at = timezone.now()
        self.run.save()
        slip = PayrollSlip.objects.create(
            run=self.run, employee=self.employee,
            lines_snapshot=[{"code": "BASIC", "label": "Basic salary", "category": "earning", "amount": "650.00", "currency": "USD"}],
            totals_snapshot={"employee_name": self.employee.display_name},
        )
        # The payroll screens stay closed to staff without the HR permission.
        self.assertEqual(
            self.client.get(reverse("hr:payroll_slip_detail", kwargs={"pk": slip.pk})).status_code, 403,
        )
        url = reverse("hr:my_payslip", kwargs={"pk": slip.pk})
        self.assertContains(self.client.get(url), "Basic salary")
        colleague = get_user_model().objects.create_user(username="slip-colleague")
        colleague_member = SchoolUser.objects.create(user=colleague, school=self.school, role="teacher")
        Employee.objects.create(
            school=self.school, school_user=colleague_member, employee_number="EMP-COLLEAGUE",
            first_name="Other", last_name="Colleague", hire_date=date(2024, 1, 8),
        )
        self.client.force_login(colleague)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_reviewed_payroll_run_and_lines_cannot_be_changed_or_deleted(self):
        line = self.run.lines.get()
        self.run.status = "reviewed"
        self.run.reviewed_by = self.user
        self.run.reviewed_at = timezone.now()
        self.run.save()
        line.amount = Decimal("999.00")
        with self.assertRaises(ValidationError):
            line.save()
        with self.assertRaises(ValidationError):
            line.delete()
        with self.assertRaises(ValidationError):
            PayrollLine.objects.filter(run=self.run).delete()
        with self.assertRaises(ValidationError):
            PayrollLine.objects.filter(run=self.run).update(amount=Decimal("1.00"))
        with self.assertRaises(ValidationError):
            PayrollRun.objects.filter(pk=self.run.pk).delete()
        self.run.status = "calculated"
        self.run.reviewed_by = None
        self.run.reviewed_at = None
        with self.assertRaises(ValidationError):
            self.run.save()
        with self.assertRaises(ValidationError):
            self.run.delete()

    def test_payroll_run_detail_cannot_read_another_school_run(self):
        other = School.objects.create(
            name="Other Payroll Detail School", subdomain="other-payroll-detail",
            email="other-payroll-detail@example.test", status="active",
        )
        # The newest school is the default one; keep the tested school current.
        School.objects.filter(pk=other.pk).update(created_at=self.school.created_at - timedelta(days=1))
        other_period = PayrollPeriod.objects.create(
            school=other, name="Other December",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
            payment_date=date(2026, 12, 31),
        )
        other_run = PayrollRun.objects.create(
            school=other, period=other_period, run_number="OTHER-PR-1",
        )
        response = self.client.get(
            reverse("hr:payroll_run_detail", kwargs={"pk": other_run.pk})
        )
        self.assertEqual(response.status_code, 404)



class EmployeeStatutoryPayrollCompositionTests(PayrollConfigurationTests):
    def _approved_rule_set(self, authority, code, items, currency_scope="BOTH"):
        rule_set = StatutoryRuleSet.objects.create(
            school=self.school, authority=authority, code=code,
            name=f"{authority.upper()} {code}", version="TEST-2026-1",
            currency_scope=currency_scope, effective_from=date(2026, 1, 1),
            source_title="Synthetic test schedule", source_reference="TEST-ONLY",
        )
        for item in items:
            StatutoryRuleItem.objects.create(rule_set=rule_set, **item)
        rule_set.status = "approved"
        rule_set.approved_by = self.user
        rule_set.approved_at = timezone.now()
        rule_set.save()
        return rule_set

    def _configure_rules(self):
        self._approved_rule_set("zimra", "PAYE", [
            {"code": "BAND-1", "label": "0 to 100", "rule_type": "tax_band",
             "currency": "USD", "threshold_from": Decimal("0"),
             "threshold_to": Decimal("100"), "rate_percent": Decimal("0")},
            {"code": "BAND-2", "label": "Above 100", "rule_type": "tax_band",
             "currency": "USD", "threshold_from": Decimal("100"),
             "rate_percent": Decimal("10")},
        ], currency_scope="USD")
        self._approved_rule_set("zimra", "AIDS_LEVY", [
            {"code": "AIDS", "label": "AIDS Levy", "rule_type": "levy",
             "currency": "USD", "rate_percent": Decimal("3")},
        ], currency_scope="USD")
        self._approved_rule_set("nssa", "PENSION", [
            {"code": "NSSA-USD", "label": "NSSA pension", "rule_type": "contribution",
             "currency": "USD", "employee_rate_percent": Decimal("4.5"),
             "employer_rate_percent": Decimal("4.5"), "ceiling_amount": Decimal("700")},
        ])
        self._approved_rule_set("nec", "LEVY", [
            {"code": "NEC-B1", "label": "Education NEC levy", "rule_type": "levy",
             "currency": "USD", "employee_rate_percent": Decimal("2"),
             "employer_rate_percent": Decimal("2"),
             "institution_classification": "Independent day urban", "grade": "B1"},
        ])
        self._approved_rule_set("apwcs", "APWCS", [
            {"code": "APWCS-EDU", "label": "APWCS employer premium",
             "rule_type": "contribution", "currency": "USD",
             "employee_rate_percent": Decimal("0"),
             "employer_rate_percent": Decimal("1")},
        ])
        self._approved_rule_set("other", "UNION_DUES", [
            {"code": "UNION-4", "label": "Union dues",
             "rule_type": "contribution", "currency": "USD",
             "employee_rate_percent": Decimal("4"),
             "employer_rate_percent": Decimal("0")},
        ])

    def test_composes_paye_nssa_nec_apwcs_and_authorised_union_dues(self):
        self.employee.date_of_birth = date(1985, 6, 1)
        self.employee.save()
        self.contract.nec_classification = "Independent day urban"
        self.contract.nec_grade = "B1"
        self.contract.save()
        EmployeePayrollProfile.objects.create(
            employee=self.employee, union_member=True,
            union_stop_order_authorised=True, union_name="Education Union",
            apwcs_category="Education",
        )
        self._configure_rules()
        result = calculate_employee_statutory_components(
            contract=self.contract,
            earning_lines=[{
                "code": "BASIC", "label": "Basic salary", "category": "earning",
                "amount": Decimal("1000.00"), "currency": "USD",
                "taxable": True, "pensionable": True,
            }],
            on_date=date(2026, 2, 28),
        )
        lines = {line["code"]: line for line in result["lines"]}
        self.assertEqual(lines["PAYE"]["amount"], Decimal("90.00"))
        self.assertEqual(lines["AIDS_LEVY"]["amount"], Decimal("2.70"))
        self.assertEqual(lines["NSSA_EE"]["amount"], Decimal("31.50"))
        self.assertEqual(lines["NSSA_ER"]["amount"], Decimal("31.50"))
        self.assertEqual(lines["NEC_EE"]["amount"], Decimal("20.00"))
        self.assertEqual(lines["NEC_ER"]["amount"], Decimal("20.00"))
        self.assertEqual(lines["APWCS_ER"]["amount"], Decimal("10.00"))
        self.assertEqual(lines["UNION_DUES"]["amount"], Decimal("40.00"))
        self.assertEqual(lines["UNION_DUES"]["category"], "deduction")

    def test_union_dues_are_not_deducted_without_employee_stop_order_authorisation(self):
        self.employee.date_of_birth = date(1985, 6, 1)
        self.employee.save()
        self.contract.nec_classification = "Independent day urban"
        self.contract.nec_grade = "B1"
        self.contract.save()
        EmployeePayrollProfile.objects.create(
            employee=self.employee, union_member=True,
            union_stop_order_authorised=False, union_name="Education Union",
            apwcs_category="Education",
        )
        self._configure_rules()
        result = calculate_employee_statutory_components(
            contract=self.contract,
            earning_lines=[{
                "code": "BASIC", "label": "Basic salary", "category": "earning",
                "amount": Decimal("1000.00"), "currency": "USD",
                "taxable": True, "pensionable": True,
            }],
            on_date=date(2026, 2, 28),
        )
        self.assertNotIn("union_dues", result["summaries"])
        self.assertNotIn("UNION_DUES", [line["code"] for line in result["lines"]])



class EmployeeCampusHistoryViewTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        from schools.models import Campus
        self.second_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)
        self.workspace_patch = patch(
            "hr.views._workspace",
            return_value=(self.school, self.membership, self.school.campuses.all()),
        )
        self.workspace_patch.start()
        self.addCleanup(self.workspace_patch.stop)
        self.old_assignment = EmployeeCampusAssignment.objects.create(
            employee=self.employee, campus=self.campus,
            assignment_type="primary", start_date=date(2024, 1, 8),
        )

    def _employee_payload(self, primary_campus):
        return {
            "school_user": str(self.membership.pk),
            "employee_number": self.employee.employee_number,
            "first_name": self.employee.first_name,
            "last_name": self.employee.last_name,
            "preferred_name": self.employee.preferred_name,
            "work_email": self.employee.work_email,
            "personal_email": self.employee.personal_email,
            "phone": self.employee.phone,
            "date_of_birth": "",
            "hire_date": "2024-01-08",
            "primary_campus": str(primary_campus) if primary_campus else "",
            "department": str(self.department.pk),
            "position": str(self.position.pk),
            "reports_to": "",
            "status": self.employee.status,
            "notes": self.employee.notes,
        }

    def test_changing_primary_campus_closes_previous_assignment(self):
        response = self.client.post(
            reverse("hr:employee_edit", kwargs={"pk": self.employee.pk}),
            self._employee_payload(self.second_campus.pk),
        )
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.old_assignment.refresh_from_db()
        self.assertEqual(self.employee.primary_campus, self.second_campus)
        self.assertFalse(self.old_assignment.is_active)
        self.assertIsNotNone(self.old_assignment.end_date)
        new_assignment = EmployeeCampusAssignment.objects.get(
            employee=self.employee, campus=self.second_campus,
            assignment_type="primary", is_active=True,
        )
        self.assertIsNone(new_assignment.end_date)

    def test_clearing_primary_campus_closes_active_primary_assignment(self):
        response = self.client.post(
            reverse("hr:employee_edit", kwargs={"pk": self.employee.pk}),
            self._employee_payload(None),
        )
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.old_assignment.refresh_from_db()
        self.assertIsNone(self.employee.primary_campus)
        self.assertFalse(self.old_assignment.is_active)
        self.assertIsNotNone(self.old_assignment.end_date)


class SalaryAdjustmentApprovalWorkflowTests(PayrollConfigurationTests):
    def _request(self, **overrides):
        from .models import SalaryAdjustmentRequest
        values = {
            "employee": self.employee, "component": self.component,
            "amount": Decimal("125.00"), "currency": "USD",
            "effective_from": date(2026, 12, 1), "is_recurring": True,
            "reason": "Approved responsibility allowance for the term.",
            "requested_by": self.user,
        }
        values.update(overrides)
        return SalaryAdjustmentRequest.objects.create(**values)

    def test_pending_request_does_not_enter_payroll_until_approved(self):
        from .payroll_services import build_employee_pay_lines, decide_salary_adjustment
        request = self._request()
        before = build_employee_pay_lines(contract=self.contract, on_date=date(2026, 12, 15))
        self.assertNotIn("HOUSE", [line["code"] for line in before])
        approver = get_user_model().objects.create_user(username="salary-adjustment-approver")
        decided = decide_salary_adjustment(
            request_id=request.pk, actor=approver, decision="approve",
            note="Reviewed against approved budget.",
        )
        self.assertEqual(decided.status, "approved")
        self.assertIsNotNone(decided.pay_item_id)
        after = build_employee_pay_lines(contract=self.contract, on_date=date(2026, 12, 15))
        self.assertIn("HOUSE", [line["code"] for line in after])
        self.assertEqual(decided.pay_item.amount, Decimal("125.00"))

    def test_requester_cannot_approve_own_adjustment(self):
        from django.core.exceptions import ValidationError
        from .payroll_services import decide_salary_adjustment
        request = self._request()
        with self.assertRaisesMessage(ValidationError, "cannot approve or reject their own"):
            decide_salary_adjustment(
                request_id=request.pk, actor=self.user, decision="approve",
            )
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")
        self.assertFalse(EmployeePayItem.objects.filter(reference=f"ADJ-{request.pk}").exists())

    def test_rejected_request_never_creates_payroll_item(self):
        from .payroll_services import decide_salary_adjustment
        request = self._request()
        approver = get_user_model().objects.create_user(username="salary-adjustment-rejector")
        decided = decide_salary_adjustment(
            request_id=request.pk, actor=approver, decision="reject",
            note="Budget not approved.",
        )
        self.assertEqual(decided.status, "rejected")
        self.assertIsNone(decided.pay_item_id)
        self.assertFalse(EmployeePayItem.objects.filter(reference=f"ADJ-{request.pk}").exists())

    def test_decided_request_is_immutable(self):
        from django.core.exceptions import ValidationError
        from .payroll_services import decide_salary_adjustment
        request = self._request()
        approver = get_user_model().objects.create_user(username="salary-adjustment-locker")
        decide_salary_adjustment(request_id=request.pk, actor=approver, decision="reject")
        request.refresh_from_db()
        request.reason = "Changed after decision"
        with self.assertRaisesMessage(ValidationError, "immutable"):
            request.save()


class PayrollJournalReversalWorkflowTests(PayrollConfigurationTests):
    def _posted_payroll_journal(self):
        from finance.models import Account, Journal
        from finance.services import post_entry
        period = PayrollPeriod.objects.create(
            school=self.school, name="December 2026 reversal test",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
            payment_date=date(2026, 12, 31),
        )
        run = PayrollRun.objects.create(
            school=self.school, period=period, run_number="REV-DEC-2026",
        )
        PayrollRun.objects.filter(pk=run.pk).update(
            status="posted", approved_by=self.user, approved_at=timezone.now(),
            posted_at=timezone.now(),
        )
        run.refresh_from_db()
        journal = Journal.objects.create(
            school=self.school, name="Payroll", code="PAY",
        )
        expense = Account.objects.create(
            school=self.school, code="5100", name="Salaries",
            account_type="expense",
        )
        payable = Account.objects.create(
            school=self.school, code="2100", name="Payroll payable",
            account_type="liability",
        )
        entry = post_entry(
            school=self.school, journal=journal, description="Payroll accrual",
            currency="USD", actor=self.membership,
            source="hr_payroll", source_object_id=f"{run.pk}:USD:{self.campus.pk}",
            entry_date=date(2026, 12, 31),
            lines=[
                {"account": expense, "debit": Decimal("100.00")},
                {"account": payable, "credit": Decimal("100.00")},
            ],
        )
        return run, entry

    def test_reversal_requires_independent_approval_and_posts_balanced_counter_entry(self):
        run, entry = self._posted_payroll_journal()
        reversal_request = request_payroll_journal_reversal(
            run=run, journal_entry=entry, actor=self.user,
            reason="Original payroll accrual was posted to the wrong campus.",
        )
        self.assertEqual(reversal_request.status, "pending")
        entry.refresh_from_db()
        self.assertEqual(entry.status, "posted")
        with self.assertRaisesMessage(ValidationError, "reversal is pending or completed"):
            prepare_payroll_payment_batch(run=run, currency="USD")

        approver = get_user_model().objects.create_user(username="payroll-reversal-approver")
        SchoolUser.objects.create(user=approver, school=self.school, role="admin")
        with self.assertRaisesMessage(ValidationError, "cannot approve or reject their own"):
            decide_payroll_journal_reversal(
                request_id=reversal_request.pk, actor=self.user, decision="approve",
            )

        decided = decide_payroll_journal_reversal(
            request_id=reversal_request.pk, actor=approver, decision="approve",
            note="Reviewed the source journal and approved the correction.",
        )
        entry.refresh_from_db()
        reversal = decided.reversal_entry
        self.assertEqual(decided.status, "approved")
        self.assertEqual(entry.status, "reversed")
        self.assertEqual(reversal.status, "posted")
        self.assertEqual(reversal.reversed_entry_id, entry.pk)
        self.assertEqual(reversal.total_debit, entry.total_credit)
        self.assertEqual(reversal.total_credit, entry.total_debit)

    def test_rejected_reversal_does_not_change_original_journal(self):
        run, entry = self._posted_payroll_journal()
        reversal_request = request_payroll_journal_reversal(
            run=run, journal_entry=entry, actor=self.user,
            reason="Check whether this journal should be reversed.",
        )
        approver = get_user_model().objects.create_user(username="payroll-reversal-rejector")
        SchoolUser.objects.create(user=approver, school=self.school, role="admin")
        decided = decide_payroll_journal_reversal(
            request_id=reversal_request.pk, actor=approver, decision="reject",
            note="The original posting is correct.",
        )
        entry.refresh_from_db()
        self.assertEqual(decided.status, "rejected")
        self.assertEqual(entry.status, "posted")
        self.assertFalse(entry.reversal_entries.exists())

    def test_paid_payroll_cannot_request_accrual_reversal(self):
        run, entry = self._posted_payroll_journal()
        PayrollRun.objects.filter(pk=run.pk).update(status="paid")
        run.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "no completed employee payments"):
            request_payroll_journal_reversal(
                run=run, journal_entry=entry, actor=self.user,
                reason="Attempt to reverse after employee payment.",
            )




class HRPayrollDemoSeederWorkflowTests(TestCase):
    def test_demo_seeder_builds_calculable_usd_and_zwg_payroll(self):
        from io import StringIO
        from django.core.management import call_command
        from schools.models import School, SchoolUser
        from .models import Employee, PayrollRun
        from .payroll_services import calculate_payroll_run, payroll_currency_summary

        school = School.objects.create(
            name="Payroll Demo Seeder School",
            subdomain="payroll-demo-seeder",
            email="payroll-demo-seeder@example.test",
            status="active",
            is_demo=True,
        )
        user = get_user_model().objects.create_user(username="payroll-demo-seeder-admin")
        SchoolUser.objects.create(user=user, school=school, role="admin", is_active=True)
        call_command(
            "seed_hr_payroll_demo",
            school_subdomain=school.subdomain,
            stdout=StringIO(),
        )
        self.assertEqual(
            Employee.objects.filter(school=school, employee_number__startswith="DEMO-").count(),
            2,
        )
        run = PayrollRun.objects.get(school=school, run_number__startswith="DEMO-PAY-")
        result = calculate_payroll_run(run=run, actor=user)
        run.refresh_from_db()
        self.assertEqual(run.status, "calculated")
        self.assertEqual(result["employee_count"], 2)
        totals = payroll_currency_summary(run)
        self.assertGreater(totals["USD"]["gross_earnings"], Decimal("0"))
        self.assertGreater(totals["ZWG"]["gross_earnings"], Decimal("0"))

    def test_demo_seeder_refuses_to_write_to_a_live_school(self):
        from io import StringIO
        from django.core.management import call_command, CommandError
        from schools.models import School

        school = School.objects.create(
            name="Live School", subdomain="live-school-payroll",
            email="live-school-payroll@example.test", status="active", is_demo=False,
        )
        with self.assertRaises(CommandError):
            call_command(
                "seed_hr_payroll_demo",
                school_subdomain=school.subdomain,
                stdout=StringIO(),
            )



class PayrollRunAjaxActionTests(HRFoundationTests):
    def setUp(self):
        super().setUp()
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)
        self.workspace_patch = patch(
            "hr.views._payroll_workspace",
            return_value=(self.school, self.membership, self.school.campuses.all()),
        )
        self.workspace_patch.start()
        self.addCleanup(self.workspace_patch.stop)
        self.period = PayrollPeriod.objects.create(
            school=self.school, name="AJAX December 2026",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
            payment_date=date(2026, 12, 31),
        )
        self.run = PayrollRun.objects.create(
            school=self.school, period=self.period, run_number="AJAX-PR-2026-12",
            status="calculated",
        )
        PayrollLine.objects.create(
            run=self.run, employee=self.employee, component_code="BASIC",
            component_label="Basic salary", category="earning",
            amount=Decimal("650.00"), currency="USD",
            taxable=True, pensionable=True, source="contract",
        )

    def test_review_action_returns_json_without_redirecting(self):
        response = self.client.post(
            reverse("hr:payroll_run_review", kwargs={"pk": self.run.pk}),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["detail_url"], reverse("hr:payroll_run_detail", args=[self.run.pk]))
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "reviewed")

    def test_approval_action_returns_json_and_generates_payslip(self):
        reviewer = get_user_model().objects.create_user(username="ajax-payroll-reviewer")
        self.run.status = "reviewed"
        self.run.reviewed_by = reviewer
        self.run.reviewed_at = timezone.now()
        self.run.calculation_version = "academialink-zimbabwe-statutory-v3"
        self.run.save()
        response = self.client.post(
            reverse("hr:payroll_run_approve", kwargs={"pk": self.run.pk}),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, "approved")
        self.assertEqual(self.run.payslips.count(), 1)

    def test_payroll_run_template_submits_primary_actions_in_place(self):
        response = self.client.get(reverse("hr:payroll_run_detail", kwargs={"pk": self.run.pk}))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="payroll-run-content"', html)
        self.assertIn("data-payroll-action", html)
        self.assertIn("replaceWith(replacement)", html)



class PayrollDemoDashboardActionTests(HRFoundationTests):
    def test_admin_can_load_synthetic_payroll_data_without_page_redirect(self):
        from unittest.mock import patch

        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        client = __import__("django.test", fromlist=["Client"]).Client()
        client.force_login(self.user)

        def fake_seed(*args, **kwargs):
            kwargs["stdout"].write("Synthetic USD and ZWG payroll test records are ready.")

        with patch("hr.views._payroll_workspace", return_value=(self.school, self.membership, self.school.campuses.all())), patch("hr.views.call_command", side_effect=fake_seed):
            response = client.post(
                reverse("hr:seed_payroll_demo_data"),
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertIn("Synthetic USD and ZWG", response.json()["message"])
        self.assertEqual(response.json()["detail_url"], reverse("hr:payroll_run_list"))

    def test_non_admin_cannot_load_synthetic_payroll_data(self):
        from django.test import Client

        client = Client()
        client.force_login(self.user)
        with patch("hr.views._payroll_workspace", return_value=(self.school, self.membership, self.school.campuses.all())):
            response = client.post(reverse("hr:seed_payroll_demo_data"))
        self.assertEqual(response.status_code, 403)


class HRRecordScreenTests(HRFoundationTests):
    """Records that HR staff create, correct and cancel through the screens."""

    def setUp(self):
        super().setUp()
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)

    def test_department_position_and_employee_can_be_created_with_a_campus(self):
        response = self.client.post(reverse("hr:department_create"), {
            "code": "SCI", "name": "Science", "campus": self.campus.pk, "is_active": "on",
        })
        self.assertRedirects(response, reverse("hr:department_list"))
        department = Department.objects.get(code="SCI")
        response = self.client.post(reverse("hr:position_create"), {
            "code": "LAB", "title": "Laboratory technician", "department": department.pk,
            "campus": self.campus.pk, "approved_headcount": 1, "is_active": "on",
        })
        self.assertRedirects(response, reverse("hr:position_list"))
        response = self.client.post(reverse("hr:employee_create"), {
            "employee_number": "EMP-050", "first_name": "Rudo", "last_name": "Dube",
            "hire_date": "2025-01-06", "primary_campus": self.campus.pk,
            "department": department.pk, "position": JobPosition.objects.get(code="LAB").pk, "status": "active",
        })
        self.assertRedirects(response, reverse("hr:employee_list"))
        employee = Employee.objects.get(employee_number="EMP-050")
        self.assertEqual(employee.campus_assignments.get().campus, self.campus)

    def test_duplicate_codes_show_an_error_on_the_form(self):
        response = self.client.post(reverse("hr:department_create"), {"code": "ACA", "name": "Again", "is_active": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        response = self.client.post(reverse("hr:employee_create"), {
            "employee_number": "EMP-001", "first_name": "A", "last_name": "B", "hire_date": "2025-01-06", "status": "active",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")

    def test_blank_dates_show_required_errors(self):
        for name in ("leave_create", "contract_create", "loan_create", "salary_adjustment_create", "statutory_rule_create"):
            with self.subTest(name=name):
                response = self.client.post(reverse(f"hr:{name}"), {"csrfmiddlewaretoken": "sent-by-the-browser"})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "This field is required.")

    def test_overlapping_payroll_period_shows_an_error_on_the_form(self):
        data = {"name": "March", "start_date": "2026-03-01", "end_date": "2026-03-31", "payment_date": "2026-03-25"}
        self.assertEqual(self.client.post(reverse("hr:payroll_period_create"), data).status_code, 302)
        response = self.client.post(reverse("hr:payroll_period_create"), {**data, "name": "March again"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot overlap")
        self.assertContains(self.client.get(reverse("hr:payroll_run_create")), ">March</option>")

    def test_draft_contract_can_be_activated_and_structure_created_from_the_screens(self):
        self.client.post(reverse("hr:salary_structure_create"), {
            "code": "STD", "name": "Standard", "pay_frequency": "monthly", "active": "on",
        })
        structure = SalaryStructure.objects.get(school=self.school, code="STD")
        self.client.post(reverse("hr:salary_component_create"), {
            "code": "HOUSE", "name": "Housing", "category": "earning", "taxable": "on", "active": "on",
        })
        self.client.post(reverse("hr:salary_structure_line_add", args=[structure.pk]), {
            "component": SalaryComponent.objects.get(code="HOUSE").pk, "amount_type": "fixed", "amount": "80",
            "currency": "USD", "effective_from": "2026-01-01", "sequence": 10, "active": "on",
        })
        self.assertEqual(structure.lines.get().amount, Decimal("80"))
        contract = EmploymentContract.objects.create(
            employee=self.employee, contract_number="CON-D", start_date=date(2025, 1, 1), base_salary=Decimal("500"),
        )
        response = self.client.post(reverse("hr:contract_edit", args=[contract.pk]), {
            "contract_number": "CON-D", "contract_type": "permanent", "status": "active", "start_date": "2025-01-01",
            "pay_frequency": "monthly", "base_salary": "500", "currency": "USD", "salary_structure": structure.pk,
        })
        self.assertRedirects(response, reverse("hr:contract_list"))
        contract.refresh_from_db()
        self.assertEqual((contract.status, contract.salary_structure, contract.employee), ("active", structure, self.employee))

    def _leave(self, **values):
        leave_type, _ = LeaveType.objects.get_or_create(school=self.school, code="ANN", defaults={"name": "Annual"})
        data = {
            "employee": self.employee, "leave_type": leave_type, "start_date": date(2026, 4, 6),
            "end_date": date(2026, 4, 7), "requested_days": Decimal("2"),
        }
        data.update(values)
        return LeaveRequest.objects.create(**data)

    def test_leave_without_balance_is_refused_then_approved_and_cancelled(self):
        leave = self._leave()
        review = reverse("hr:leave_review", args=[leave.pk])
        response = self.client.post(review, {"decision": "approve"}, follow=True)
        self.assertContains(response, "Insufficient leave balance")
        self.client.post(reverse("hr:leave_balance_add"), {
            "employee": self.employee.pk, "leave_type": leave.leave_type_id, "entry_type": "opening",
            "entry_date": "2026-01-01", "days": "10",
        })
        self.client.post(review, {"decision": "approve"})
        leave.refresh_from_db()
        self.assertEqual(leave.status, "approved")
        balance = lambda: sum(entry.days for entry in LeaveBalanceEntry.objects.filter(employee=self.employee))
        self.assertEqual(balance(), Decimal("8"))
        self.assertTrue(WorkEntry.objects.filter(source="leave").exists())
        self.client.post(reverse("hr:leave_cancel", args=[leave.pk]))
        leave.refresh_from_db()
        self.assertEqual(leave.status, "cancelled")
        self.assertEqual(balance(), Decimal("10"))
        self.assertFalse(WorkEntry.objects.filter(source="leave").exists())

    def test_leave_dates_cannot_overlap_or_exceed_the_period(self):
        leave = self._leave()
        data = {"employee": self.employee.pk, "leave_type": leave.leave_type_id, "start_date": "2026-04-07", "end_date": "2026-04-08", "requested_days": "2"}
        self.assertContains(self.client.post(reverse("hr:leave_create"), data), "already has a leave request")
        data.update(start_date="2026-05-04", end_date="2026-05-05", requested_days="9")
        self.assertContains(self.client.post(reverse("hr:leave_create"), data), "cannot exceed")

    def test_worked_day_needs_hours_and_can_be_corrected(self):
        data = {"employee": self.employee.pk, "campus": self.campus.pk, "attendance_date": "2026-04-01", "status": "present", "hours_worked": "0"}
        url = reverse("hr:staff_attendance_create")
        self.assertContains(self.client.post(url, data), "Enter the hours worked")
        self.client.post(url, {**data, "check_in": "08:00", "check_out": "16:30"})
        entry = StaffAttendance.objects.get()
        self.assertEqual(entry.hours_worked, Decimal("8.50"))
        self.assertEqual(WorkEntry.objects.get().regular_hours, Decimal("8.50"))
        self.client.post(reverse("hr:staff_attendance_edit", args=[entry.pk]), {**data, "status": "absent"})
        entry.refresh_from_db()
        self.assertEqual(entry.status, "absent")
        self.assertFalse(WorkEntry.objects.exists())

    def test_daily_register_records_everyone_once(self):
        url = reverse("hr:staff_attendance_register")
        data = {"date": "2026-04-01", f"status_{self.employee.pk}": "present", f"hours_{self.employee.pk}": "8"}
        self.assertContains(self.client.get(url, {"date": "2026-04-01"}), "Tariro Moyo")
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.client.post(url, data)
        self.assertEqual(StaffAttendance.objects.count(), 1)
        self.assertEqual(WorkEntry.objects.get().paid_days, Decimal("1.00"))

    def test_staff_self_service_is_limited_to_the_signed_in_employee(self):
        self.membership.role = "teacher"
        self.membership.save(update_fields=["role"])
        other = Employee.objects.create(
            school=self.school, employee_number="EMP-OTHER", first_name="Other", last_name="Person", hire_date=date(2024, 1, 8),
        )
        theirs = self._leave(employee=other)
        self.client.post(reverse("hr:my_leave_request"), {
            "leave_type": theirs.leave_type_id, "start_date": "2026-06-01", "end_date": "2026-06-02",
            "requested_days": "2", "employee": other.pk,
        })
        mine = LeaveRequest.objects.exclude(pk=theirs.pk).get()
        self.assertEqual(mine.employee, self.employee)
        self.assertEqual(self.client.post(reverse("hr:my_leave_cancel", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("hr:my_leave_cancel", args=[mine.pk])).status_code, 302)
        self.assertEqual(self.client.get(reverse("hr:employee_list")).status_code, 403)
        mine.refresh_from_db()
        self.assertEqual(mine.status, "cancelled")


class PayrollCorrectionTests(PayrollRunWorkflowTests):
    """Payment, void and one-off rules that decide who is paid and how often."""

    def _approved_run(self):
        calculate_payroll_run(run=self.run, actor=self.user)
        mark_payroll_run_reviewed(run=self.run, actor=self.user)
        self.approver = get_user_model().objects.create_user(username="correction-approver")
        return approve_payroll_run(run=self.run, actor=self.approver)

    def test_approval_creates_one_payslip_for_an_employee_with_many_lines(self):
        run = self._approved_run()
        self.assertGreater(run.lines.filter(employee=self.employee).count(), 1)
        self.assertEqual(run.payslips.count(), 1)

    def test_changing_the_payment_method_does_not_pay_employees_twice(self):
        run = self._approved_run()
        bank = prepare_payroll_payment_batch(run=run, currency="USD", payment_method="bank", actor=self.user)
        cash = prepare_payroll_payment_batch(run=run, currency="USD", payment_method="cash", actor=self.user)
        self.assertEqual(cash.pk, bank.pk)
        self.assertEqual(cash.payment_method, "cash")
        self.assertEqual(cash.payments.count(), 1)
        mark_payroll_payment_paid(payment=cash.payments.get(), reference="CASH-1", actor=self.user)
        with self.assertRaisesMessage(ValidationError, "already being paid"):
            prepare_payroll_payment_batch(run=run, currency="USD", payment_method="bank", actor=self.user)

    def test_paid_payment_reference_cannot_be_reused_within_school(self):
        run = self._approved_run()
        batch = prepare_payroll_payment_batch(
            run=run, currency="USD", payment_method="bank", actor=self.user,
        )
        first_payment = batch.payments.get()
        second_employee = Employee.objects.create(
            school=self.school, employee_number="EMP-002",
            first_name="Nyasha", last_name="Dube", hire_date=date(2024, 2, 1),
            primary_campus=self.campus,
        )
        second_payment = PayrollPayment.objects.create(
            batch=batch, employee=second_employee,
            amount=Decimal("250.00"), currency="USD",
        )
        mark_payroll_payment_paid(
            payment=first_payment, reference=" BANK-REF-2026-001 ", actor=self.user,
        )
        with self.assertRaisesMessage(ValidationError, "already been used"):
            mark_payroll_payment_paid(
                payment=second_payment, reference="bank-ref-2026-001", actor=self.user,
            )
        second_payment.refresh_from_db()
        self.assertEqual(second_payment.status, "pending")
        self.assertEqual(second_payment.payment_reference, "")

    def test_second_run_for_a_period_is_refused_until_the_first_is_voided(self):
        from .payroll_services import void_payroll_run
        run = self._approved_run()
        second = PayrollRun.objects.create(school=self.school, period=self.period, run_number="PAY-2026-02-B")
        with self.assertRaisesMessage(ValidationError, "already approved for this period"):
            calculate_payroll_run(run=second, actor=self.user)
        with self.assertRaisesMessage(ValidationError, "reason"):
            void_payroll_run(run=run, actor=self.approver, reason="")
        void_payroll_run(run=run, actor=self.approver, reason="Wrong allowance")
        with self.assertRaises(ValidationError):
            prepare_payroll_payment_batch(run=run, currency="USD", actor=self.user)
        calculate_payroll_run(run=second, actor=self.user)
        second.refresh_from_db()
        self.assertEqual(second.status, "calculated")

    def test_paid_run_cannot_be_voided(self):
        from .payroll_services import void_payroll_run
        run = self._approved_run()
        batch = prepare_payroll_payment_batch(run=run, currency="USD", actor=self.user)
        mark_payroll_payment_paid(payment=batch.payments.get(), reference="BANK-1", actor=self.user)
        with self.assertRaisesMessage(ValidationError, "already been paid"):
            void_payroll_run(run=run, actor=self.approver, reason="Too late")

    def test_one_off_amount_is_paid_in_one_period_only(self):
        EmployeePayItem.objects.create(
            employee=self.employee, component=self.component, amount=Decimal("50"), currency="USD",
            start_date=date(2026, 2, 10), is_recurring=False, reference="ADJ-1",
        )
        run = self._approved_run()
        self.assertTrue(run.lines.filter(source="employee_pay_item").exists())
        codes = [line["source"] for line in build_employee_pay_lines(contract=self.contract, on_date=date(2026, 3, 31))]
        self.assertNotIn("employee_pay_item", codes)

    def test_employee_without_earnings_does_not_stop_payroll(self):
        absent = Employee.objects.create(
            school=self.school, employee_number="EMP-ABSENT", first_name="No", last_name="Pay", hire_date=date(2024, 1, 8),
        )
        EmploymentContract.objects.create(
            employee=absent, contract_number="CON-ABSENT", status="active", start_date=date(2024, 1, 8),
            base_salary=Decimal("500"), salary_structure=self.structure,
        )
        record_staff_attendance(
            employee=absent, attendance_date=date(2026, 2, 2), status="absent", recorded_by=self.user,
        )
        result = calculate_payroll_run(run=self.run, actor=self.user)
        self.assertEqual(result["unpaid_employees"], ["EMP-ABSENT"])
        self.assertEqual(result["employee_count"], 1)


class HRDashboardSetupChecklistTests(HRFoundationTests):
    def test_dashboard_shows_actionable_payroll_setup_checklist(self):
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)

        response = self.client.get(reverse("hr:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["setup_check_count"], 9)
        self.assertIn("Approved statutory schedules", [
            item["label"] for item in response.context["setup_checks"]
        ])
        self.assertContains(response, "Complete these school settings before processing real payroll.")
        self.assertContains(response, reverse("hr:statutory_rule_list"))
