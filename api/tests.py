from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from .views import (
    _instance_is_in_campus_scope,
    _scope_staff_queryset,
    _related_object_campus_id,
    _validated_relations_are_in_scope,
)


class OfflineSyncScopeTests(SimpleTestCase):
    def test_sync_rejects_foreign_school_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=11)
        self.assertFalse(_validated_relations_are_in_scope(
            {"student": related}, school, None
        ))

    def test_sync_accepts_same_school_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=10)
        self.assertTrue(_validated_relations_are_in_scope(
            {"student": related}, school, None
        ))

    def test_sync_rejects_foreign_campus_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=10, campus_id=22)
        self.assertFalse(_validated_relations_are_in_scope(
            {"class_section": related}, school, [21]
        ))

    def test_sync_allows_records_only_within_assigned_campus(self):
        allowed = SimpleNamespace(campus_id=21)
        denied = SimpleNamespace(campus_id=22)
        self.assertTrue(_instance_is_in_campus_scope(allowed, [21]))
        self.assertFalse(_instance_is_in_campus_scope(denied, [21]))

    def test_nested_fee_payment_scope_resolves_invoice_student_campus(self):
        student = SimpleNamespace(current_class=SimpleNamespace(campus_id=21))
        invoice = SimpleNamespace(student=student)
        payment = SimpleNamespace(invoice=invoice)
        self.assertEqual(_related_object_campus_id(payment), 21)
        self.assertTrue(_instance_is_in_campus_scope(payment, [21]))
        self.assertFalse(_instance_is_in_campus_scope(payment, [22]))

    def test_staff_directory_scope_filters_to_assigned_campuses(self):
        queryset = Mock()
        _scope_staff_queryset(queryset, [4, 7])
        queryset.filter.assert_called_once_with(
            campus_assignments__is_active=True,
            campus_assignments__campus_id__in=[4, 7],
        )
        queryset.filter.return_value.distinct.assert_called_once_with()

    def test_staff_directory_scope_returns_no_records_without_assignments(self):
        queryset = Mock()
        _scope_staff_queryset(queryset, [])
        queryset.none.assert_called_once_with()

    def test_school_wide_role_can_sync_all_campuses(self):
        record = SimpleNamespace(campus_id=22)
        self.assertTrue(_instance_is_in_campus_scope(record, None))


from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from academics.campus_services import ensure_student_campus_enrollment
from academics.models import AcademicYear, ClassLevel, ClassSection, Student, Subject
from fees.models import FeeStructure
from results.models import Term
from schools.models import Campus, School, SchoolUser
from django.urls import reverse
from results.test_results_access import ResultsAccessTestCase
from .views import InitialSyncView


class InitialSyncCampusScopeTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Offline Campus Scope School",
            subdomain="offline-campus-scope",
            email="offline-scope@example.test",
            status="active",
        )
        self.main = Campus.objects.get(school=self.school, code="MAIN")
        self.north = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        self.user = User.objects.create_user(
            username="offline-campus-student", password="test-password",
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="student", is_active=True,
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 3", education_stage="primary",
        )
        self.main_year = AcademicYear.objects.create(
            school=self.school, campus=self.main, name="2026 Main",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.north_year = AcademicYear.objects.create(
            school=self.school, campus=self.north, name="2026 North",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.main_class = ClassSection.objects.create(
            school=self.school, campus=self.main, class_level=self.level,
            academic_year=self.main_year, section_name="A",
        )
        self.north_class = ClassSection.objects.create(
            school=self.school, campus=self.north, class_level=self.level,
            academic_year=self.north_year, section_name="A",
        )
        self.subject = Subject.objects.create(
            school=self.school, name="English", code="ENG",
        )
        self.student = Student.objects.create(
            user=self.user, school=self.school, school_user=self.membership,
            admission_number="SYNC-001", gender="F", address="Harare",
            current_class=self.main_class,
        )
        ensure_student_campus_enrollment(student=self.student)
        self.main_term = Term.objects.create(
            academic_year=self.main_year, term_number=1, name="Main Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        self.north_term = Term.objects.create(
            academic_year=self.north_year, term_number=1, name="North Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        self.main_structure = FeeStructure.objects.create(
            school=self.school, name="Main Tuition", class_level=self.level,
            academic_year=self.main_year, term=self.main_term,
            amount="100.00", currency="USD",
        )
        self.north_structure = FeeStructure.objects.create(
            school=self.school, name="North Tuition", class_level=self.level,
            academic_year=self.north_year, term=self.north_term,
            amount="200.00", currency="USD",
        )

    def test_student_offline_sync_only_receives_their_campus_academic_and_fee_data(self):
        from unittest.mock import patch

        request = APIRequestFactory().get("/api/initial-sync/")
        force_authenticate(request, user=self.user)
        with patch("api.views.get_default_school", return_value=self.school), patch(
            "api.views.ensure_core_modules"
        ), patch("api.views.user_can_access_module", return_value=True):
            response = InitialSyncView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.data["academic_years"]},
            {str(self.main_year.pk)},
        )
        self.assertEqual(
            {item["id"] for item in response.data["terms"]},
            {str(self.main_term.pk)},
        )
        self.assertEqual(
            {item["id"] for item in response.data["fee_structures"]},
            {self.main_structure.pk},
        )
        self.assertEqual(
            {item["id"] for item in response.data["class_sections"]},
            {str(self.main_class.pk)},
        )



class InitialSyncResultPrivacyTests(ResultsAccessTestCase):
    """Marks must not reach families before the school has approved them."""

    def _synced_statuses(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("api:initial_sync"))
        self.assertEqual(response.status_code, 200)
        return {item["status"] for item in response.json().get("results", [])}

    def test_only_published_marks_reach_parents_and_students(self):
        self._result(self.student_a, self.term1, status="locked")
        self._result(self.student_a, self.term2, status="approved")
        self._result(self.student_a, self.term2, status="submitted", subject=self.shona)
        self.assertEqual(self._synced_statuses(self.student_a_user), {"approved", "locked"})
        self.assertEqual(self._synced_statuses(self.parent), {"approved", "locked"})
        self.assertEqual(self._synced_statuses(self.admin), {"approved", "locked", "submitted"})


class OfflineSyncAccessControlWriteGuardTests(TestCase):
    def test_school_membership_role_changes_are_rejected_by_generic_sync(self):
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIRequestFactory, force_authenticate
        from schools.models import School, SchoolUser
        from .views import BatchSyncView

        school = School.objects.create(
            name="Sync Access Guard School",
            subdomain="sync-access-guard",
            email="sync-access-guard@example.test",
            status="active",
        )
        user = get_user_model().objects.create_user(
            username="sync-access-guard-user", password="test-password",
        )
        membership = SchoolUser.objects.create(
            user=user, school=school, role="teacher", is_active=True,
        )
        request = APIRequestFactory().post("/api/sync/", {
            "operations": [{
                "model": "school_user",
                "type": "update",
                "data": {"id": str(membership.pk), "role": "admin", "is_active": True},
            }],
        }, format="json")
        force_authenticate(request, user=user)
        with patch("api.views.get_default_school", return_value=school), patch(
            "api.views.ensure_core_modules"
        ):
            response = BatchSyncView.as_view()(request)

        membership.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "error")
        self.assertIn("Access Control", response.data["results"][0]["message"])
        self.assertEqual(membership.role, "teacher")



