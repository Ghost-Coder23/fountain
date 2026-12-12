from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from hr.models import (
    Employee, EmployeePayItem, EmploymentContract, SalaryComponent,
    SalaryStructure, SalaryStructureLine, StatutoryRuleItem, StatutoryRuleSet,
    PayrollExchangeRate,
)
from hr.payroll_services import build_employee_pay_lines, effective_rule_set
from schools.models import School


class HRPayrollConfigurationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Payroll Configuration School", subdomain="payroll-config-school",
            email="payroll-config@example.test", status="active",
        )
        self.campus = self.school.campuses.get(code="MAIN")
        self.user = get_user_model().objects.create_user(username="payroll-config-admin")
        self.employee = Employee.objects.create(
            school=self.school, employee_number="PAY-EMP-01",
            first_name="Tariro", last_name="Moyo", hire_date=date(2024, 1, 1),
            primary_campus=self.campus,
        )
        self.structure = SalaryStructure.objects.create(
            school=self.school, code="MONTHLY", name="Monthly staff",
        )
        self.contract = EmploymentContract.objects.create(
            employee=self.employee, contract_number="PAY-CON-01",
            start_date=date(2024, 1, 1), status="active",
            base_salary=Decimal("1000.00"), currency="USD",
            salary_structure=self.structure,
        )

    def test_salary_preview_preserves_original_currency_amounts(self):
        housing = SalaryComponent.objects.create(
            school=self.school, code="HOUSE", name="Housing allowance",
            category="earning",
        )
        transport = SalaryComponent.objects.create(
            school=self.school, code="TRANSPORT", name="Transport allowance",
            category="earning",
        )
        SalaryStructureLine.objects.create(
            structure=self.structure, component=housing, amount_type="percent_basic",
            amount=Decimal("10"), currency="USD", effective_from=date(2025, 1, 1),
        )
        EmployeePayItem.objects.create(
            employee=self.employee, component=transport, amount=Decimal("5000"),
            currency="ZWG", start_date=date(2025, 1, 1),
        )
        lines = build_employee_pay_lines(contract=self.contract, on_date=date(2025, 2, 1))
        self.assertEqual([(line["amount"], line["currency"]) for line in lines], [
            (Decimal("1000.00"), "USD"),
            (Decimal("100.00"), "USD"),
            (Decimal("5000.00"), "ZWG"),
        ])

    def test_structure_cannot_use_another_school_component(self):
        other = School.objects.create(
            name="Foreign Payroll School", subdomain="foreign-payroll-school",
            email="foreign-payroll@example.test", status="active",
        )
        foreign_component = SalaryComponent.objects.create(
            school=other, code="FOREIGN", name="Foreign component", category="earning",
        )
        with self.assertRaises(ValidationError):
            SalaryStructureLine.objects.create(
                structure=self.structure, component=foreign_component,
                amount=Decimal("1"), effective_from=date(2025, 1, 1),
            )

    def test_approved_rule_set_is_effective_dated_and_immutable(self):
        rules = StatutoryRuleSet.objects.create(
            school=self.school, authority="nssa", code="PENSION",
            name="NSSA pension", version="2026-01", currency_scope="USD",
            effective_from=date(2026, 1, 1), source_title="Official NSSA source",
        )
        rules.status = "approved"
        rules.approved_by = self.user
        rules.approved_at = timezone.now()
        rules.save()
        self.assertEqual(effective_rule_set(
            school=self.school, authority="nssa", code="PENSION",
            currency_scope="USD", on_date=date(2026, 2, 1),
        ), rules)
        rules.name = "Changed rule"
        with self.assertRaises(ValidationError):
            rules.save()

    def test_minimum_wage_requires_education_classification_and_grade(self):
        rules = StatutoryRuleSet.objects.create(
            school=self.school, authority="nec", code="MINIMUM",
            name="Education minimum wage", version="draft-1",
            currency_scope="BOTH", effective_from=date(2026, 1, 1),
            source_title="Applicable NEC agreement",
        )
        with self.assertRaises(ValidationError):
            StatutoryRuleItem.objects.create(
                rule_set=rules, code="MIN", label="Minimum wage",
                rule_type="minimum_wage",
            )
        item = StatutoryRuleItem.objects.create(
            rule_set=rules, code="MIN-B1", label="Grade B1 minimum",
            rule_type="minimum_wage", institution_classification="Independent day urban",
            grade="B1", fixed_amount=Decimal("500"),
        )
        self.assertEqual(item.grade, "B1")

    def test_approved_exchange_rate_cannot_be_rewritten(self):
        rate = PayrollExchangeRate.objects.create(
            school=self.school, base_currency="USD", quote_currency="ZWG",
            effective_date=date(2026, 1, 1), rate=Decimal("25.00000000"),
            source="Approved central bank publication",
        )
        rate.status = "approved"
        rate.approved_by = self.user
        rate.approved_at = timezone.now()
        rate.save()
        rate.rate = Decimal("26.00000000")
        with self.assertRaises(ValidationError):
            rate.save()
