"""Who may mark which register, and for which day."""
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from academics.models import AcademicYear, ClassSection
from core.models import ModuleDefinition, SchoolModule
from results.test_results_access import ResultsAccessTestCase
from .models import AttendanceSession


class RegisterRuleTests(ResultsAccessTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        SchoolModule.objects.update_or_create(
            school=cls.school, module=ModuleDefinition.objects.get(key="attendance"),
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        cls.today = timezone.localdate()

    def _mark(self, section, students, day=None):
        url = reverse("attendance:mark", args=[section.pk])
        if day:
            url += f"?date={day}"
        return self.client.post(
            url, {f"status_{s.pk}": "present" for s in students},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

    def test_class_teacher_without_a_subject_can_mark_their_own_class(self):
        self.class_b.class_teacher = self.teacher_membership
        self.class_b.save()
        self.client.force_login(self.teacher)
        self.assertEqual(self._mark(self.class_b, [self.student_b]).status_code, 200)
        self.assertTrue(AttendanceSession.objects.filter(class_section=self.class_b, date=self.today).exists())

    def test_teacher_cannot_mark_an_unrelated_class(self):
        self.client.force_login(self.teacher)
        self.assertGreaterEqual(self._mark(self.class_b, [self.student_b]).status_code, 400)
        self.assertFalse(AttendanceSession.objects.exists())

    def test_future_registers_are_refused(self):
        self.client.force_login(self.admin)
        response = self._mark(self.class_a, [self.student_a, self.student_a2], self.today + timedelta(days=1))
        self.assertGreaterEqual(response.status_code, 400)
        self.assertFalse(AttendanceSession.objects.exists())

    def test_empty_class_cannot_be_finalised(self):
        empty = ClassSection.objects.create(
            school=self.school, class_level=self.class_a.class_level, section_name="Z",
            academic_year=self.year, campus=self.campus,
        )
        self.client.force_login(self.admin)
        self.assertGreaterEqual(self._mark(empty, []).status_code, 400)
        self.assertFalse(AttendanceSession.objects.exists())

    def test_home_lists_only_classes_of_the_current_year(self):
        old_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2025", education_stage="primary",
            start_date=date(2025, 1, 1), end_date=date(2025, 12, 31),
        )
        old = ClassSection.objects.create(
            school=self.school, class_level=self.class_a.class_level, section_name="Old",
            academic_year=old_year, campus=self.campus,
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("attendance:home"))
        self.assertContains(response, reverse("attendance:mark", args=[self.class_a.pk]))
        self.assertNotContains(response, reverse("attendance:mark", args=[old.pk]))