class OfflineSyncPaymentWorkflowGuardTests(TestCase):
    def setUp(self):
        from decimal import Decimal
        from django.contrib.auth import get_user_model
        from academics.models import Student
        from fees.models import FeeInvoice, FeePayment
        from schools.models import School, SchoolRole, SchoolUser

        self.school = School.objects.create(
            name="Sync Payment Guard School",
            subdomain="sync-payment-guard",
            email="sync-payment-guard@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="sync-payment-guard-user", password="test-password",
        )
        self.role = SchoolRole.objects.create(
            school=self.school,
            name="Payment editor without approval",
            permissions={"fees": {"access": True, "edit": True, "approve": False}},
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="secretary",
            custom_role=self.role, is_active=True,
        )
        student_user = get_user_model().objects.create_user(
            username="sync-payment-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        self.student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="SYNC-PAY-001", gender="F", address="Harare",
        )
        self.invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="SYNC-PAY-INV-001",
            amount=Decimal("100.00"), currency="USD",
        )
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"),
            currency="USD", status="pending",
        )

    def test_pending_payment_cannot_be_confirmed_without_approve_permission(self):
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory, force_authenticate
        from .views import BatchSyncView

        request = APIRequestFactory().post("/api/sync/", {
            "operations": [{
                "model": "fee_payment",
                "type": "update",
                "data": {"id": self.payment.pk, "status": "confirmed"},
            }],
        }, format="json")
        force_authenticate(request, user=self.user)
        with patch("api.views.get_default_school", return_value=self.school), patch(
            "api.views.ensure_core_modules"
        ), patch("api.views.user_can_access_module", return_value=True):
            response = BatchSyncView.as_view()(request)

        self.payment.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["status"], "error")
        self.assertIn("confirming a pending payment", response.data["results"][0]["message"])
        self.assertEqual(self.payment.status, "pending")

    def test_confirmed_payment_amount_cannot_be_changed_by_offline_sync(self):
        from decimal import Decimal
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory, force_authenticate
        from .views import BatchSyncView

        self.payment.status = "confirmed"
        self.payment.save()
        request = APIRequestFactory().post("/api/sync/", {
            "operations": [{
                "model": "fee_payment",
                "type": "update",
                "data": {"id": self.payment.pk, "amount": "75.00"},
            }],
        }, format="json")
        force_authenticate(request, user=self.user)
        with patch("api.views.get_default_school", return_value=self.school), patch(
            "api.views.ensure_core_modules"
        ), patch("api.views.user_can_access_module", return_value=True):
            response = BatchSyncView.as_view()(request)

        self.payment.refresh_from_db()
        self.assertEqual(response.data["results"][0]["status"], "error")
        self.assertIn("requires the Fees approval permission", response.data["results"][0]["message"])
        self.assertEqual(self.payment.amount, Decimal("25.00"))

    def test_confirmed_payment_reversal_requires_approve_permission(self):
        from unittest.mock import patch
        from rest_framework.test import APIRequestFactory, force_authenticate
        from .views import BatchSyncView

        self.payment.status = "confirmed"
        self.payment.save()
        request = APIRequestFactory().post("/api/sync/", {
            "operations": [{
                "model": "fee_payment",
                "type": "update",
                "data": {
                    "id": self.payment.pk, "status": "reversed",
                    "notes": "Payment was entered against the wrong receipt.",
                },
            }],
        }, format="json")
        force_authenticate(request, user=self.user)
        with patch("api.views.get_default_school", return_value=self.school), patch(
            "api.views.ensure_core_modules"
        ), patch("api.views.user_can_access_module", return_value=True):
            response = BatchSyncView.as_view()(request)

        self.payment.refresh_from_db()
        self.assertEqual(response.data["results"][0]["status"], "error")
        self.assertIn("requires the Fees approval permission", response.data["results"][0]["message"])
        self.assertEqual(self.payment.status, "confirmed")


