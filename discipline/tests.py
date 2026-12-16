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


class DisciplineScreenWorkflowTests(DisciplineIntegrityTests):
 """Drive a case through the screens from report to resolution."""
 def setUp(self):
  super().setUp()
  from core.services import activate_module,ensure_core_modules,install_module
  ensure_core_modules(self.school)
  install_module(school=self.school,module_key="discipline")
  activate_module(school=self.school,module_key="discipline")
  self.admin=get_user_model().objects.create_user(username="discipline-screen-admin")
  SchoolUser.objects.create(user=self.admin,school=self.school,role="admin",is_active=True)
  self.client.force_login(self.admin)
 def record_case(self):
  response=self.client.post("/discipline/cases/add/",{"campus":self.campus.pk,"student":self.student.pk,"incident_date":date.today(),"category":"bullying","severity":"high","description":"Reported by a teacher"})
  self.assertEqual(response.status_code,302)
  return DisciplineCase.objects.get()
 def test_case_is_recorded_reviewed_and_resolved(self):
  case=self.record_case();url=f"/discipline/cases/{case.pk}/"
  self.assertEqual(case.reported_by,self.admin)
  response=self.client.post(url+"interventions/add/",{"action_type":"Counselling","assigned_to":self.admin.pk,"due_date":date.today()})
  self.assertEqual(response.status_code,302)
  case.refresh_from_db();item=case.interventions.get()
  self.assertEqual(case.status,"in_review")
  self.client.post(f"/discipline/interventions/{item.pk}/complete/")
  item.refresh_from_db();self.assertIsNotNone(item.completed_at)
  self.client.post(url+"resolve/",{"resolution_notes":"Both families met."})
  self.assertContains(self.client.get(url),"Both families met.")
 def test_resolved_case_cannot_be_changed(self):
  case=self.record_case();url=f"/discipline/cases/{case.pk}/"
  self.client.post(url+"resolve/",{"resolution_notes":"First"})
  self.client.post(url+"resolve/",{"resolution_notes":"Second"})
  self.client.post(url+"interventions/add/",{"action_type":"Late"})
  case.refresh_from_db()
  self.assertEqual(case.resolution_notes,"First")
  self.assertFalse(case.interventions.exists())
 def test_platform_owner_without_membership_can_record_a_case(self):
  self.client.force_login(get_user_model().objects.create_superuser("discipline-owner"))
  self.assertIsNone(self.record_case().reported_by)
 def test_case_is_confidential_to_other_roles(self):
  case=self.record_case()
  for role in ("teacher","parent","secretary"):
   user=get_user_model().objects.create_user(username=f"discipline-{role}")
   SchoolUser.objects.create(user=user,school=self.school,role=role,is_active=True)
   self.client.force_login(user)
   with self.subTest(role=role):self.assertEqual(self.client.get(f"/discipline/cases/{case.pk}/").status_code,403)
 def test_older_cases_stay_reachable(self):
  for number in range(21):DisciplineCase.objects.create(school=self.school,campus=self.campus,student=self.student,incident_date=date.today(),category="behaviour",description=str(number))
  response=self.client.get("/discipline/?page=2")
  self.assertEqual(len(response.context["page_obj"]),1)
