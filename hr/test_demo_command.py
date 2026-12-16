from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from schools.models import School, SchoolUser
from hr.models import Employee, PayrollRun
from hr.payroll_services import calculate_payroll_run, payroll_currency_summary


class HRPayrollDemoSeederTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Payroll Demo Test School",
            subdomain="payroll-demo-test",
            email="payroll-demo@example.test",
            status="active",
            is_demo=True,
        )
        self.user = get_user_model().objects.create_user(
            username="payroll-demo-admin", password="test-password",
        )
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True,
        )

    def test_demo_seeder_creates_a_calculable_usd_and_zig_run(self):
        call_command(
            "seed_hr_payroll_demo",
            school_subdomain=self.school.subdomain,
            stdout=StringIO(),
        )
        self.assertEqual(
            Employee.objects.filter(school=self.school, employee_number__startswith="DEMO-").count(),
            2,
        )
        run = PayrollRun.objects.get(school=self.school, run_number__startswith="DEMO-PAY-")
        result = calculate_payroll_run(run=run, actor=self.user)
        run.refresh_from_db()
        self.assertEqual(run.status, "calculated")
        self.assertEqual(result["employee_count"], 2)
        summary = payroll_currency_summary(run)
        self.assertIn("USD", summary)
        self.assertIn("ZWG", summary)
        self.assertGreater(summary["USD"]["gross_earnings"], 0)
        self.assertGreater(summary["ZWG"]["gross_earnings"], 0)
        self.assertTrue(
            run.lines.filter(source="statutory", source_reference__contains="DEMO-ONLY").exists()
            or run.lines.filter(source="statutory").exists()
        )

    def test_demo_seeder_refuses_a_non_demo_school(self):
        ordinary_school = School.objects.create(
            name="Ordinary Test School",
            subdomain="ordinary-payroll-test",
            email="ordinary-payroll@example.test",
            status="active",
            is_demo=False,
        )
        SchoolUser.objects.create(
            user=self.user, school=ordinary_school, role="admin", is_active=True,
        )
        with self.assertRaises(CommandError):
            call_command(
                "seed_hr_payroll_demo",
                school_subdomain=ordinary_school.subdomain,
                stdout=StringIO(),
            )
        self.assertFalse(Employee.objects.filter(school=ordinary_school).exists())