class AnnouncementAndAttendanceSyncTests(ResultsAccessTestCase):
    """The sync API follows the same audience and register rules as the pages."""

    def _sync(self, user, operation):
        self.client.force_login(user)
        response = self.client.post(
            reverse("api:batch_sync"), {"operations": [operation]}, content_type="application/json"
        )
        return response.json()["results"][0]

    def test_announcements_reach_only_their_audience(self):
        from notifications.models import Announcement
        for audience in ("all", "teachers", "parents"):
            Announcement.objects.create(school=self.school, title=audience, content="x", audience=audience)
        Announcement.objects.create(school=self.school, title="withdrawn", content="x", is_active=False)

        def titles(user):
            self.client.force_login(user)
            data = self.client.get(reverse("api:initial_sync")).json()
            return {item["title"] for item in data["announcements"]}

        self.assertEqual(titles(self.parent), {"all", "parents"})
        self.assertEqual(titles(self.student_a_user), {"all"})
        self.assertEqual(titles(self.admin), {"all", "teachers", "parents"})

    def test_parent_cannot_publish_an_announcement(self):
        from notifications.models import Announcement
        result = self._sync(self.parent, {
            "model": "announcement", "type": "create",
            "data": {"title": "Closed", "content": "No school", "audience": "all"},
        })
        self.assertEqual(result["status"], "error")
        self.assertFalse(Announcement.objects.exists())

    def test_attendance_cannot_bypass_the_register(self):
        result = self._sync(self.admin, {"model": "attendance_session", "type": "create", "data": {}})
        self.assertEqual(result["message"], "Attendance must be submitted through the register page.")


class MobileSessionAuthenticationTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import School, SchoolUser
        self.school = School.objects.create(
            name="Mobile Login School",
            subdomain="mobile-login-school",
            email="mobile-login@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="mobile-login-user",
            email="mobile-login@example.test",
            password="Strong-mobile-password-123",
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True,
        )

    def test_mobile_login_requires_csrf_and_creates_a_web_compatible_session(self):
        from unittest.mock import patch
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        with patch("api.mobile_views.get_default_school", return_value=self.school), patch(
            "api.mobile_views.ensure_core_modules"
        ):
            csrf_response = client.get("/api/mobile/csrf/")
            self.assertEqual(csrf_response.status_code, 200)
            token = csrf_response.json()["csrf_token"]

            rejected = client.post(
                "/api/mobile/session/",
                data='{"username":"mobile-login-user","password":"Strong-mobile-password-123"}',
                content_type="application/json",
            )
            self.assertEqual(rejected.status_code, 403)

            response = client.post(
                "/api/mobile/session/",
                data='{"username":"mobile-login-user","password":"Strong-mobile-password-123"}',
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
            )

        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(response.json()["membership"]["role"], "admin")
        self.assertEqual(response.json()["school"]["id"], str(self.school.pk))
        self.assertTrue(response.json()["csrf_token"])
        self.assertIn("sessionid", client.cookies)

    def test_mobile_login_rejects_accounts_without_active_school_membership(self):
        from django.contrib.auth import get_user_model
        from unittest.mock import patch
        from django.test import Client
        get_user_model().objects.create_user(
            username="mobile-outsider", password="Strong-mobile-password-123",
        )
        client = Client()
        with patch("api.mobile_views.get_default_school", return_value=self.school), patch(
            "api.mobile_views.ensure_core_modules"
        ):
            client.get("/api/mobile/csrf/")
            response = client.post(
                "/api/mobile/session/",
                data='{"username":"mobile-outsider","password":"Strong-mobile-password-123"}',
                content_type="application/json",
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            )
        self.assertEqual(response.status_code, 403)

    def test_mobile_bootstrap_rejects_expired_or_missing_session(self):
        response = self.client.get("/api/mobile/bootstrap/")
        self.assertEqual(response.status_code, 401)


