from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from academics.models import AcademicYear,ClassLevel,ClassSection,Student,Subject
from schools.models import School,SchoolUser
from .models import LearningCourse,Lesson,Assignment,Submission

class LMSIntegrityTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name="Learning School",subdomain="learning-school",email="learn@example.com")
  self.campus=self.school.campuses.get(code="MAIN")
  self.year=AcademicYear.objects.create(school=self.school,campus=self.campus,name="2026",start_date=date(2026,1,1),end_date=date(2026,12,31),education_stage="primary")
  self.level=ClassLevel.objects.create(school=self.school,name="Grade 5",education_stage="primary",order=5)
  self.section=ClassSection.objects.create(school=self.school,class_level=self.level,section_name="A",academic_year=self.year,campus=self.campus)
  self.subject=Subject.objects.create(school=self.school,name="Mathematics")
  self.teacher_user=get_user_model().objects.create_user(username="lms-teacher")
  self.teacher=SchoolUser.objects.create(user=self.teacher_user,school=self.school,role="teacher")
  self.student_user=get_user_model().objects.create_user(username="lms-student")
  self.student_member=SchoolUser.objects.create(user=self.student_user,school=self.school,role="student")
  self.student=Student.objects.create(user=self.student_user,school=self.school,school_user=self.student_member,admission_number="LMS-001",gender="F",address="",current_class=self.section)
  self.course=LearningCourse.objects.create(school=self.school,campus=self.campus,class_section=self.section,subject=self.subject,teacher=self.teacher,title="Mathematics",code="MATH-G5")
  self.assignment=Assignment.objects.create(course=self.course,title="Fractions",instructions="Solve the questions.",due_at="2026-12-20T12:00:00Z",max_score=Decimal("20"))
 def test_course_cannot_mix_school_and_campus(self):
  other=School.objects.create(name="Other Learning",subdomain="other-learning",email="other@example.com")
  with self.assertRaises(ValidationError):
   LearningCourse(school=self.school,campus=other.campuses.get(code="MAIN"),class_section=self.section,subject=self.subject,teacher=self.teacher,title="Bad",code="BAD").save()
 def test_lesson_order_is_unique_per_course(self):
  Lesson.objects.create(course=self.course,title="Lesson 1",order=1)
  with self.assertRaises(ValidationError):
   Lesson.objects.create(course=self.course,title="Duplicate",order=1)
 def test_student_submission_is_unique_per_assignment(self):
  Submission.objects.create(assignment=self.assignment,student=self.student,response_text="Answer")
  with self.assertRaises(ValidationError):
   Submission.objects.create(assignment=self.assignment,student=self.student,response_text="Second answer")
 def test_score_cannot_exceed_assignment_maximum(self):
  with self.assertRaises(ValidationError):
   Submission.objects.create(assignment=self.assignment,student=self.student,score=Decimal("21"))

from .models import Quiz,QuizQuestion,QuizChoice,QuizAttempt,QuizAnswer

class LMSQuizIntegrityTests(LMSIntegrityTests):
 def setUp(self):
  super().setUp()
  self.quiz=Quiz.objects.create(course=self.course,title="Fractions quiz",max_attempts=2)
  self.mcq=QuizQuestion.objects.create(quiz=self.quiz,prompt="What is 1/2 + 1/2?",question_type=QuizQuestion.MCQ,points=Decimal("2"),order=1)
  self.correct=QuizChoice.objects.create(question=self.mcq,text="1",is_correct=True,order=1)
  self.wrong=QuizChoice.objects.create(question=self.mcq,text="2",is_correct=False,order=2)
 def test_attempt_must_belong_to_course_class(self):
  other=School.objects.create(name="Other quiz school",subdomain="other-quiz-school",email="quizother@example.com")
  other_student_user=get_user_model().objects.create_user(username="other-quiz-student")
  other_member=SchoolUser.objects.create(user=other_student_user,school=other,role="student")
  other_student=Student.objects.create(user=other_student_user,school=other,school_user=other_member,admission_number="OTHER-Q1",gender="M",address="")
  with self.assertRaises(ValidationError):
   QuizAttempt.objects.create(quiz=self.quiz,student=other_student)
 def test_answer_cannot_use_choice_from_another_question(self):
  second=QuizQuestion.objects.create(quiz=self.quiz,prompt="Another?",order=2)
  with self.assertRaises(ValidationError):
   QuizAnswer.objects.create(attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student),question=second,selected_choice=self.correct)
 def test_mcq_answer_award_cannot_exceed_question_points(self):
  attempt=QuizAttempt.objects.create(quiz=self.quiz,student=self.student)
  with self.assertRaises(ValidationError):
   QuizAnswer.objects.create(attempt=attempt,question=self.mcq,selected_choice=self.correct,awarded_points=Decimal("3"))
 def test_quiz_rejects_deadline_before_availability(self):
  with self.assertRaises(ValidationError):
   Quiz.objects.create(course=self.course,title="Invalid dates",available_from="2026-12-20T12:00:00Z",due_at="2026-12-19T12:00:00Z")


class LMSStudentCampusScopeTests(LMSIntegrityTests):
 def test_student_uses_current_class_campus_without_staff_assignment(self):
  from types import SimpleNamespace
  from unittest.mock import patch
  from .views import _scope
  # The student has no CampusUserAssignment; their active class is the
  # authoritative source of campus scope for learning content.
  request=SimpleNamespace(user=self.student_user)
  with patch("lms.views.get_default_school",return_value=self.school), patch(
   "lms.views.user_can_access_module",return_value=True
  ):
   school,member,campuses=_scope(request)
  self.assertEqual(school,self.school)
  self.assertEqual(member,self.student_member)
  self.assertEqual(list(campuses.values_list("pk",flat=True)),[self.campus.pk])
