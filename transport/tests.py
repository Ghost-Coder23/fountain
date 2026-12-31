from datetime import date
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from schools.models import School, SchoolUser, Campus, CampusUserAssignment
from .models import TransportDriver, TransportVehicle, TransportRoute, RouteStop, StudentTransportAllocation, VehicleMaintenance, TransportIncident, TransportFeeSchedule, TransportFeeCharge
from academics.models import Student, ParentStudentLink
from fees.models import FeeInvoice


class TransportIntegrityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Transport School", subdomain="transport-school", email="transport@example.com", status="active")
        self.campus = self.school.campuses.get(code="MAIN")
        User = get_user_model()
        self.student_user = User.objects.create_user(username="transport-student", password="test-pass")
        self.student_membership = SchoolUser.objects.create(user=self.student_user, school=self.school, role="student")
        self.student = Student.objects.create(user=self.student_user, school=self.school, school_user=self.student_membership, admission_number="TR-001", gender="M", address="")
        self.vehicle = TransportVehicle.objects.create(school=self.school, campus=self.campus, registration_number="ABC 123", capacity=1)
        self.driver = TransportDriver.objects.create(school=self.school, campus=self.campus, name="Test Driver", phone="0770000000", licence_number="DL-001")
        self.route = TransportRoute.objects.create(school=self.school, campus=self.campus, name="Town route", code="TOWN", vehicle=self.vehicle, driver=self.driver)
        self.pickup = RouteStop.objects.create(route=self.route, name="Town centre", sequence=1)
        self.dropoff = RouteStop.objects.create(route=self.route, name="School", sequence=2)

    def test_vehicle_capacity_must_be_positive(self):
        vehicle = TransportVehicle(school=self.school, campus=self.campus, registration_number="ZERO", capacity=0)
        with self.assertRaises(ValidationError):
            vehicle.save()

    def test_student_cannot_be_allocated_twice(self):
        StudentTransportAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff, start_date="2026-01-01")
        duplicate = StudentTransportAllocation(school=self.school, campus=self.campus, student=self.student, route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff, start_date="2026-02-01")
        with self.assertRaises(ValidationError):
            duplicate.save()

    def test_route_passenger_capacity_is_enforced(self):
        StudentTransportAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff, start_date="2026-01-01")
        User = get_user_model()
        second_user = User.objects.create_user(username="transport-student-2", password="test-pass")
        second_membership = SchoolUser.objects.create(user=second_user, school=self.school, role="student")
        second_student = Student.objects.create(user=second_user, school=self.school, school_user=second_membership, admission_number="TR-002", gender="F", address="")
        allocation = StudentTransportAllocation(school=self.school, campus=self.campus, student=second_student, route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff, start_date="2026-01-01")
        with self.assertRaises(ValidationError):
            allocation.save()

    def test_route_cannot_use_another_schools_vehicle(self):
        other_school = School.objects.create(name="Other School", subdomain="other-transport", email="other@example.com", status="active")
        other_campus = other_school.campuses.get(code="MAIN")
        other_vehicle = TransportVehicle.objects.create(school=other_school, campus=other_campus, registration_number="XYZ 987", capacity=12)
        route = TransportRoute(school=self.school, campus=self.campus, name="Invalid route", code="BAD", vehicle=other_vehicle)
        with self.assertRaises(ValidationError):
            route.save()

    def test_vehicle_cannot_be_assigned_to_two_active_routes(self):
        other = TransportRoute(school=self.school, campus=self.campus, name="Second route", code="SECOND", vehicle=self.vehicle)
        with self.assertRaises(ValidationError):
            other.save()

    def test_driver_cannot_be_assigned_to_two_active_routes(self):
        other_vehicle = TransportVehicle.objects.create(school=self.school, campus=self.campus, registration_number="DEF 456", capacity=10)
        other = TransportRoute(school=self.school, campus=self.campus, name="Second route", code="SECOND", vehicle=other_vehicle, driver=self.driver)
        with self.assertRaises(ValidationError):
            other.save()

    def test_route_cannot_be_deactivated_with_active_allocations(self):
        StudentTransportAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff, start_date="2026-01-01")
        self.route.is_active = False
        with self.assertRaises(ValidationError):
            self.route.save()