class MobileDriverApiSecurityTests(TestCase):
    def test_active_trip_list_rejects_non_driver_accounts(self):
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.test import Client
        from schools.models import School, SchoolUser

        school = School.objects.create(
            name="Mobile Driver Access School",
            subdomain="mobile-driver-access",
            email="mobile-driver-access@example.test",
            status="active",
        )
        user = get_user_model().objects.create_user(
            username="mobile-not-driver", password="test-password",
        )
        SchoolUser.objects.create(user=user, school=school, role="teacher", is_active=True)
        client = Client()
        client.force_login(user)
        with patch("api.mobile_views.get_default_school", return_value=school):
            response = client.get("/api/mobile/driver/active-trips/")
        self.assertEqual(response.status_code, 403)

    def test_native_location_endpoint_requires_authenticated_session(self):
        response = self.client.post(
            "/api/mobile/driver/trips/123/location/",
            data='{"latitude":-17.8,"longitude":31.0}',
            content_type="application/json",
            HTTP_X_ACADEMIALINK_CLIENT="android",
        )
        self.assertEqual(response.status_code, 401)

    def test_native_location_endpoint_requires_explicit_android_client_header(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from schools.models import School, SchoolUser
        from unittest.mock import patch

        school = School.objects.create(
            name="Mobile Driver Header School",
            subdomain="mobile-driver-header",
            email="mobile-driver-header@example.test",
            status="active",
        )
        user = get_user_model().objects.create_user(
            username="mobile-driver-header-user", password="test-password",
        )
        SchoolUser.objects.create(user=user, school=school, role="teacher", is_active=True)
        client = Client()
        client.force_login(user)
        with patch("api.mobile_views.get_default_school", return_value=school):
            response = client.post(
                "/api/mobile/driver/trips/123/location/",
                data='{"latitude":-17.8,"longitude":31.0}',
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 400)


class MobileTeacherSyncAssignmentScopeTests(TestCase):
    def test_mobile_teacher_sync_contains_only_assigned_classes_and_learners(self):
        from datetime import date
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.test import Client
        from academics.models import (
            AcademicYear, ClassLevel, ClassSection, Student, Subject,
            TeacherSubjectAssignment,
        )
        from schools.models import Campus, School, SchoolUser

        school = School.objects.create(
            name="Mobile Teacher Scope School",
            subdomain="mobile-teacher-scope",
            email="mobile-teacher-scope@example.test",
            status="active",
        )
        campus = Campus.objects.get(school=school, code="MAIN")
        teacher_user = get_user_model().objects.create_user(
            username="mobile-scoped-teacher", password="test-password",
        )
        teacher = SchoolUser.objects.create(
            user=teacher_user, school=school, role="teacher", is_active=True,
        )
        level = ClassLevel.objects.create(
            school=school, name="Grade 5", education_stage="primary",
        )
        year = AcademicYear.objects.create(
            school=school, campus=campus, name="2026",
            education_stage="primary",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        assigned_class = ClassSection.objects.create(
            school=school, campus=campus, class_level=level,
            academic_year=year, section_name="A",
        )
        unassigned_class = ClassSection.objects.create(
            school=school, campus=campus, class_level=level,
            academic_year=year, section_name="B",
        )
        assigned_subject = Subject.objects.create(
            school=school, name="Mathematics", code="MATH",
        )
        Subject.objects.create(school=school, name="Science", code="SCI")
        TeacherSubjectAssignment.objects.create(
            school=school, teacher=teacher, subject=assigned_subject,
            class_section=assigned_class, academic_year=year,
        )

        learner_ids = []
        for suffix, classroom in (("A", assigned_class), ("B", unassigned_class)):
            learner_user = get_user_model().objects.create_user(
                username=f"mobile-teacher-learner-{suffix}", password="test-password",
            )
            learner_membership = SchoolUser.objects.create(
                user=learner_user, school=school, role="student", is_active=True,
            )
            learner = Student.objects.create(
                user=learner_user, school=school, school_user=learner_membership,
                admission_number=f"MOB-TEACH-{suffix}", gender="F",
                address="Harare", current_class=classroom,
            )
            learner_ids.append(learner.pk)

        client = Client()
        client.force_login(teacher_user)
        with patch("api.mobile_views.get_default_school", return_value=school), patch(
            "api.mobile_views.user_can_access_module", return_value=True
        ), patch("api.mobile_views.has_school_permission", return_value=True), patch(
            "api.mobile_views.active_announcements", return_value=[]
        ):
            response = client.get("/api/mobile/initial-sync/")

        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(
            {item["id"] for item in response.json()["class_sections"]},
            {str(assigned_class.pk)},
        )
        self.assertEqual(
            {item["id"] for item in response.json()["students"]},
            {str(learner_ids[0])},
        )
        self.assertEqual(
            {item["id"] for item in response.json()["subjects"]},
            {str(assigned_subject.pk)},
        )
        self.assertNotIn("fee_invoices", response.json())
