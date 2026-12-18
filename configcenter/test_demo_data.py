from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import Student
from configcenter.models import DemoDataBatch
from schools.models import School, SchoolUser
from timetable.models import Timetable, TimetableEntry
from hr.models import Employee
from fees.models import FeeInvoice


class DemoDataManagerTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Demo Test School", subdomain="demo-test",
            email="demo@example.test", status="active",
        )
        self.admin = get_user_model().objects.create_user(username="demo-admin", password="test")
        SchoolUser.objects.create(school=self.school, user=self.admin, role="admin")
        self.client.force_login(self.admin)

    def test_manager_page_is_available_to_school_admin(self):
        response = self.client.get(reverse("configcenter:demo_data"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Demo Data Manager")
        self.assertContains(response, "never creates a timetable")

    def test_loader_is_idempotent_and_does_not_generate_timetable(self):
        from configcenter.demo_data import load_demo_data
        first, created = load_demo_data(school=self.school, actor=self.admin, size="small")
        second, created_again = load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            Student.objects.filter(
                school=self.school,
                admission_number__startswith=f"DEMO-{self.school.pk}-",
            ).count(),
            8,
        )
        self.assertFalse(Timetable.objects.filter(school=self.school).exists())
        self.assertFalse(TimetableEntry.objects.filter(school=self.school).exists())
        self.assertTrue(Employee.objects.filter(school=self.school, employee_number__startswith="DEMO-EMP-").exists())
        self.assertFalse(FeeInvoice.objects.filter(school=self.school).exists())

    def test_clear_marks_batch_cleared_and_removes_tracked_demo_students(self):
        from configcenter.demo_data import clear_demo_data, load_demo_data
        batch, _ = load_demo_data(school=self.school, actor=self.admin, size="small")
        batch_id = batch.pk
        clear_demo_data(batch=batch)
        self.assertEqual(
            Student.objects.filter(
                school=self.school,
                admission_number__startswith=f"DEMO-{self.school.pk}-",
            ).count(),
            0,
        )
        self.assertEqual(DemoDataBatch.objects.get(pk=batch_id).status, "cleared")

    def test_teacher_cannot_load_demo_data(self):
        teacher = get_user_model().objects.create_user(username="demo-teacher", password="test")
        SchoolUser.objects.create(school=self.school, user=teacher, role="teacher")
        self.client.force_login(teacher)
        response = self.client.post(
            reverse("configcenter:demo_data"),
            {"action": "load", "size": "small"},
        )
        self.assertEqual(response.status_code, 403)
