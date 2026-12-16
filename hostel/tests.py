from datetime import date
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from schools.models import School, SchoolUser, Campus, CampusUserAssignment
from academics.models import Student
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation, HostelInspection, HostelIncident


class HostelIntegrityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Boarding School", subdomain="boarding-school", email="boarding@example.com", status="active")
        self.campus = self.school.campuses.get(code="MAIN")
        User = get_user_model()
        self.user = User.objects.create_user(username="boarder-one", password="test-pass")
        self.membership = SchoolUser.objects.create(user=self.user, school=self.school, role="student")
        self.student = Student.objects.create(user=self.user, school=self.school, school_user=self.membership, admission_number="BR-001", gender="M", address="")
        self.building = HostelBuilding.objects.create(school=self.school, campus=self.campus, name="Boys House", code="BH", gender_policy="boys")
        self.room = HostelRoom.objects.create(building=self.building, name="Room 1", capacity=2)
        self.bed = HostelBed.objects.create(room=self.room, bed_number="A")

    def test_building_cannot_use_another_schools_campus(self):
        other = School.objects.create(name="Other Boarding School", subdomain="other-boarding", email="other@example.com", status="active")
        invalid = HostelBuilding(school=self.school, campus=other.campuses.get(code="MAIN"), name="Invalid", code="INV")
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_room_cannot_have_more_beds_than_capacity(self):
        HostelBed.objects.create(room=self.room, bed_number="B")
        with self.assertRaises(ValidationError):
            HostelBed(room=self.room, bed_number="C").save()

    def test_student_cannot_have_two_active_bed_allocations(self):
        BoardingAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, bed=self.bed, start_date=date(2026, 1, 1))
        other_bed = HostelBed.objects.create(room=self.room, bed_number="B")
        duplicate = BoardingAllocation(school=self.school, campus=self.campus, student=self.student, bed=other_bed, start_date=date(2026, 2, 1))
        with self.assertRaises(ValidationError):
            duplicate.save()

    def test_bed_cannot_have_two_active_residents(self):
        BoardingAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, bed=self.bed, start_date=date(2026, 1, 1))
        User = get_user_model()
        user2 = User.objects.create_user(username="boarder-two", password="test-pass")
        membership2 = SchoolUser.objects.create(user=user2, school=self.school, role="student")
        student2 = Student.objects.create(user=user2, school=self.school, school_user=membership2, admission_number="BR-002", gender="M", address="")
        duplicate = BoardingAllocation(school=self.school, campus=self.campus, student=student2, bed=self.bed, start_date=date(2026, 1, 1))
        with self.assertRaises(ValidationError):
            duplicate.save()

    def test_allocation_must_match_building_campus(self):
        other = School.objects.create(name="Other Campus School", subdomain="other-campus-school", email="other-campus@example.com", status="active")
        invalid = BoardingAllocation(school=self.school, campus=other.campuses.get(code="MAIN"), student=self.student, bed=self.bed, start_date=date(2026, 1, 1))
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_boys_house_rejects_female_students(self):
        User = get_user_model()
        female_user = User.objects.create_user(username="boarder-female", password="test-pass")
        membership = SchoolUser.objects.create(user=female_user, school=self.school, role="student")
        female = Student.objects.create(user=female_user, school=self.school, school_user=membership, admission_number="BR-003", gender="F", address="")
        allocation = BoardingAllocation(school=self.school, campus=self.campus, student=female, bed=self.bed, start_date=date(2026, 1, 1))
        with self.assertRaises(ValidationError):
            allocation.save()

    def test_building_with_rooms_cannot_be_moved_to_another_campus(self):
        from schools.models import Campus
        second = Campus.objects.create(school=self.school, name="Second Campus", code="SECOND")
        self.building.campus = second
        with self.assertRaises(ValidationError):
            self.building.save()

    def test_room_with_beds_cannot_be_moved_to_another_building(self):
        other = HostelBuilding.objects.create(school=self.school, campus=self.campus, name="Other House", code="OH")
        self.room.building = other
        with self.assertRaises(ValidationError):
            self.room.save()

    def test_bed_with_active_resident_cannot_be_moved(self):
        BoardingAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, bed=self.bed, start_date=date(2026, 1, 1))
        other = HostelRoom.objects.create(building=self.building, name="Room 2", capacity=2)
        self.bed.room = other
        with self.assertRaises(ValidationError):
            self.bed.save()

    def test_ending_allocation_releases_bed_and_student_for_future_stay(self):
        first = BoardingAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, bed=self.bed, start_date=date(2026, 1, 1))
        first.is_active = False
        first.end_date = date(2026, 6, 1)
        first.save()
        next_stay = BoardingAllocation.objects.create(school=self.school, campus=self.campus, student=self.student, bed=self.bed, start_date=date(2026, 8, 1))
        self.assertTrue(next_stay.is_active)


