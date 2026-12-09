from datetime import date
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from schools.models import School, SchoolUser
from academics.models import Student
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation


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
