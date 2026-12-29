"""End-to-end rules for entering, publishing and downloading results."""
import json
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import (
    AcademicYear, ClassLevel, ClassSection, ParentStudentLink, Student, Subject,
    TeacherSubjectAssignment,
)
from core.models import ModuleDefinition, SchoolModule
from schools.models import Campus, CampusUserAssignment, School, SchoolUser
from .models import AssessmentComponent, StudentResult, Term


class ResultsAccessTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(
            name="Results Rules School", subdomain="results-rules",
            email="results-rules@example.test", status="active",
        )
        cls.campus = Campus.objects.get(school=cls.school, code="MAIN")
        for key in ("students", "academics", "examinations", "reports"):
            SchoolModule.objects.update_or_create(
                school=cls.school, module=ModuleDefinition.objects.get(key=key),
                defaults={
                    "is_installed": True, "is_enabled": True,
                    "entitlement_status": "not_required", "allowed_roles": [],
                },
            )
        cls.year = AcademicYear.objects.create(
            school=cls.school, campus=cls.campus, name="2026", education_stage="primary",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True,
        )
        cls.term1 = Term.objects.create(
            academic_year=cls.year, term_number=1, name="Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        cls.term2 = Term.objects.create(
            academic_year=cls.year, term_number=2, name="Term 2",
            start_date=date(2026, 5, 1), end_date=date(2026, 8, 31), is_current=True,
        )
        level = ClassLevel.objects.create(
            school=cls.school, name="Grade 5", education_stage="primary",
        )
        cls.class_a, cls.class_b = (
            ClassSection.objects.create(
                school=cls.school, class_level=level, section_name=name,
                academic_year=cls.year, campus=cls.campus,
            ) for name in "AB"
        )
        cls.maths = Subject.objects.create(school=cls.school, name="Mathematics", code="MATH")
        cls.shona = Subject.objects.create(school=cls.school, name="Shona", code="SHO")

        cls.admin, _ = cls._person("rules-admin", "admin")
        cls.teacher, cls.teacher_membership = cls._person("rules-teacher", "teacher")
        CampusUserAssignment.objects.create(
            school_user=cls.teacher_membership, campus=cls.campus, role="teacher",
        )
        TeacherSubjectAssignment.objects.create(
            school=cls.school, teacher=cls.teacher_membership, subject=cls.maths,
            class_section=cls.class_a, academic_year=cls.year,
        )
        cls.student_a, cls.student_a_user = cls._student("A-1", cls.class_a)
        cls.student_a2, _ = cls._student("A-2", cls.class_a)
        cls.student_b, cls.student_b_user = cls._student("B-1", cls.class_b)
        cls.parent, parent_membership = cls._person("rules-parent", "parent")
        ParentStudentLink.objects.create(
            school=cls.school, parent=parent_membership, student=cls.student_a,
        )

    @classmethod
    def _person(cls, username, role):
        user = get_user_model().objects.create_user(
            username=username, email=f"{username}@example.test",
            first_name=username, last_name="Person",
        )
        return user, SchoolUser.objects.create(
            user=user, school=cls.school, role=role, is_active=True,
        )

    @classmethod
    def _student(cls, number, section):
        user, membership = cls._person(f"learner-{number}", "student")
        return Student.objects.create(
            user=user, school=cls.school, school_user=membership, admission_number=number,
            gender="F", address="Harare", current_class=section,
        ), user

    def _result(self, student, term, *, status="approved", subject=None, score=60):
        return StudentResult.objects.create(
            student=student, subject=subject or self.maths, term=term,
            class_section=student.current_class, continuous_assessment=score,
            exam_score=score, total_score=score, grade="C", status=status,
        )

    def _submit(self, section, subject, marks, *, requested_with="XMLHttpRequest"):
        data = {"class": section.pk, "subject": subject.pk, "term": self.term2.pk}
        for student, (ca, exam) in marks.items():
            data[f"ca_{student.pk}"] = ca
            data[f"exam_{student.pk}"] = exam
        headers = {"HTTP_X_REQUESTED_WITH": requested_with} if requested_with else {}
        return self.client.post(reverse("results:result_entry"), data, **headers)


