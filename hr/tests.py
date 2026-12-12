from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from schools.models import Campus, School, SchoolUser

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

    def test_contract_accepts_usd_and_zig_and_validates_dates(self):
        usd = EmploymentContract.objects.create(
            employee=self.employee, contract_number="CON-001", contract_type="permanent",
            start_date=date(2024, 1, 8), base_salary=Decimal("650.00"), currency="USD",
            status="active", nec_classification="Independent B - Private Schools", nec_grade="B1",
        )
        zig = EmploymentContract.objects.create(
            employee=self.employee, contract_number="CON-002", contract_type="fixed_term",
            start_date=date(2025, 1, 1), end_date=date(2025, 12, 31),
            base_salary=Decimal("18000.00"), currency="ZWG",
        )
        self.assertEqual(usd.currency, "USD")
        self.assertEqual(zig.currency, "ZWG")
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
            start_date=date(2024, 1, 8),
        )
        self.assertTrue(assignment.is_active)
        other = School.objects.create(name="Third HR School", subdomain="third-hr-school", email="third@example.test", status="active")
        with self.assertRaises(ValidationError):
            EmployeeCampusAssignment.objects.create(
                employee=self.employee, campus=other.campuses.get(code="MAIN"),
                start_date=date(2024, 1, 8),
            )
