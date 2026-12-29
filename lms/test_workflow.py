"""Course, lesson, assignment and quiz workflow through the pages."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import ModuleDefinition, SchoolModule
from results.test_results_access import ResultsAccessTestCase
from .models import (
    Assignment, LearningCourse, Lesson, LessonProgress, Quiz, QuizAttempt, QuizChoice, QuizQuestion, Submission,
)


class LearningWorkflowTests(ResultsAccessTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        SchoolModule.objects.update_or_create(
            school=cls.school, module=ModuleDefinition.objects.get(key="lms"),
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        cls.course = LearningCourse.objects.create(
            school=cls.school, campus=cls.campus, class_section=cls.class_a, subject=cls.maths,
            teacher=cls.teacher_membership, title="Maths", code="M5", is_published=True,
        )
        cls.course_url = reverse("lms:course_detail", args=[cls.course.pk])

    def _post(self, name, pk, data=None):
        return self.client.post(reverse(f"lms:{name}", args=[pk]), data or {})

    def test_draft_lesson_can_be_published_later_and_completed_by_a_student(self):
        self.client.force_login(self.teacher)
        self._post("lesson_add", self.course.pk, {"title": "Fractions", "order": 1})
        lesson = Lesson.objects.get()
        self.assertFalse(lesson.is_published)
        self._post("lesson_edit", lesson.pk, {"title": "Fractions", "order": 1, "is_published": "on"})
        self.client.force_login(self.student_a_user)
        self.assertContains(self.client.get(self.course_url), reverse("lms:lesson_mark_done", args=[lesson.pk]))
        self._post("lesson_mark_done", lesson.pk)
        self.assertTrue(LessonProgress.objects.filter(lesson=lesson, student=self.student_a).exists())

    def test_repeated_lesson_position_is_a_form_error(self):
        Lesson.objects.create(course=self.course, title="One", order=1, created_by=self.teacher)
        self.client.force_login(self.teacher)
        response = self._post("lesson_add", self.course.pk, {"title": "Two", "order": 1})
        self.assertIn("order", response.context["form"].errors)

    def test_course_screens_are_closed_to_other_teachers(self):
        other, _ = self._person("other-teacher", "teacher")
        lesson = Lesson.objects.create(course=self.course, title="One", order=1, created_by=self.teacher)
        self.client.force_login(other)
        self.assertIn(self.client.get(reverse("lms:lesson_edit", args=[lesson.pk])).status_code, (403, 404))

    def _assignment(self, **values):
        return Assignment.objects.create(**{
            "course": self.course, "title": "Homework", "instructions": "Do it", "max_score": 20,
            "due_at": timezone.now() + timedelta(days=1), "is_published": True, "created_by": self.teacher, **values,
        })

    def test_teacher_reads_marks_and_corrects_submitted_work(self):
        assignment = self._assignment()
        self.client.force_login(self.student_a_user)
        self.assertEqual(self._post("assignment_submit", assignment.pk, {"response_text": " "}).status_code, 200)
        self._post("assignment_submit", assignment.pk, {"response_text": "My answer"})
        submission = Submission.objects.get()
        # Work can still be marked after the student changes class.
        self.student_a.current_class = self.class_b
        self.student_a.save()
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(self.course_url), "My answer")
        for score in (15, 17):
            self._post("submission_grade", submission.pk, {"score": score, "feedback": "Good"})
        submission.refresh_from_db()
        self.assertEqual((submission.status, submission.score), ("graded", 17))

    def test_late_work_is_refused_with_an_explanation(self):
        assignment = self._assignment(due_at=timezone.now() - timedelta(days=1))
        self.client.force_login(self.student_a_user)
        self.assertNotContains(self.client.get(self.course_url), reverse("lms:assignment_submit", args=[assignment.pk]))
        response = self.client.post(
            reverse("lms:assignment_submit", args=[assignment.pk]), {"response_text": "late"}, follow=True,
        )
        self.assertContains(response, "deadline has passed")
        self.assertFalse(Submission.objects.exists())

    def test_quiz_from_draft_to_marked_attempt(self):
        self.client.force_login(self.teacher)
        self._post("quiz_add", self.course.pk, {"title": "Quiz", "max_attempts": 1, "time_limit_minutes": 0})
        quiz = Quiz.objects.get()
        self._post("quiz_publish", quiz.pk)
        quiz.refresh_from_db()
        self.assertFalse(quiz.is_published, "A quiz without questions must stay a draft.")

        question = {"prompt": "2 + 2?", "question_type": "mcq", "points": 2, "order": 1, "choices": "3\n4\n5"}
        self.assertEqual(self._post("quiz_question_add", quiz.pk, {**question, "correct_choice": 4}).status_code, 200)
        self._post("quiz_question_add", quiz.pk, {**question, "correct_choice": 2})
        self.assertEqual(list(QuizChoice.objects.filter(is_correct=True).values_list("text", flat=True)), ["4"])
        self._post("quiz_publish", quiz.pk)

        detail = reverse("lms:quiz_detail", args=[quiz.pk])
        self.client.force_login(self.student_a_user)
        self.assertNotContains(self.client.get(detail), "2 + 2?")
        self._post("quiz_start_attempt", quiz.pk)
        attempt = QuizAttempt.objects.get()
        self._post("quiz_start", quiz.pk, {
            "attempt_id": attempt.pk,
            f"question_{QuizQuestion.objects.get().pk}": QuizChoice.objects.get(text="4").pk,
        })
        attempt.refresh_from_db()
        self.assertEqual(attempt.mcq_score, 2)
        self.assertContains(self.client.get(detail), "used all your attempts")

        self.client.force_login(self.teacher)
        self._post("quiz_publish", quiz.pk)
        self._post("quiz_question_add", quiz.pk, {**question, "order": 2, "correct_choice": 1})
        self.assertEqual(quiz.questions.count(), 1, "Questions are fixed once students have answered.")

    def test_student_cannot_open_a_course_for_another_class(self):
        other_course = LearningCourse.objects.create(
            school=self.school, campus=self.campus, class_section=self.class_b,
            subject=self.shona, teacher=self.teacher_membership,
            title="Other class", code="M5-B", is_published=True,
        )
        self.client.force_login(self.student_a_user)
        response = self.client.get(reverse("lms:course_detail", args=[other_course.pk]))
        self.assertEqual(response.status_code, 403)

    def test_student_course_page_does_not_disclose_another_learners_submission(self):
        assignment = self._assignment()
        Submission.objects.create(
            assignment=assignment, student=self.student_a2,
            response_text="PRIVATE-OTHER-LEARNER-ANSWER", status="submitted",
        )
        self.client.force_login(self.student_a_user)
        response = self.client.get(self.course_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "PRIVATE-OTHER-LEARNER-ANSWER")
        self.assertNotContains(response, self.student_a2.user.get_full_name())

