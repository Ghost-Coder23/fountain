from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from schools.models import School, SchoolUser
from hr.models import (
    Department, Employee, EmploymentContract, EmployeePayrollProfile,
    SalaryComponent, SalaryStructure, SalaryStructureLine,
    StatutoryRuleSet, StatutoryRuleItem, PayrollPeriod, PayrollRun,
    StaffAttendance, WorkEntry,
)


class Command(BaseCommand):
    help = (
        "Create clearly synthetic HR/payroll test records for an isolated demo school. "
        "Never creates real statutory rates."
    )

    def add_arguments(self, parser):
        parser.add_argument("--school-subdomain", required=False)
        parser.add_argument("--allow-test-school", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        subdomain = options.get("school_subdomain")
        if subdomain:
            school = School.objects.filter(subdomain=subdomain).first()
        else:
            demo_schools = School.objects.filter(is_demo=True).order_by("id")
            if demo_schools.count() != 1:
                raise CommandError("Specify --school-subdomain when there is not exactly one demo school.")
            school = demo_schools.first()
        if school is None:
            raise CommandError("School not found.")
        if not getattr(school, "is_demo", False) and not options.get("allow_test_school"):
            raise CommandError(
                "Refusing to seed payroll test data: the selected school is not marked as a demo school. "
                "Use --allow-test-school only in an isolated test environment."
            )
        admin_membership = SchoolUser.objects.filter(
            school=school, is_active=True, role__in=("admin", "headmaster"),
        ).select_related("user").first()
        if admin_membership is None:
            raise CommandError("The demo school needs an active admin or headmaster account first.")
        actor = admin_membership.user
        campus = school.campuses.filter(is_active=True).order_by("id").first()
        if campus is None:
            raise CommandError("The demo school needs an active campus.")

        today = date.today()
        period_start = today.replace(day=1)
        period_end = today.replace(day=monthrange(today.year, today.month)[1])
        period_name = f"DEMO Payroll {today:%Y-%m}"
        period, _ = PayrollPeriod.objects.get_or_create(
            school=school, name=period_name,
            defaults={
                "start_date": period_start,
                "end_date": period_end,
                "payment_date": period_end,
                "scheduled_working_days": Decimal("1.00"),
                "standard_hours_per_day": Decimal("8.00"),
            },
        )
        if period.status == "closed":
            raise CommandError("The current demo payroll period is closed; use a fresh demo school.")

        department, _ = Department.objects.get_or_create(
            school=school, code="DEMO-HR", defaults={
                "name": "Demo Human Resources", "campus": campus,
            },
        )

        demo_specs = (
            {
                "suffix": "USD", "currency": "USD", "salary": Decimal("1200.00"),
                "allowance": Decimal("100.00"), "employee_number": "DEMO-USD",
            },
            {
                "suffix": "ZWG", "currency": "ZWG", "salary": Decimal("600000.00"),
                "allowance": Decimal("25000.00"), "employee_number": "DEMO-ZWG",
            },
        )
        employees = []
        for spec in demo_specs:
            employee, _ = Employee.objects.get_or_create(
                school=school, employee_number=spec["employee_number"],
                defaults={
                    "first_name": "Demo", "last_name": f"Employee {spec['suffix']}",
                    "hire_date": date(today.year - 2, 1, 1),
                    "date_of_birth": date(1985, 6, 15),
                    "primary_campus": campus, "department": department,
                    "created_by": actor,
                },
            )
            component, _ = SalaryComponent.objects.get_or_create(
                school=school, code=f"DEMO-HOUSING-{spec['suffix']}",
                defaults={
                    "name": f"Demo housing allowance ({spec['currency']})",
                    "category": "earning", "taxable": True, "pensionable": False,
                    "description": "Synthetic test allowance; not a recommended pay scale.",
                },
            )
            structure, _ = SalaryStructure.objects.get_or_create(
                school=school, code=f"DEMO-MONTHLY-{spec['suffix']}",
                defaults={"name": f"Demo monthly {spec['currency']}"},
            )
            SalaryStructureLine.objects.get_or_create(
                structure=structure, component=component,
                effective_from=date(today.year, 1, 1),
                defaults={
                    "amount_type": "fixed", "amount": spec["allowance"],
                    "currency": spec["currency"], "active": True,
                },
            )
            EmploymentContract.objects.get_or_create(
                employee=employee, contract_number=f"DEMO-CON-{spec['suffix']}",
                defaults={
                    "contract_type": "permanent", "status": "active",
                    "start_date": date(today.year - 2, 1, 1),
                    "pay_frequency": "monthly", "base_salary": spec["salary"],
                    "currency": spec["currency"], "salary_structure": structure,
                    "nec_classification": "DEMO-EDUCATION",
                    "nec_grade": "TEST",
                    "created_by": actor,
                    "notes": "Synthetic demo contract. Not a real employment agreement.",
                },
            )
            EmployeePayrollProfile.objects.get_or_create(
                employee=employee,
                defaults={"apwcs_category": "DEMO-EDUCATION"},
            )
            attendance, _ = StaffAttendance.objects.get_or_create(
                employee=employee, attendance_date=today,
                defaults={
                    "campus": campus, "status": "present", "hours_worked": Decimal("8.00"),
                    "recorded_by": actor, "notes": "Synthetic payroll demo attendance.",
                },
            )
            WorkEntry.objects.get_or_create(
                employee=employee, work_date=today, source="attendance",
                reference=f"DEMO-ATT-{attendance.pk}",
                defaults={
                    "regular_hours": Decimal("8.00"), "paid_days": Decimal("1.00"),
                    "approved": True, "created_by": actor,
                },
            )
            employees.append(employee)
        self._ensure_demo_rules(school, actor, today)

        run, created = PayrollRun.objects.get_or_create(
            school=school, run_number=f"DEMO-PAY-{today:%Y%m}",
            defaults={
                "period": period,
                "notes": (
                    "SYNTHETIC TEST RUN ONLY. The approved rules attached to this run are "
                    "invented demo percentages, not Zimbabwe statutory rates."
                ),
            },
        )
        if not created and run.status not in ("draft", "calculated"):
            raise CommandError("The demo payroll run has already progressed beyond calculation; use a fresh demo school.")

        self.stdout.write(self.style.SUCCESS(
            f"Demo HR/payroll records ready for {school.name}: "
            f"{len(employees)} employees (USD and ZWG), 1 payroll period, run {run.run_number}."
        ))
        self.stdout.write("Open HR & Payroll → Payroll runs → " + run.run_number + ".")
        self.stdout.write(self.style.WARNING(
            "TEST DATA ONLY: PAYE 10%, AIDS Levy 3%, NSSA 4.5%, NEC 2%, APWCS 1%. "
            "These are synthetic values for exercising screens and workflows, not current legal rates."
        ))

    def _ensure_demo_rules(self, school, actor, effective_date):
        currencies = ("USD", "ZWG")
        definitions = []
        for currency in currencies:
            definitions.extend([
                ("zimra", "PAYE", currency, [{
                    "code": f"DEMO-PAYE-{currency}", "label": "Synthetic demo PAYE band",
                    "rule_type": "tax_band", "currency": currency,
                    "threshold_from": Decimal("0.00"), "rate_percent": Decimal("10.00"),
                }]),
                ("zimra", "AIDS_LEVY", currency, [{
                    "code": f"DEMO-AIDS-{currency}", "label": "Synthetic demo AIDS levy",
                    "rule_type": "levy", "currency": currency,
                    "rate_percent": Decimal("3.00"),
                }]),
            ])
        for authority, code, scope in (
            ("nssa", "PENSION", "BOTH"),
            ("nec", "LEVY", "BOTH"),
            ("apwcs", "APWCS", "BOTH"),
        ):
            items = []
            for currency in currencies:
                if code == "PENSION":
                    item = {
                        "code": f"DEMO-NSSA-{currency}", "label": "Synthetic demo pension",
                        "rule_type": "contribution", "currency": currency,
                        "employee_rate_percent": Decimal("4.50"),
                        "employer_rate_percent": Decimal("4.50"),
                        "ceiling_amount": Decimal("999999999.00"),
                    }
                elif code == "LEVY":
                    item = {
                        "code": f"DEMO-NEC-{currency}", "label": "Synthetic demo education levy",
                        "rule_type": "levy", "currency": currency,
                        "employee_rate_percent": Decimal("2.00"),
                        "employer_rate_percent": Decimal("2.00"),
                        "institution_classification": "DEMO-EDUCATION", "grade": "TEST",
                    }
                else:
                    item = {
                        "code": f"DEMO-APWCS-{currency}", "label": "Synthetic demo employer contribution",
                        "rule_type": "contribution", "currency": currency,
                        "employee_rate_percent": Decimal("0.00"),
                        "employer_rate_percent": Decimal("1.00"),
                        "institution_classification": "DEMO-EDUCATION",
                    }
                items.append(item)
            definitions.append((authority, code, scope, items))

        for authority, code, scope, items in definitions:
            version = f"DEMO-ONLY-{effective_date:%Y%m}-{scope}"
            rule_set, _ = StatutoryRuleSet.objects.get_or_create(
                school=school, authority=authority, code=code,
                version=version, currency_scope=scope,
                defaults={
                    "name": f"DEMO ONLY · {authority.upper()} {code}",
                    "effective_from": effective_date.replace(day=1),
                    "source_title": "Synthetic AcademiaLink test data — not an official source",
                    "source_reference": "DEMO-ONLY-NOT-STATUTORY",
                    "status": "draft",
                },
            )
            if rule_set.status == "approved":
                continue
            for item in items:
                StatutoryRuleItem.objects.get_or_create(
                    rule_set=rule_set, code=item["code"], currency=item["currency"],
                    institution_classification=item.get("institution_classification", ""),
                    grade=item.get("grade", ""),
                    defaults={**item, "notes": "Synthetic test-only value. Never use for real payroll."},
                )
            rule_set.status = "approved"
            rule_set.approved_by = actor
            rule_set.approved_at = timezone.now()
            rule_set.save(update_fields=["status", "approved_by", "approved_at"])
