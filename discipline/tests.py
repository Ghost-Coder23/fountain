from datetime import date
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from academics.models import Student
from schools.models import School,SchoolUser
from .models import DisciplineCase,DisciplineIntervention

class DisciplineIntegrityTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name="Discipline School",subdomain="discipline-school",email="discipline@example.com")
  self.campus=self.school.campuses.get(code="MAIN")
  user=get_user_model().objects.create_user(username="discipline-student")
  member=SchoolUser.objects.create(user=user,school=self.school,role="student")
  self.student=Student.objects.create(user=user,school=self.school,school_user=member,admission_number="DISC-1",gender="F",address="")
 def test_case_cannot_reference_student_from_another_school(self):
  other=School.objects.create(name="Other Discipline",subdomain="other-discipline",email="other-discipline@example.com")
  user=get_user_model().objects.create_user(username="other-discipline-student")
  member=SchoolUser.objects.create(user=user,school=other,role="student")
  student=Student.objects.create(user=user,school=other,school_user=member,admission_number="OTHER-DISC",gender="M",address="")
  case=DisciplineCase(school=self.school,campus=self.campus,student=student,incident_date=date.today(),category="behaviour",description="Test")
  with self.assertRaises(ValidationError): case.save()
 def test_guardian_notification_requires_timestamp(self):
  case=DisciplineCase(school=self.school,campus=self.campus,student=self.student,incident_date=date.today(),category="behaviour",description="Test",guardian_notified=True)
  with self.assertRaises(ValidationError): case.save()
 def test_resolved_case_requires_timestamp(self):
  case=DisciplineCase(school=self.school,campus=self.campus,student=self.student,incident_date=date.today(),category="safeguarding",description="Restricted test",status="resolved")
  with self.assertRaises(ValidationError): case.save()
 def test_intervention_is_linked_to_a_case(self):
  case=DisciplineCase.objects.create(school=self.school,campus=self.campus,student=self.student,incident_date=date.today(),category="behaviour",description="Test")
  item=DisciplineIntervention.objects.create(case=case,action_type="Counselling",notes="Follow-up with student")
  self.assertEqual(item.case_id,case.pk)