class TransportRunWorkflowTests(TransportIntegrityTests):
    def test_run_must_match_route_campus(self):
        from .models import TransportRun
        other_school = School.objects.create(name="Other run school", subdomain="other-run-school", email="run@example.com")
        run = TransportRun(school=self.school, campus=other_school.campuses.get(code="MAIN"), route=self.route, service_date="2026-12-09", direction="pickup")
        with self.assertRaises(ValidationError):
            run.save()

    def test_run_cannot_be_completed_without_start_and_arrival(self):
        from .models import TransportRun
        run = TransportRun(school=self.school, campus=self.campus, route=self.route, service_date="2026-12-09", direction="pickup", status="completed")
        with self.assertRaises(ValidationError):
            run.save()

    def test_attendance_must_match_run_route(self):
        from .models import TransportRun, TransportRunAttendance
        run = TransportRun.objects.create(school=self.school, campus=self.campus, route=self.route, service_date="2026-12-09", direction="pickup")
        other_vehicle = TransportVehicle.objects.create(school=self.school, campus=self.campus, registration_number="OTHER 1", capacity=5)
        other_driver = TransportDriver.objects.create(school=self.school, campus=self.campus, name="Other Driver", phone="0770000001", licence_number="DL-OTHER")
        other_route = TransportRoute.objects.create(school=self.school, campus=self.campus, name="Other", code="OTHER", vehicle=other_vehicle, driver=other_driver)
        other_pickup = RouteStop.objects.create(route=other_route, name="Start", sequence=1)
        other_dropoff = RouteStop.objects.create(route=other_route, name="End", sequence=2)
        allocation = StudentTransportAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, route=other_route, pickup_stop=other_pickup, dropoff_stop=other_dropoff, start_date="2026-01-01")
        record = TransportRunAttendance(run=run, allocation=allocation, status="picked_up")
        with self.assertRaises(ValidationError):
            record.save()

class TransportMaintenanceIncidentTests(TransportIntegrityTests):
    def test_maintenance_vehicle_must_match_school_and_campus(self):
        other = School.objects.create(name="Other Fleet", subdomain="other-fleet", email="fleet@example.com")
        record = VehicleMaintenance(
            school=self.school, campus=self.campus, vehicle=TransportVehicle.objects.create(
                school=other, campus=other.campuses.get(code="MAIN"),
                registration_number="OTHER-1", capacity=10
            ),
            service_type="Oil service", scheduled_date="2026-12-20"
        )
        with self.assertRaises(ValidationError):
            record.save()

    def test_completed_maintenance_requires_completion_date(self):
        record = VehicleMaintenance(
            school=self.school, campus=self.campus, vehicle=self.vehicle,
            service_type="Brake inspection", scheduled_date="2026-12-09",
            status="completed"
        )
        with self.assertRaises(ValidationError):
            record.save()

    def test_transport_incident_route_must_match_campus(self):
        other = School.objects.create(name="Other Route School", subdomain="other-route-school", email="route@example.com")
        campus = other.campuses.get(code="MAIN")
        vehicle = TransportVehicle.objects.create(school=other, campus=campus, registration_number="OTH-2", capacity=10)
        driver = TransportDriver.objects.create(school=other, campus=campus, name="Other Driver", phone="0771111111", licence_number="OTH-DL")
        route = TransportRoute.objects.create(school=other, campus=campus, name="Other route", code="OTHER", vehicle=vehicle, driver=driver)
        incident = TransportIncident(
            school=self.school, campus=self.campus, route=route,
            category="breakdown", severity="high", occurred_at=timezone.now(),
            description="Vehicle stopped unexpectedly."
        )
        with self.assertRaises(ValidationError):
            incident.save()



