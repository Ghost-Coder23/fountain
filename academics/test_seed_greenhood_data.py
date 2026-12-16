from django.core.management import call_command
from django.test import TestCase
from io import StringIO

from academics.models import AcademicYear, ClassSection, Student
from schools.models import School


class SeedGreenhoodDataTests(TestCase):
    def test_command_seeds_the_default_campus_and_can_be_repeated(self):
        school = School.objects.create(
            name="Greenwood Academy", subdomain="greenwood", email="g@example.test", status="active",
        )
        for _ in range(2):
            call_command("seed_greenhood_data", stdout=StringIO())
        campus = school.campuses.get(is_default=True)
        self.assertEqual(AcademicYear.objects.get().campus, campus)
        self.assertEqual(ClassSection.objects.filter(campus=campus).count(), 8)
        self.assertEqual(Student.objects.filter(school=school).count(), 95)
