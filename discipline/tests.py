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


class DisciplineViewWorkflowTests(DisciplineIntegrityTests):
 def setUp(self):
  super().setUp()
  from django.test import RequestFactory
  from django.contrib.sessions.backends.db import SessionStore
  from django.contrib.messages.storage.fallback import FallbackStorage
  self.factory=RequestFactory()
  self.admin=get_user_model().objects.create_user(username="discipline-admin")
  SchoolUser.objects.create(user=self.admin,school=self.school,role="admin",is_active=True)
  self.case=DisciplineCase.objects.create(
   school=self.school,campus=self.campus,student=self.student,
   incident_date=date.today(),category="behaviour",severity="medium",
   description="A restricted case",reported_by=self.admin,
  )
  self.SessionStore=SessionStore
  self.FallbackStorage=FallbackStorage

 def _request(self, method="post", path="/discipline/"):
  data={"resolution_notes":"Reviewed with the school team."} if method=="post" else {}
  request=getattr(self.factory,method)(path,data)
  request.user=self.admin
  request.session=self.SessionStore()
  request._messages=self.FallbackStorage(request)
  return request

 def test_teacher_cannot_open_restricted_discipline_case(self):
  from unittest.mock import patch
  from django.core.exceptions import PermissionDenied
  from . import views
  teacher=get_user_model().objects.create_user(username="discipline-teacher")
  SchoolUser.objects.create(user=teacher,school=self.school,role="teacher",is_active=True)
  request=self.factory.get(f"/discipline/cases/{self.case.pk}/")
  request.user=teacher
  with patch("discipline.views.get_default_school",return_value=self.school), patch("discipline.views.user_can_access_module",return_value=True):
   with self.assertRaises(PermissionDenied):
    views.case_detail(request,self.case.pk)

 def test_case_resolution_is_post_only(self):
  from . import views
  request=self._request("get",f"/discipline/cases/{self.case.pk}/resolve/")
  response=views.case_resolve(request,self.case.pk)
  self.assertEqual(response.status_code,405)

 def test_authorised_admin_can_resolve_case_with_timestamp_and_notes(self):
  from unittest.mock import patch
  from . import views
  request=self._request("post",f"/discipline/cases/{self.case.pk}/resolve/")
  with patch("discipline.views.get_default_school",return_value=self.school), patch("discipline.views.user_can_access_module",return_value=True):
   response=views.case_resolve(request,self.case.pk)
  self.case.refresh_from_db()
  self.assertEqual(response.status_code,302)
  self.assertEqual(self.case.status,"resolved")
  self.assertIsNotNone(self.case.resolved_at)
  self.assertEqual(self.case.resolution_notes,"Reviewed with the school team.")

 def test_guardian_contact_action_records_contact_without_sending_message(self):
  from unittest.mock import patch
  from . import views
  request=self._request("post",f"/discipline/cases/{self.case.pk}/guardian-contact/")
  with patch("discipline.views.get_default_school",return_value=self.school), patch("discipline.views.user_can_access_module",return_value=True):
   response=views.guardian_contact_record(request,self.case.pk)
  self.case.refresh_from_db()
  self.assertEqual(response.status_code,302)
  self.assertTrue(self.case.guardian_notified)
  self.assertIsNotNone(self.case.guardian_notified_at)
