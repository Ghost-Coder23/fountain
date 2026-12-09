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