class TeacherMarksAssignmentTests(ResultsAccessTestCase):
    def setUp(self):
        self.client.force_login(self.teacher)

    def test_teacher_can_submit_marks_for_an_assigned_class_and_subject(self):
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("70", "80"), self.student_a2: ("50", "60"),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StudentResult.objects.filter(term=self.term2).count(), 2)

    def test_teacher_cannot_change_marks_in_another_class(self):
        existing = self._result(self.student_b, self.term2)
        response = self._submit(self.class_b, self.maths, {self.student_b: ("99", "99")})
        self.assertEqual(response.status_code, 403)
        existing.refresh_from_db()
        self.assertEqual((existing.exam_score, existing.status), (60, "approved"))

    def test_teacher_cannot_enter_an_unassigned_subject_in_their_own_class(self):
        response = self._submit(self.class_a, self.shona, {
            self.student_a: ("70", "80"), self.student_a2: ("50", "60"),
        }, requested_with=None)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(StudentResult.objects.exists())

    def test_removed_assignment_stops_marks_entry(self):
        TeacherSubjectAssignment.objects.update(is_deleted=True)
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("70", "80"), self.student_a2: ("50", "60"),
        })
        self.assertEqual(response.status_code, 403)

    def test_entry_page_lists_only_assigned_classes_and_subjects(self):
        response = self.client.get(reverse("results:result_entry"))
        self.assertEqual(list(response.context["classes"]), [self.class_a])
        self.assertEqual(list(response.context["subjects"]), [self.maths])

    def test_unassigned_selection_shows_a_message_instead_of_students(self):
        response = self.client.get(reverse("results:result_entry"), {
            "class": self.class_b.pk, "subject": self.maths.pk, "term": self.term2.pk,
        })
        self.assertContains(response, "classes and subjects assigned to you")
        self.assertEqual(response.context["result_rows"], [])

    def test_administrator_is_not_limited_by_teaching_assignments(self):
        self.client.force_login(self.admin)
        response = self._submit(self.class_b, self.shona, {self.student_b: ("70", "80")})
        self.assertEqual(response.status_code, 200)

    def test_offline_sync_api_cannot_write_marks(self):
        existing = self._result(self.student_a, self.term2, status="submitted")
        response = self.client.post("/api/sync/", json.dumps({"operations": [{
            "model": "student_result", "type": "update",
            "data": {"id": str(existing.pk), "exam_score": 99, "status": "approved"},
        }]}), content_type="application/json")
        self.assertEqual(response.json()["results"][0]["status"], "error")
        existing.refresh_from_db()
        self.assertEqual((existing.exam_score, existing.status), (60, "submitted"))


class BlankMarksTests(ResultsAccessTestCase):
    def setUp(self):
        self.client.force_login(self.teacher)

    def test_blank_student_is_left_unmarked_and_others_are_saved(self):
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("70", "80"), self.student_a2: ("", ""),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("1 student without marks", response.json()["message"])
        self.assertTrue(StudentResult.objects.filter(student=self.student_a).exists())
        self.assertFalse(StudentResult.objects.filter(student=self.student_a2).exists())

    def test_explicit_zero_is_saved_as_zero(self):
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("0", "0"), self.student_a2: ("", ""),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StudentResult.objects.get(student=self.student_a).total_score, 0)

    def test_half_completed_row_is_rejected_without_saving_anything(self):
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("70", "80"), self.student_a2: ("55", ""),
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("Enter every mark", response.json()["message"])
        self.assertFalse(StudentResult.objects.exists())

    def test_saved_marks_cannot_be_blanked(self):
        existing = self._result(self.student_a, self.term2)
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("", ""), self.student_a2: ("50", "60"),
        })
        self.assertEqual(response.status_code, 400)
        existing.refresh_from_db()
        self.assertEqual((existing.exam_score, existing.status), (60, "approved"))

    def test_submitting_no_marks_at_all_is_rejected(self):
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("", ""), self.student_a2: ("", ""),
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("at least one student", response.json()["message"])

    def test_replayed_offline_marks_get_an_error_status_when_rejected(self):
        # sync.js drops the queued marks on any successful or redirected response.
        response = self._submit(self.class_a, self.maths, {
            self.student_a: ("70", ""), self.student_a2: ("50", "60"),
        }, requested_with="OfflineSync")
        self.assertEqual(response.status_code, 400)

    def test_blank_component_marks_are_not_saved(self):
        self.school.grading_system = "multiple_components"
        self.school.save(update_fields=["grading_system"])
        components = [
            AssessmentComponent.objects.create(
                school=self.school, subject=self.maths, name=name, weight=weight, order=order,
            ) for order, (name, weight) in enumerate([("Coursework", 40), ("Exam", 60)])
        ]
        data = {"class": self.class_a.pk, "subject": self.maths.pk, "term": self.term2.pk}
        for component in components:
            data[f"component_{self.student_a.pk}_{component.pk}"] = "70"
            data[f"component_{self.student_a2.pk}_{component.pk}"] = ""
        response = self.client.post(
            reverse("results:result_entry"), data, HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(StudentResult.objects.values_list("student", flat=True)), [self.student_a.pk]
        )

    def test_unmarked_students_show_empty_inputs(self):
        response = self.client.get(reverse("results:result_entry"), {
            "class": self.class_a.pk, "subject": self.maths.pk, "term": self.term2.pk,
        })
        self.assertContains(response, f'name="ca_{self.student_a.pk}"')
        self.assertNotContains(response, 'value="0"')


