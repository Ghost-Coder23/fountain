from django.contrib.auth import get_user_model
from django.test import TestCase

from academics.education_setup import configure_school_education
from academics.models import ClassLevel
from schools.forms import SchoolBrandingForm
from schools.models import School


class SchoolEducationConfigurationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Education Setup School",
            subdomain="education-setup-test",
            email="education@example.test",
            status="active",
        )

    def test_primary_and_secondary_templates_are_seeded(self):
        created = configure_school_education(
            self.school, ["primary", "secondary"]
        )
        self.assertEqual(len(created), 15)
        self.assertTrue(
            ClassLevel.objects.filter(
                school=self.school, education_stage="primary", name="Grade 1"
            ).exists()
        )
        self.assertTrue(
            ClassLevel.objects.filter(
                school=self.school, education_stage="secondary", name="Form 1"
            ).exists()
        )

    def test_existing_custom_levels_are_not_replaced_or_duplicated(self):
        custom = ClassLevel.objects.create(
            school=self.school, name="Year One", education_stage="primary", order=1
        )
        created = configure_school_education(self.school, ["primary"])
        self.assertEqual(created, [])
        custom.refresh_from_db()
        self.assertEqual(custom.name, "Year One")
        self.assertEqual(
            ClassLevel.objects.filter(
                school=self.school, education_stage="primary"
            ).count(),
            1,
        )

    def test_school_settings_requires_at_least_one_education_type(self):
        form = SchoolBrandingForm(
            data={
                "theme_color": self.school.theme_color,
                "motto": "",
                "address": "",
                "phone": "",
                "email": self.school.email,
                "website": "",
                "grading_system": self.school.grading_system,
                "ca_weight": self.school.ca_weight,
                "exam_weight": self.school.exam_weight,
                "education_types": [],
            },
            instance=self.school,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("education_types", form.errors)
