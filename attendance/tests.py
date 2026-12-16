from types import SimpleNamespace

from django.test import SimpleTestCase

from .views import VALID_STATUSES, _can_correct_finalized


class AttendancePermissionRuleTests(SimpleTestCase):
    def test_only_school_admin_roles_can_correct_submitted_registers(self):
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="admin"),
        ))
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="headmaster"),
        ))
        self.assertFalse(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="teacher"),
        ))

    def test_superuser_can_correct_submitted_registers(self):
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=True), None
        ))

    def test_attendance_statuses_match_supported_register_values(self):
        self.assertEqual(VALID_STATUSES, {"present", "absent", "late", "excused"})


from datetime import date
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase
from django.utils import timezone
from unittest.mock import patch
from academics.models import AcademicYear, ClassLevel, ClassSection, Student
from schools.models import School, SchoolUser
from .models import AttendanceRecord, AttendanceSession


class AttendanceRegisterWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Attendance Workflow School",
            subdomain="attendance-workflow-school",
            email="attendance-workflow@example.test",
            status="active",
        )
        self.campus = self.school.campuses.get(code="MAIN")
        self.admin = get_user_model().objects.create_user(username="attendance-admin")
        self.membership = SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True
        )
        self.student_user = get_user_model().objects.create_user(
            username="attendance-student", first_name="Tariro", last_name="Moyo"
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True
        )
        self.academic_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
            is_current=True,
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 4", education_stage="primary", order=4
        )
        self.section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=self.academic_year, campus=self.campus,
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school,
            school_user=self.student_membership, admission_number="ATT-001",
            gender="F", address="", current_class=self.section,
        )
        self.factory = RequestFactory()

    def _post_register(self, status_value):
        request = self.factory.post(
            f"/attendance/mark/{self.section.pk}/",
            {f"status_{self.student.pk}": status_value},
        )
        request.user = self.admin
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return request

    def test_submitting_register_creates_records_and_finalizes_session(self):
        from attendance import views
        request = self._post_register("present")
        with patch("attendance.views.get_default_school", return_value=self.school):
            with patch("attendance.views.record_event"):
                with patch("attendance.views.log_activity"):
                    with patch("notifications.utils.notify_absences"):
                        response = views.mark_attendance(request, self.section.pk)
        session = AttendanceSession.objects.get(
            school=self.school, class_section=self.section, date=timezone.localdate()
        )
        record = AttendanceRecord.objects.get(session=session, student=self.student)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(session.is_finalized)
        self.assertEqual(session.marked_by_id, self.membership.pk)
        self.assertEqual(record.status, "present")
        self.assertEqual(session.get_summary()["percentage"], 100.0)

    def test_invalid_status_does_not_create_or_finalize_register(self):
        from attendance import views
        request = self._post_register("unknown")
        with patch("attendance.views.get_default_school", return_value=self.school):
            response = views.mark_attendance(request, self.section.pk)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(AttendanceSession.objects.filter(
            school=self.school, class_section=self.section, date=date.today()
        ).exists())
        self.assertFalse(AttendanceRecord.objects.filter(
            session__class_section=self.section, session__date=date.today()
        ).exists())


    def test_student_can_only_view_own_finalized_attendance(self):
        from django.test import Client
        from django.urls import reverse
        session = AttendanceSession.objects.create(
            school=self.school, class_section=self.section,
            date=date(2026, 12, 15), marked_by=self.membership,
            is_finalized=True,
        )
        AttendanceRecord.objects.create(
            session=session, student=self.student, status="present",
        )
        from core.services import ensure_core_modules, install_module, activate_module
        ensure_core_modules(self.school)
        install_module(school=self.school, module_key="attendance", actor=self.admin)
        activate_module(school=self.school, module_key="attendance", actor=self.admin)
        client = Client()
        client.force_login(self.student_user)
        with patch("attendance.views.get_default_school", return_value=self.school):
            response = client.get(reverse(
                "attendance:student_attendance", args=[self.student.pk]
            ))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Student portal")
        self.assertContains(response, "Attendance history")

    def test_parent_can_only_view_attendance_for_a_linked_child(self):
        from django.test import Client
        from django.urls import reverse
        from academics.models import ParentStudentLink

        parent_user = get_user_model().objects.create_user(username="attendance-parent")
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=self.student,
            relationship="parent",
        )
        session = AttendanceSession.objects.create(
            school=self.school, class_section=self.section,
            date=date(2026, 12, 15), marked_by=self.membership, is_finalized=True,
        )
        AttendanceRecord.objects.create(
            session=session, student=self.student, status="present",
        )
        from core.services import ensure_core_modules, install_module, activate_module
        from core.models import SchoolModule
        ensure_core_modules(self.school)
        install_module(school=self.school, module_key="attendance", actor=self.admin)
        activate_module(school=self.school, module_key="attendance", actor=self.admin)
        SchoolModule.objects.filter(
            school=self.school, module__key="attendance"
        ).update(allowed_roles=["parent"])

        client = Client()
        client.force_login(parent_user)
        with patch("attendance.views.get_default_school", return_value=self.school):
            allowed = client.get(reverse("attendance:parent_attendance", args=[self.student.pk]))
            self.assertEqual(allowed.status_code, 200)
            self.assertContains(allowed, "Attendance history")

            unrelated_user = get_user_model().objects.create_user(username="unrelated-parent")
            SchoolUser.objects.create(
                user=unrelated_user, school=self.school, role="parent", is_active=True
            )
            client.force_login(unrelated_user)
            denied = client.get(reverse("attendance:parent_attendance", args=[self.student.pk]))
        self.assertEqual(denied.status_code, 403)

    def test_opening_register_does_not_create_an_empty_attendance_session(self):
        from attendance import views
        request = self.factory.get(f"/attendance/mark/{self.section.pk}/")
        request.user = self.admin
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        with patch("attendance.views.get_default_school", return_value=self.school):
            response = views.mark_attendance(request, self.section.pk)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AttendanceSession.objects.filter(
            school=self.school, class_section=self.section, date=date.today()
        ).exists())

    def test_ajax_submission_returns_inline_success_without_redirect(self):
        import json
        from attendance import views
        request = self.factory.post(
            f"/attendance/mark/{self.section.pk}/",
            {f"status_{self.student.pk}": "present"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        request.user = self.admin
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        with patch("attendance.views.get_default_school", return_value=self.school):
            with patch("attendance.views.record_event"):
                with patch("attendance.views.log_activity"):
                    with patch("notifications.utils.notify_absences"):
                        response = views.mark_attendance(request, self.section.pk)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["ok"])
        self.assertIn("detail_url", payload)
        self.assertEqual(AttendanceRecord.objects.filter(session__class_section=self.section).count(), 1)

    def test_ajax_invalid_status_returns_validation_without_redirect(self):
        import json
        from attendance import views
        request = self.factory.post(
            f"/attendance/mark/{self.section.pk}/",
            {f"status_{self.student.pk}": "invalid"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        request.user = self.admin
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        with patch("attendance.views.get_default_school", return_value=self.school):
            response = views.mark_attendance(request, self.section.pk)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(json.loads(response.content)["ok"])
        self.assertFalse(AttendanceSession.objects.filter(class_section=self.section).exists())