class PublishedResultsTests(ResultsAccessTestCase):
    def _page(self, student):
        return self.client.get(reverse("results:student_results", args=[student.pk]))

    def test_earlier_terms_stay_visible_after_a_new_term_starts(self):
        self._result(self.student_a, self.term1, score=61.5)
        self.client.force_login(self.parent)
        response = self._page(self.student_a)
        self.assertContains(response, "Term 1 Results")
        self.assertContains(response, "61.5")
        self.assertContains(response, "Term 2 results have not been published yet")

    def test_terms_are_newest_first_and_exclude_unapproved_marks(self):
        self._result(self.student_a, self.term1)
        self._result(self.student_a, self.term2)
        self._result(self.student_a, self.term2, status="submitted", subject=self.shona)
        self.client.force_login(self.student_a_user)
        terms = self._page(self.student_a).context["result_terms"]
        self.assertEqual([item["term"] for item in terms], [self.term2, self.term1])
        self.assertEqual([item["is_current"] for item in terms], [True, False])
        self.assertEqual([r.subject for r in terms[0]["results"]], [self.maths])

    def test_downloads_are_hidden_from_staff_without_report_access(self):
        self._result(self.student_b, self.term1)
        self.client.force_login(self.teacher)
        response = self._page(self.student_b)
        self.assertContains(response, "Term 1 Results")
        self.assertNotContains(response, "PDF Report")


class ReportCardDownloadTests(ResultsAccessTestCase):
    def _statuses(self, user, student):
        self.client.force_login(user)
        return [
            self.client.get(reverse(name, args=[student.pk, self.term1.pk])).status_code
            for name in ("reports:generate", "reports:export_student_excel")
        ]

    def setUp(self):
        self._result(self.student_a, self.term1)
        self._result(self.student_b, self.term1)

    def test_linked_people_can_download_the_report_card(self):
        for user in (self.parent, self.student_a_user, self.teacher, self.admin):
            with self.subTest(user=user.username):
                self.assertEqual(self._statuses(user, self.student_a), [200, 200])
                response = self.client.get(
                    reverse("results:student_results", args=[self.student_a.pk])
                )
                self.assertContains(response, "PDF Report")

    def test_unlinked_people_cannot_download_the_report_card(self):
        for user in (self.parent, self.student_a_user, self.teacher):
            with self.subTest(user=user.username):
                self.assertEqual(self._statuses(user, self.student_b), [403, 403])

    def test_report_cards_close_when_examinations_is_turned_off(self):
        SchoolModule.objects.filter(module__key="examinations").update(is_enabled=False)
        self.assertEqual(self._statuses(self.parent, self.student_a), [403, 403])

    def test_parents_still_cannot_open_the_reports_app(self):
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(reverse("reports:dashboard")).status_code, 403)

    def test_other_report_exports_stay_closed_to_parents_and_students(self):
        for user in (self.parent, self.student_a_user):
            self.client.force_login(user)
            for name in ("reports:generate_class", "reports:export_class_excel"):
                with self.subTest(user=user.username, route=name):
                    response = self.client.get(
                        reverse(name, args=[self.class_a.pk, self.term1.pk])
                    )
                    self.assertEqual(response.status_code, 403)


class PersonalResultsPortalAccessTests(ResultsAccessTestCase):
    def test_parent_can_open_results_for_an_explicitly_linked_child(self):
        self.client.force_login(self.parent)
        response = self.client.get(
            reverse("results:student_results", args=[self.student_a.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_portal_user"])

    def test_parent_cannot_open_results_for_an_unlinked_child(self):
        self.client.force_login(self.parent)
        response = self.client.get(
            reverse("results:student_results", args=[self.student_b.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_student_can_open_only_their_own_results_page(self):
        self.client.force_login(self.student_a_user)
        own_response = self.client.get(
            reverse("results:student_results", args=[self.student_a.pk])
        )
        other_response = self.client.get(
            reverse("results:student_results", args=[self.student_b.pk])
        )
        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(other_response.status_code, 404)
        self.assertTrue(own_response.context["is_portal_user"])