class CampusScopedAccessTests(TestCase):
    def test_non_admin_scope_contains_only_assigned_campuses(self):
        from types import SimpleNamespace
        from .views import _campuses
        school = School.objects.create(
            name="Campus Scope School", subdomain="campus-scope-transport",
            email="campus-scope@example.test", status="active",
        )
        first = school.campuses.get(code="MAIN")
        second = Campus.objects.create(school=school, name="North Campus", code="NORTH")
        user = get_user_model().objects.create_user(
            username="campus-scope-transport", password="test"
        )
        membership = SchoolUser.objects.create(
            user=user, school=school, role="teacher", is_active=True
        )
        CampusUserAssignment.objects.create(
            school_user=membership, campus=first, role="teacher", is_active=True
        )
        request = SimpleNamespace(user=user)
        self.assertEqual(
            set(_campuses(request, school).values_list("pk", flat=True)),
            {first.pk},
        )
        self.assertNotIn(second.pk, set(_campuses(request, school).values_list("pk", flat=True)))

    def test_non_admin_without_assignment_sees_no_campuses(self):
        from types import SimpleNamespace
        from .views import _campuses
        school = School.objects.create(
            name="Unassigned Campus School", subdomain="unassigned-transport",
            email="unassigned@example.test", status="active",
        )
        user = get_user_model().objects.create_user(
            username="unassigned-transport", password="test"
        )
        SchoolUser.objects.create(user=user, school=school, role="teacher", is_active=True)
        self.assertFalse(_campuses(SimpleNamespace(user=user), school).exists())



