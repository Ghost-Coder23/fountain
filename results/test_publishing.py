"""Returning, ranking, publishing and locking marks."""
from django.contrib.messages import get_messages
from django.urls import reverse

from academics.models import Student
from .models import AssessmentComponent, GradeScale, StudentResult, Term, TermSummary
from .test_results_access import ResultsAccessTestCase


class PublishingWorkflowTests(ResultsAccessTestCase):
    def _approve(self):
        self.client.force_login(self.admin)
        return self.client.post(reverse("results:approve_all"))

    def test_grades_and_positions_after_approval(self):
        third, _ = self._student("A-3", self.class_a)
        GradeScale.objects.create(
            school=self.school, education_stage="primary", grade="TOP",
            min_score=80, max_score=100, description="Top",
        )
        GradeScale.objects.create(
            school=self.school, education_stage="primary", grade="LOW",
            min_score=0, max_score="79.99", description="Low",
        )
        self.client.force_login(self.teacher)
        self._submit(self.class_a, self.maths, {
            self.student_a: (90, 90), self.student_a2: (90, 90), third: (40, 40),
        })
        self._approve()
        results = {r.student_id: r for r in StudentResult.objects.all()}
        self.assertEqual(results[self.student_a.pk].grade, "TOP")
        self.assertEqual(results[third.pk].grade, "LOW")
        # Equal scores share a place and the next place is skipped.
        self.assertEqual(
            [results[s.pk].position for s in (self.student_a, self.student_a2, third)], [1, 1, 3],
        )
        self.assertEqual(TermSummary.objects.get(student=third, term=self.term2).class_position, 3)

    def test_returned_marks_go_back_to_the_teacher_as_a_draft(self):
        self.client.force_login(self.teacher)
        self._submit(self.class_a, self.maths, {self.student_a: (50, 50), self.student_a2: ("", "")})
        result = StudentResult.objects.get()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("results:pending_approvals"),
            {"action": "return", "result_ids": [result.pk], "reason": "Check the exam mark"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        result.refresh_from_db()
        self.assertEqual(result.status, "draft")
        self.client.force_login(self.teacher)
        self._submit(self.class_a, self.maths, {self.student_a: (70, 70), self.student_a2: ("", "")})
        result.refresh_from_db()
        self.assertEqual((result.status, float(result.total_score)), ("submitted", 70.0))

    def test_class_results_page_shows_positions_and_locks_marks(self):
        self._result(self.student_a, self.term2, score=80)
        self._result(self.student_a2, self.term2, score=60)
        url = reverse("results:class_results")
        params = {"class": self.class_a.pk, "term": self.term2.pk}
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url, params), "A-1")
        self.client.post(url, {**params, "action": "lock"})
        self.assertEqual(set(StudentResult.objects.values_list("status", flat=True)), {"locked"})
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get(url, params).status_code, 403)

    def test_teacher_cannot_lock_marks_or_change_comments(self):
        self._result(self.student_a, self.term2)
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("results:class_results"), {
            "class": self.class_a.pk, "term": self.term2.pk, "action": "lock",
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(StudentResult.objects.get().status, "approved")


class ResultsSetupTests(ResultsAccessTestCase):
    def setUp(self):
        self.client.force_login(self.admin)

    def test_making_a_term_current_replaces_the_previous_one(self):
        self.client.post(reverse("results:term_add"), {
            "academic_year": self.year.pk, "term_number": 3, "name": "Term 3",
            "start_date": "2026-09-01", "end_date": "2026-12-01", "is_current": "on",
        })
        current = Term.objects.filter(academic_year=self.year, is_current=True)
        self.assertEqual([term.name for term in current], ["Term 3"])

    def test_duplicate_grade_is_reported_on_the_form(self):
        data = {"education_stage": "primary", "grade": "A", "min_score": 80, "max_score": 100, "description": "x"}
        url = reverse("results:grade_scale_add")
        self.assertEqual(self.client.post(url, data).status_code, 302)
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(GradeScale.objects.filter(school=self.school, grade="A").count(), 1)

    def test_component_with_marks_cannot_be_deleted(self):
        component = AssessmentComponent.objects.create(school=self.school, name="Test", weight=100, order=1)
        result = self._result(self.student_a, self.term2)
        result.components.create(component=component, score=50)
        response = self.client.post(reverse("results:assessment_component_delete", args=[component.pk]))
        self.assertTrue(AssessmentComponent.objects.filter(pk=component.pk).exists())
        self.assertIn("cannot be deleted", " ".join(str(m) for m in get_messages(response.wsgi_request)))
