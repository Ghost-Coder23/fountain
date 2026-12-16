"""School setup, guarded deletes, class teachers and end-of-year progression."""
from datetime import date

from django.urls import reverse

from results.models import StudentResult
from results.test_results_access import ResultsAccessTestCase
from schools.models import SchoolUser
from .models import (
    AcademicYear, ClassLevel, ClassSection, ClassSubjectOffering, Student, Subject,
    TeacherSubjectAssignment,
)


class AcademicSetupTests(ResultsAccessTestCase):
    def setUp(self):
        self.client.force_login(self.admin)

    def test_making_a_year_current_replaces_the_previous_one(self):
        self.client.post(reverse("academics:academic_year_add"), {
            "campus": self.campus.pk, "education_stage": "primary", "name": "2027",
            "start_date": "2027-01-10", "end_date": "2027-12-10", "is_current": "on",
        })
        self.assertEqual(
            [year.name for year in AcademicYear.objects.filter(school=self.school, is_current=True)], ["2027"],
        )

    def test_records_in_use_are_not_deleted(self):
        self._result(self.student_a, self.term2)
        for name, record in (
            ("class_section_delete", self.class_a), ("subject_delete", self.maths),
            ("class_level_delete", self.class_a.class_level), ("academic_year_delete", self.year),
        ):
            with self.subTest(name):
                response = self.client.post(reverse(f"academics:{name}", args=[record.pk]))
                self.assertEqual(response.status_code, 302)
                self.assertTrue(type(record).objects.filter(pk=record.pk).exists())
        self.assertEqual(StudentResult.objects.count(), 1)

    def test_unused_subject_can_be_deleted(self):
        spare = Subject.objects.create(school=self.school, name="Art", code="ART")
        self.client.post(reverse("academics:subject_delete", args=[spare.pk]))
        self.assertFalse(Subject.objects.filter(pk=spare.pk, is_deleted=False).exists())

    def test_subject_offering_can_be_added_to_a_class(self):
        self.client.post(reverse("academics:class_subject_offerings"), {
            "class_section": self.class_a.pk, "subject": self.maths.pk,
            "academic_year": self.year.pk, "is_compulsory": "on",
        })
        self.assertTrue(ClassSubjectOffering.objects.filter(class_section=self.class_a, subject=self.maths).exists())

    def test_teacher_assignment_delete_page_opens(self):
        assignment = TeacherSubjectAssignment.objects.get()
        url = reverse("academics:teacher_assignment_delete", args=[assignment.pk])
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_removing_a_teacher_closes_the_account_but_keeps_their_work(self):
        self._result(self.student_a, self.term2)
        self.client.post(reverse("academics:teacher_delete", args=[self.teacher_membership.pk]))
        self.assertFalse(SchoolUser.objects.get(pk=self.teacher_membership.pk).is_active)
        self.assertEqual(StudentResult.objects.count(), 1)

    def test_class_teacher_sees_their_class(self):
        self.class_b.class_teacher = self.teacher_membership
        self.class_b.save()
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("academics:student_list")), "B-1")


class ProgressionTests(ResultsAccessTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.next_year = AcademicYear.objects.create(
            school=cls.school, campus=cls.campus, name="2027", education_stage="primary",
            start_date=date(2027, 1, 10), end_date=date(2027, 12, 10),
        )
        level = ClassLevel.objects.create(school=cls.school, name="Grade 6", education_stage="primary", order=6)
        cls.next_class = ClassSection.objects.create(
            school=cls.school, class_level=level, section_name="A", academic_year=cls.next_year, campus=cls.campus,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def _move(self, destination, outcome="promoted"):
        return self.client.post(reverse("academics:student_progression"), {
            "source_class": self.class_a.pk, "destination_class": destination.pk,
            "students": [self.student_a.pk], "outcome": outcome,
        })

    def test_promotion_moves_the_student_and_keeps_the_history(self):
        self._move(self.next_class)
        self.student_a.refresh_from_db()
        self.assertEqual(self.student_a.current_class, self.next_class)
        history = self.client.get(reverse("academics:student_academic_history", args=[self.student_a.pk]))
        self.assertContains(history, "2026")

    def test_students_cannot_move_within_the_same_year_or_repeat_into_another_level(self):
        self._move(self.class_b)
        self._move(self.next_class, outcome="repeated")
        self.assertEqual(Student.objects.get(pk=self.student_a.pk).current_class, self.class_a)

    def test_proceed_page_follows_the_same_rules(self):
        url = reverse("results:student_proceed")
        data = {"source_class": self.class_a.pk, "student_ids": [self.student_a.pk], "action": "proceed"}
        self.client.post(url, {**data, "target_class": self.class_b.pk})
        self.assertEqual(Student.objects.get(pk=self.student_a.pk).current_class, self.class_a)
        self.client.post(url, {**data, "target_class": self.next_class.pk})
        self.assertEqual(Student.objects.get(pk=self.student_a.pk).current_class, self.next_class)