class TransportViewWorkflowTests(TransportIntegrityTests):
    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        self.admin_user = get_user_model().objects.create_user(
            username="transport-admin", password="test-pass"
        )
        self.admin_membership = SchoolUser.objects.create(
            user=self.admin_user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.admin_user)
        parent_user = get_user_model().objects.create_user(
            username="transport-journey-guardian", password="test-pass"
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=self.student
        )
        self.parent_user = parent_user
        self.school_patch = patch("transport.views._school", return_value=self.school)
        self.campus_patch = patch(
            "transport.views._campuses",
            return_value=Campus.objects.filter(school=self.school, is_active=True),
        )
        self.middleware_school_patch = patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        )
        self.middleware_access_patch = patch(
            "core.module_access_middleware.user_can_access_module", return_value=True
        )
        for mocked in (
            self.school_patch, self.campus_patch,
            self.middleware_school_patch, self.middleware_access_patch,
        ):
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_daily_transport_run_can_be_started_marked_and_completed(self):
        from django.urls import reverse
        from .models import TransportRun, TransportRunAttendance
        response = self.client.post(
            reverse("transport:run_add"),
            {"route": self.route.pk, "service_date": "2026-12-12",
             "direction": "pickup", "notes": "Morning service"},
        )
        self.assertEqual(response.status_code, 302)
        run = TransportRun.objects.get(route=self.route, service_date="2026-12-12")
        response = self.client.get(reverse("transport:run_start", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 405)
        response = self.client.post(reverse("transport:run_start", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 302)
        run.refresh_from_db()
        self.assertEqual(run.status, "in_progress")
        response = self.client.post(
            reverse("transport:run_detail", kwargs={"pk": run.pk}),
            {"allocation_id": self._allocate_student().pk, "status": "picked_up", "notes": ""},
        )
        self.assertEqual(
            response.status_code, 302,
            str(response.context["attendance_form"].errors) if response.context else "No response context",
        )
        self.assertEqual(
            TransportRunAttendance.objects.get(run=run).status, "picked_up"
        )
        from notifications.models import Notification
        self.assertEqual(
            Notification.objects.filter(school=self.school, recipient=self.parent_user).count(), 1
        )
        response = self.client.post(
            reverse("transport:run_complete", kwargs={"pk": run.pk})
        )
        self.assertEqual(response.status_code, 302)
        run.refresh_from_db()
        self.assertEqual(run.status, "completed")
        self.assertIsNotNone(run.completed_at)

    def _allocate_student(self):
        from .models import StudentTransportAllocation
        return StudentTransportAllocation.objects.get_or_create(
            school=self.school, campus=self.campus, student=self.student,
            route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff,
            start_date="2026-12-01",
        )[0]

    def test_serious_transport_incident_notifies_only_the_linked_guardian(self):
        from django.urls import reverse
        from notifications.models import Notification
        allocation = self._allocate_student()
        parent_user = self.parent_user
        response = self.client.post(
            reverse("transport:incident_add"),
            {
                "campus": self.campus.pk, "route": self.route.pk,
                "run": "", "allocation": allocation.pk,
                "category": "accident", "severity": "critical",
                "occurred_at": "2026-12-12T10:00",
                "location": "School road", "description": "Test incident",
                "immediate_action": "School contacted emergency services",
            },
        )
        self.assertEqual(
            response.status_code, 302,
            str(response.context["form"].errors) if response.context else "No response context",
        )
        notice = Notification.objects.get(school=self.school, recipient=parent_user)
        self.assertEqual(notice.notification_type, "warning")
        self.assertIn("contact the school office", notice.message)
        staff_notice = Notification.objects.get(
            school=self.school, recipient=self.admin_user,
            title="Transport incident recorded",
        )
        self.assertEqual(staff_notice.notification_type, "warning")
        self.assertIn("Review the incident register", staff_notice.message)

    def test_maintenance_and_incident_records_are_not_open_to_teacher_role(self):
        from django.urls import reverse
        teacher = get_user_model().objects.create_user(
            username="transport-teacher", password="test-pass"
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True
        )
        self.client.force_login(teacher)
        response = self.client.get(reverse("transport:maintenance"))
        self.assertEqual(response.status_code, 403)
        response = self.client.get(reverse("transport:incidents"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_open_transport_operations_pages(self):
        from django.urls import reverse
        for name in (
            "transport:dashboard", "transport:drivers", "transport:vehicles",
            "transport:routes", "transport:allocations", "transport:runs",
            "transport:maintenance", "transport:incidents",
        ):
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)



class TransportPermissionActionTests(TestCase):
    def test_transport_trip_state_transitions_use_edit_permission(self):
        from types import SimpleNamespace
        from core.module_access_middleware import permission_action_for_request
        for route_name in ("run_start", "run_complete", "run_cancel", "maintenance_complete"):
            request = SimpleNamespace(
                resolver_match=SimpleNamespace(
                    url_name=route_name, app_names=["transport"], kwargs={}
                ),
                method="POST",
            )
            with self.subTest(route_name=route_name):
                self.assertEqual(permission_action_for_request(request), "edit")



class TransportFeeWorkflowTests(TransportIntegrityTests):
    def setUp(self):
        super().setUp()
        from unittest.mock import patch
        self.admin_user = get_user_model().objects.create_user(
            username="transport-fee-admin", password="test-pass"
        )
        self.admin_membership = SchoolUser.objects.create(
            user=self.admin_user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.admin_user)
        self.patches = [
            patch("transport.views._school", return_value=self.school),
            patch("transport.views.get_default_school", return_value=self.school),
            patch(
                "transport.views._campuses",
                return_value=Campus.objects.filter(school=self.school, is_active=True),
            ),
            patch("transport.views.user_can_access_module", return_value=True),
            patch("core.module_access_middleware.get_default_school", return_value=self.school),
            patch("core.module_access_middleware.user_can_access_module", return_value=True),
        ]
        for mocked in self.patches:
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_fee_schedule_generates_prorated_student_invoice_once(self):
        from django.urls import reverse
        response = self.client.post(
            reverse("transport:fee_schedule_add"),
            {
                "route": self.route.pk, "amount": "100.00", "currency": "USD",
                "effective_from": "2026-12-01", "effective_to": "",
                "due_day": "5", "prorate_partial_months": "on", "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        schedule = TransportFeeSchedule.objects.get(route=self.route)
        allocation = StudentTransportAllocation.objects.create(
            school=self.school, campus=self.campus, student=self.student,
            route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff,
            start_date=date(2026, 12, 16),
        )
        response = self.client.post(
            reverse("transport:fee_invoices_generate"),
            {"month": "12", "year": "2026"},
        )
        self.assertEqual(response.status_code, 302)
        invoice = FeeInvoice.objects.get(school=self.school, student=self.student)
        self.assertEqual(invoice.billing_month, 12)
        self.assertEqual(invoice.billing_year, 2026)
        self.assertEqual(invoice.currency, "USD")
        self.assertEqual(invoice.amount, Decimal("51.61"))
        charge = TransportFeeCharge.objects.get(allocation=allocation)
        self.assertEqual(charge.schedule, schedule)
        self.assertEqual(charge.invoice, invoice)
        self.assertEqual(charge.period_start, date(2026, 12, 1))

        self.client.post(
            reverse("transport:fee_invoices_generate"),
            {"month": "12", "year": "2026"},
        )
        self.assertEqual(FeeInvoice.objects.filter(school=self.school, student=self.student).count(), 1)
        self.assertEqual(TransportFeeCharge.objects.filter(allocation=allocation).count(), 1)
        schedule.amount = Decimal("120.00")
        with self.assertRaises(ValidationError):
            schedule.save()
        charge.amount = Decimal("60.00")
        with self.assertRaises(ValidationError):
            charge.save()
        with self.assertRaises(ValidationError):
            charge.delete()
        with self.assertRaises(ValidationError):
            TransportFeeCharge.objects.filter(pk=charge.pk).update(amount=Decimal("60.00"))
        with self.assertRaises(ValidationError):
            TransportFeeCharge.objects.filter(pk=charge.pk).delete()
        with self.assertRaises(ValidationError):
            TransportFeeSchedule.objects.filter(pk=schedule.pk).update(amount=Decimal("120.00"))
        with self.assertRaises(ValidationError):
            TransportFeeSchedule.objects.filter(pk=schedule.pk).delete()
        with self.assertRaises(ValidationError):
            schedule.delete()

    def test_sequential_fee_schedule_versions_can_both_bill_one_month(self):
        from django.urls import reverse
        allocation = StudentTransportAllocation.objects.create(
            school=self.school, campus=self.campus, student=self.student,
            route=self.route, pickup_stop=self.pickup, dropoff_stop=self.dropoff,
            start_date=date(2026, 12, 1),
        )
        TransportFeeSchedule.objects.create(
            school=self.school, route=self.route, amount=Decimal("100.00"),
            currency="USD", effective_from=date(2026, 12, 1),
            effective_to=date(2026, 12, 15), created_by=self.admin_membership,
        )
        TransportFeeSchedule.objects.create(
            school=self.school, route=self.route, amount=Decimal("120.00"),
            currency="USD", effective_from=date(2026, 12, 16),
            created_by=self.admin_membership,
        )
        response = self.client.post(
            reverse("transport:fee_invoices_generate"),
            {"month": "12", "year": "2026"},
        )
        self.assertEqual(response.status_code, 302)
        charges = TransportFeeCharge.objects.filter(allocation=allocation).order_by("period_start", "schedule__effective_from")
        self.assertEqual(charges.count(), 2)
        self.assertEqual(
            sorted(charges.values_list("amount", flat=True)),
            [Decimal("48.39"), Decimal("61.94")],
        )
        self.client.post(
            reverse("transport:fee_invoices_generate"),
            {"month": "12", "year": "2026"},
        )
        self.assertEqual(TransportFeeCharge.objects.filter(allocation=allocation).count(), 2)

    def test_central_bursar_can_access_transport_billing_through_fees_permission(self):
        from django.urls import reverse
        bursar_user = get_user_model().objects.create_user(
            username="transport-fee-bursar", password="test-pass"
        )
        bursar_membership = SchoolUser.objects.create(
            user=bursar_user, school=self.school, role="central_bursar", is_active=True
        )
        CampusUserAssignment.objects.create(
            school_user=bursar_membership, campus=self.campus, role="bursar", is_active=True
        )
        self.client.force_login(bursar_user)
        response = self.client.get(reverse("transport:fee_schedules"))
        self.assertEqual(response.status_code, 200)

    def test_overlapping_active_route_fee_schedules_are_rejected(self):
        TransportFeeSchedule.objects.create(
            school=self.school, route=self.route, amount=Decimal("100.00"),
            currency="USD", effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 31), created_by=self.admin_membership,
        )
        overlapping = TransportFeeSchedule(
            school=self.school, route=self.route, amount=Decimal("120.00"),
            currency="USD", effective_from=date(2026, 6, 1),
            created_by=self.admin_membership,
        )
        with self.assertRaises(ValidationError):
            overlapping.save()


class TransportScreenWorkflowTests(TransportIntegrityTests):
    """Drive the screens an administrator uses, not only the models."""

    def setUp(self):
        super().setUp()
        from core.services import activate_module, ensure_core_modules, install_module
        ensure_core_modules(self.school)
        # Transport depends on Students for learner allocations and parent links.
        # Test the real module lifecycle in dependency order rather than bypassing it.
        activate_module(school=self.school, module_key="students")
        # Transport requires the core Students module; provision the dependency
        # explicitly so these workflow tests exercise the real module lifecycle.
        install_module(school=self.school, module_key="students")
        activate_module(school=self.school, module_key="students")
        install_module(school=self.school, module_key="transport")
        activate_module(school=self.school, module_key="transport")
        self.admin = get_user_model().objects.create_user(username="transport-screen-admin")
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin", is_active=True)
        from academics.models import AcademicYear, ClassLevel, ClassSection
        year = AcademicYear.objects.create(school=self.school, campus=self.campus, name="2026", start_date="2026-01-01", end_date="2026-12-01")
        level = ClassLevel.objects.create(school=self.school, name="Form 1", order=1)
        self.section = ClassSection.objects.create(school=self.school, campus=self.campus, academic_year=year, class_level=level, section_name="A")
        Student.objects.filter(pk=self.student.pk).update(current_class=self.section)
        self.client.force_login(self.admin)

    def allocate(self, **changes):
        data = {"campus": self.campus.pk, "student": self.student.pk, "route": self.route.pk, "pickup_stop": self.pickup.pk, "dropoff_stop": self.dropoff.pk, "start_date": "2026-01-01"}
        data.update(changes)
        return self.client.post("/transport/allocations/add/", data)

    def test_duplicates_are_explained_on_the_form(self):
        campus = self.campus.pk
        for path, data in (
            ("vehicles/add/", {"campus": campus, "registration_number": "ABC 123", "capacity": 10, "status": "available"}),
            ("drivers/add/", {"campus": campus, "name": "Other", "phone": "077", "licence_number": "DL-001", "is_active": "on"}),
            ("routes/add/", {"campus": campus, "name": "Other", "code": "TOWN", "is_active": "on"}),
            (f"routes/{self.route.pk}/stops/add/", {"name": "School", "sequence": 3}),
        ):
            with self.subTest(path=path):
                response = self.client.post(f"/transport/{path}", data)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)

    def test_route_map_displays_only_coordinate_enabled_stops_in_campus_scope(self):
        from django.urls import reverse
        from .models import RouteStop
        RouteStop.objects.filter(pk=self.pickup.pk).update(latitude="-17.8252", longitude="31.0335")
        response = self.client.get(reverse("transport:route_map", kwargs={"pk": self.route.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "transport-route-map")
        self.assertContains(response, "transport-route-stops")
        self.assertEqual(response.context["mapped_stop_count"], 1)

    def test_allocation_without_a_stop_is_explained(self):
        response = self.allocate(pickup_stop="")
        self.assertEqual(response.status_code, 200)
        self.assertIn("pickup_stop", response.context["form"].errors)

    def test_allocation_can_be_ended_after_the_student_changes_campus(self):
        from academics.models import AcademicYear, ClassSection
        self.assertEqual(self.allocate().status_code, 302)
        north = Campus.objects.create(school=self.school, name="North", code="NORTH")
        year = AcademicYear.objects.create(school=self.school, campus=north, name="2026", start_date="2026-01-01", end_date="2026-12-01")
        section = ClassSection.objects.create(school=self.school, campus=north, academic_year=year, class_level=self.section.class_level, section_name="A")
        Student.objects.filter(pk=self.student.pk).update(current_class=section)
        allocation = StudentTransportAllocation.objects.get()
        self.assertEqual(self.client.post(f"/transport/allocations/{allocation.pk}/end/").status_code, 302)
        allocation.refresh_from_db()
        self.assertFalse(allocation.is_active)


class TripProgressTrackingTests(TransportViewWorkflowTests):
    def setUp(self):
        super().setUp()
        from core.services import install_module, activate_module
        from unittest.mock import patch
        # Transport depends on Students; satisfy the production module lifecycle.
        install_module(school=self.school, module_key="students")
        activate_module(school=self.school, module_key="students")
        install_module(school=self.school, module_key="transport")
        activate_module(school=self.school, module_key="transport")
        self.default_school_patch = patch("transport.views.get_default_school", return_value=self.school)
        self.default_school_patch.start()
        self.addCleanup(self.default_school_patch.stop)

    def test_transport_admin_can_provision_and_revoke_vehicle_tracker(self):
        from django.urls import reverse
        from .models import TransportTrackingDevice
        import hashlib
        response = self.client.post(reverse("transport:tracking_devices"), {
            "name": "Main bus GPS", "vehicle": self.vehicle.pk,
        })
        self.assertEqual(response.status_code, 200)
        token = response.context["new_token"]
        self.assertTrue(token)
        device = TransportTrackingDevice.objects.get(vehicle=self.vehicle)
        self.assertEqual(device.token_digest, hashlib.sha256(token.encode()).hexdigest())
        self.assertNotEqual(device.token_digest, token)
        revoked = self.client.post(reverse("transport:tracking_device_revoke", kwargs={"pk": device.pk}))
        self.assertEqual(revoked.status_code, 302)
        device.refresh_from_db()
        self.assertFalse(device.is_active)

    def _active_run(self):
        from .models import TransportRun
        return TransportRun.objects.create(school=self.school, campus=self.campus,
            route=self.route, service_date=timezone.localdate(), direction="pickup",
            status="in_progress", started_at=timezone.now())

    def test_only_assigned_driver_can_submit_phone_gps(self):
        import json
        from django.urls import reverse
        from .models import TransportDriver, TransportLocationPing
        driver_user = get_user_model().objects.create_user(username="gps-assigned-driver", password="test-pass")
        SchoolUser.objects.create(user=driver_user, school=self.school, role="teacher", is_active=True)
        TransportDriver.objects.filter(pk=self.driver.pk).update(user=driver_user)
        run = self._active_run()
        self.client.force_login(driver_user)
        response = self.client.post(reverse("transport:driver_location_update", kwargs={"pk": run.pk}),
            data=json.dumps({"latitude": "-17.8252", "longitude": "31.0335"}), content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(TransportLocationPing.objects.get(run=run).source, "driver_phone")
        self.client.force_login(self.admin_user)
        denied = self.client.post(reverse("transport:driver_location_update", kwargs={"pk": run.pk}),
            data=json.dumps({"latitude": "-17.8252", "longitude": "31.0335"}), content_type="application/json")
        self.assertEqual(denied.status_code, 403)

    def test_vehicle_device_token_is_required_and_scoped_to_its_active_vehicle_trip(self):
        import hashlib, json
        from django.test import Client
        from .models import TransportTrackingDevice, TransportLocationPing
        run = self._active_run()
        token = "test-device-secret-token"
        device = TransportTrackingDevice.objects.create(school=self.school, campus=self.campus,
            vehicle=self.vehicle, name="Test GPS unit", token_digest=hashlib.sha256(token.encode()).hexdigest())
        client = Client()
        payload = json.dumps({"latitude": "-17.8252", "longitude": "31.0335"})
        self.assertEqual(client.post("/transport/api/gps/location/", data=payload,
            content_type="application/json").status_code, 401)
        response = client.post("/transport/api/gps/location/", data=payload,
            content_type="application/json", HTTP_X_TRANSPORT_DEVICE_TOKEN=token)
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(TransportLocationPing.objects.get(run=run).source, "vehicle_device")
        device.refresh_from_db()
        self.assertIsNotNone(device.last_seen_at)

    def test_android_tracker_token_can_submit_backup_phone_source(self):
        import hashlib, json
        from django.test import Client
        from .models import TransportTrackingDevice, TransportLocationPing
        run = self._active_run()
        token = "android-driver-backup-token"
        TransportTrackingDevice.objects.create(
            school=self.school, campus=self.campus, vehicle=self.vehicle,
            name="Android backup", token_digest=hashlib.sha256(token.encode()).hexdigest(),
        )
        response = Client().post(
            "/transport/api/gps/location/",
            data=json.dumps({"latitude": "-17.8252", "longitude": "31.0335"}),
            content_type="application/json",
            HTTP_X_TRANSPORT_DEVICE_TOKEN=token,
            HTTP_X_TRANSPORT_SOURCE="driver_phone",
        )
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(TransportLocationPing.objects.get(run=run).source, "driver_phone")

    def test_location_feed_returns_latest_position_within_campus_scope(self):
        from django.urls import reverse
        from .models import TransportLocationPing
        run = self._active_run()
        TransportLocationPing.objects.create(school=self.school, campus=self.campus, run=run,
            vehicle=self.vehicle, source="driver_phone", latitude="-17.8252",
            longitude="31.0335", recorded_at=timezone.now())
        response = self.client.get(reverse("transport:run_location_feed", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["latest"]["source"], "Driver smartphone")
        self.assertEqual(response.json()["vehicle"], self.vehicle.registration_number)


    def test_vehicle_tracker_is_primary_and_driver_phone_is_automatic_fallback(self):
        from datetime import timedelta
        from django.urls import reverse
        from .models import TransportLocationPing
        run = self._active_run()
        now = timezone.now()
        # The dedicated tracker is stale, so the fresh phone signal is selected.
        TransportLocationPing.objects.create(
            school=self.school, campus=self.campus, run=run, vehicle=self.vehicle,
            source="vehicle_device", latitude="-17.8200", longitude="31.0300",
            recorded_at=now - timedelta(minutes=3),
        )
        TransportLocationPing.objects.create(
            school=self.school, campus=self.campus, run=run, vehicle=self.vehicle,
            source="driver_phone", latitude="-17.8252", longitude="31.0335",
            recorded_at=now,
        )
        response = self.client.get(reverse("transport:run_location_feed", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "live")
        self.assertEqual(response.json()["selected_source"], "driver_phone")
        self.assertEqual(response.json()["latest"]["source"], "Driver smartphone")

    def test_fresh_vehicle_tracker_takes_priority_over_driver_phone(self):
        from django.urls import reverse
        from .models import TransportLocationPing
        run = self._active_run()
        now = timezone.now()
        TransportLocationPing.objects.create(
            school=self.school, campus=self.campus, run=run, vehicle=self.vehicle,
            source="driver_phone", latitude="-17.8252", longitude="31.0335",
            recorded_at=now,
        )
        TransportLocationPing.objects.create(
            school=self.school, campus=self.campus, run=run, vehicle=self.vehicle,
            source="vehicle_device", latitude="-17.8200", longitude="31.0300",
            recorded_at=now,
        )
        response = self.client.get(reverse("transport:run_location_feed", kwargs={"pk": run.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["selected_source"], "vehicle_device")
        self.assertEqual(response.json()["latest"]["source"], "Vehicle GPS device")

    def test_parent_cannot_open_trip_that_does_not_carry_a_linked_child(self):
        from django.urls import reverse
        from .models import TransportDriver, TransportVehicle, TransportRoute, RouteStop, StudentTransportAllocation, TransportRun
        other_vehicle = TransportVehicle.objects.create(
            school=self.school, campus=self.campus, registration_number="OTHER-BUS",
            capacity=10,
        )
        other_driver = TransportDriver.objects.create(
            school=self.school, campus=self.campus, name="Other Driver",
            phone="0770000099", licence_number="DL-OTHER-TRIP",
        )
        other_route = TransportRoute.objects.create(
            school=self.school, campus=self.campus, name="Other route",
            code="OTHER-TRIP", vehicle=other_vehicle, driver=other_driver,
        )
        pickup = RouteStop.objects.create(route=other_route, name="Other pickup", sequence=1)
        dropoff = RouteStop.objects.create(route=other_route, name="Other school", sequence=2)
        other_user = get_user_model().objects.create_user(username="unlinked-transport-learner")
        other_membership = SchoolUser.objects.create(user=other_user, school=self.school, role="student")
        other_student = Student.objects.create(
            user=other_user, school=self.school, school_user=other_membership,
            admission_number="UNLINKED-TR", gender="F", address="",
        )
        StudentTransportAllocation.objects.create(
            school=self.school, campus=self.campus, student=other_student,
            route=other_route, pickup_stop=pickup, dropoff_stop=dropoff,
            start_date=timezone.localdate(),
        )
        other_run = TransportRun.objects.create(
            school=self.school, campus=self.campus, route=other_route,
            service_date=timezone.localdate(), direction="pickup",
            status="in_progress", started_at=timezone.now(),
        )
        from unittest.mock import patch
        from core.services import install_module, activate_module
        install_module(school=self.school, module_key="transport")
        activate_module(school=self.school, module_key="transport")
        install_module(school=self.school, module_key="portals")
        activate_module(school=self.school, module_key="portals")
        with patch("transport.views.get_default_school", return_value=self.school), patch("core.services.portal_is_enabled_for_role", return_value=True):
            self.client.force_login(self.parent_user)
            response = self.client.get(reverse("transport:parent_run_location_feed", kwargs={"pk": other_run.pk}))
        self.assertEqual(response.status_code, 404)