class HostelOperationsWorkflowTests(HostelIntegrityTests):
    def test_roll_call_entry_must_match_resident_campus(self):
        from .models import HostelRollCall, HostelRollCallEntry
        roll_call = HostelRollCall.objects.create(
            school=self.school, campus=self.campus,
            date=date(2026, 12, 9), session="morning"
        )
        other = School.objects.create(
            name="Other roll call", subdomain="other-roll-call", email="roll@example.com"
        )
        other_campus = other.campuses.get(code="MAIN")
        other_user = get_user_model().objects.create_user(username="other-boarder")
        other_membership = SchoolUser.objects.create(
            user=other_user, school=other, role="student"
        )
        other_student = Student.objects.create(
            user=other_user, school=other, school_user=other_membership,
            admission_number="OTHER-1", gender="M", address=""
        )
        other_building = HostelBuilding.objects.create(
            school=other, campus=other_campus, name="Other", code="OTHER"
        )
        other_room = HostelRoom.objects.create(
            building=other_building, name="Room", capacity=1
        )
        other_bed = HostelBed.objects.create(room=other_room, bed_number="1")
        other_allocation = BoardingAllocation.objects.create(
            school=other, campus=other_campus, student=other_student,
            bed=other_bed, start_date=date(2026, 1, 1)
        )
        invalid = HostelRollCallEntry(roll_call=roll_call, allocation=other_allocation)
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_visitor_cannot_reference_student_from_another_school(self):
        from .models import HostelVisitorLog
        other = School.objects.create(name="Other visitor school", subdomain="other-visitor", email="visitor@example.com")
        other_user = get_user_model().objects.create_user(username="visitor-other-student")
        other_membership = SchoolUser.objects.create(user=other_user, school=other, role="student")
        other_student = Student.objects.create(user=other_user, school=other, school_user=other_membership, admission_number="VIS-1", gender="M", address="")
        visitor = HostelVisitorLog(
            school=self.school, campus=self.campus, visitor_name="Visitor",
            purpose="Visit", checked_in_at="2026-12-09T10:00:00Z", visiting_student=other_student
        )
        with self.assertRaises(ValidationError):
            visitor.save()

    def test_leave_pass_cannot_be_assigned_to_another_school(self):
        from .models import HostelLeavePass
        invalid = HostelLeavePass(
            school=self.school, campus=self.campus, allocation=BoardingAllocation(
                school=self.school, campus=self.campus, student=self.student, bed=self.bed,
                start_date=date(2026, 1, 1)
            ), expected_return_at="2026-12-10T12:00:00Z",
            destination="Home", reason="Family visit"
        )
        invalid.allocation.save()
        invalid.campus = School.objects.create(name="Foreign", subdomain="foreign-pass", email="foreign@example.com").campuses.get(code="MAIN")
        with self.assertRaises(ValidationError):
            invalid.save()

class HostelInspectionAndIncidentTests(HostelIntegrityTests):
    def test_inspection_room_must_belong_to_selected_building(self):
        other_building = HostelBuilding.objects.create(
            school=self.school, campus=self.campus, name="Other House", code="OH"
        )
        other_room = HostelRoom.objects.create(building=other_building, name="Room 2", capacity=1)
        inspection = HostelInspection(
            school=self.school, campus=self.campus, building=self.building,
            room=other_room, inspection_date=date(2026, 12, 9)
        )
        with self.assertRaises(ValidationError):
            inspection.save()

    def test_required_inspection_follow_up_needs_due_date(self):
        inspection = HostelInspection(
            school=self.school, campus=self.campus, building=self.building,
            follow_up_required=True
        )
        with self.assertRaises(ValidationError):
            inspection.save()

    def test_resolved_incident_requires_resolution_timestamp(self):
        incident = HostelIncident(
            school=self.school, campus=self.campus, category="medical",
            severity="medium", occurred_at=timezone.now(),
            description="Student required first aid.", status="resolved"
        )
        with self.assertRaises(ValidationError):
            incident.save()



class CampusScopedAccessTests(TestCase):
    def test_non_admin_scope_contains_only_assigned_campuses(self):
        from types import SimpleNamespace
        from .views import _campuses
        school = School.objects.create(
            name="Campus Scope School", subdomain="campus-scope-hostel",
            email="campus-scope@example.test", status="active",
        )
        first = school.campuses.get(code="MAIN")
        second = Campus.objects.create(school=school, name="North Campus", code="NORTH")
        user = get_user_model().objects.create_user(
            username="campus-scope-hostel", password="test"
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
            name="Unassigned Campus School", subdomain="unassigned-hostel",
            email="unassigned@example.test", status="active",
        )
        user = get_user_model().objects.create_user(
            username="unassigned-hostel", password="test"
        )
        SchoolUser.objects.create(user=user, school=school, role="teacher", is_active=True)
        self.assertFalse(_campuses(SimpleNamespace(user=user), school).exists())


class HostelPostOnlyActionTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="hostel-post-only-user", password="test"
        )
        from django.test import RequestFactory
        self.factory = RequestFactory()

    def test_leave_pass_action_rejects_get_requests(self):
        from . import views
        request = self.factory.get("/hostel/leave-passes/1/approve/")
        request.user = self.user
        response = views.leave_pass_action(request, 1, "approve")
        self.assertEqual(response.status_code, 405)

    def test_visitor_checkout_rejects_get_requests(self):
        from . import views
        request = self.factory.get("/hostel/visitors/1/checkout/")
        request.user = self.user
        response = views.visitor_checkout(request, 1)
        self.assertEqual(response.status_code, 405)

    def test_incident_resolution_rejects_get_requests(self):
        from . import views
        request = self.factory.get("/hostel/incidents/1/resolve/")
        request.user = self.user
        response = views.incident_resolve(request, 1)
        self.assertEqual(response.status_code, 405)


class HostelScreenWorkflowTests(HostelIntegrityTests):
    """Drive the screens an administrator uses, not only the models."""

    def setUp(self):
        super().setUp()
        from core.services import activate_module, ensure_core_modules, install_module
        ensure_core_modules(self.school)
        install_module(school=self.school, module_key="hostel")
        activate_module(school=self.school, module_key="hostel")
        self.admin = get_user_model().objects.create_user(username="hostel-admin")
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin", is_active=True)
        from academics.models import AcademicYear, ClassLevel, ClassSection
        year = AcademicYear.objects.create(school=self.school, campus=self.campus, name="2026", start_date="2026-01-01", end_date="2026-12-01")
        level = ClassLevel.objects.create(school=self.school, name="Form 1", order=1)
        self.section = ClassSection.objects.create(school=self.school, campus=self.campus, academic_year=year, class_level=level, section_name="A")
        Student.objects.filter(pk=self.student.pk).update(current_class=self.section)
        self.client.force_login(self.admin)

    def allocate(self, **changes):
        data = {"campus": self.campus.pk, "student": self.student.pk, "bed": self.bed.pk, "start_date": "2026-01-01"}
        data.update(changes)
        return self.client.post("/hostel/allocations/add/", data)

    def test_student_is_given_a_bed_and_vacates_it(self):
        self.assertEqual(self.allocate().status_code, 302)
        stay = BoardingAllocation.objects.get()
        self.assertEqual((stay.student, stay.bed, stay.school), (self.student, self.bed, self.school))
        self.client.post(f"/hostel/allocations/{stay.pk}/end/")
        stay.refresh_from_db()
        self.assertFalse(stay.is_active)
        self.assertEqual(self.allocate().status_code, 302)

    def test_occupied_bed_is_explained(self):
        self.allocate()
        user = get_user_model().objects.create_user(username="boarder-two")
        member = SchoolUser.objects.create(user=user, school=self.school, role="student")
        second = Student.objects.create(user=user, school=self.school, school_user=member, admission_number="BR-002", gender="M", address="", current_class=self.section)
        response = self.allocate(student=second.pk)
        self.assertContains(response, "This bed is already occupied.")
        self.assertEqual(BoardingAllocation.objects.count(), 1)

    def test_incomplete_allocation_shows_errors_instead_of_failing(self):
        response = self.allocate(student="")
        self.assertContains(response, "This field is required.")

    def test_leave_pass_goes_out_once_at_a_time_and_returns(self):
        from .models import HostelLeavePass
        self.allocate()
        stay = BoardingAllocation.objects.get()
        for _ in range(2):
            response = self.client.post("/hostel/leave-passes/add/", {
                "allocation": stay.pk, "destination": "Home", "reason": "Family",
                "expected_return_at": (timezone.now() + timezone.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"),
            })
            self.assertEqual(response.status_code, 302)
        first, second = HostelLeavePass.objects.order_by("pk")
        for leave_pass in (first, second):
            self.client.post(f"/hostel/leave-passes/{leave_pass.pk}/approve/")
            self.client.post(f"/hostel/leave-passes/{leave_pass.pk}/checkout/")
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((first.status, second.status), ("out", "approved"))
        self.client.post(f"/hostel/leave-passes/{first.pk}/return/")
        first.refresh_from_db()
        self.assertEqual(first.status, "returned")

    def test_visitor_inspection_and_incident_can_be_recorded(self):
        self.allocate()
        stay = BoardingAllocation.objects.get()
        now = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        for path, data in (
            ("visitors", {"visitor_name": "Aunt", "purpose": "Visit", "visiting_student": self.student.pk}),
            ("inspections", {"building": self.building.pk, "room": self.room.pk, "inspection_date": date.today(), "overall_status": "good", "cleanliness": "good", "safety": "good", "maintenance": "good"}),
            ("incidents", {"allocation": stay.pk, "category": "medical", "severity": "low", "occurred_at": now, "description": "Headache"}),
        ):
            with self.subTest(path=path):
                response = self.client.post(f"/hostel/{path}/add/", {"campus": self.campus.pk, **data})
                self.assertEqual(response.status_code, 302)
