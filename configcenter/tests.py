from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from schools.models import Campus, School, SchoolUser
from .models import SettingDefinition, SettingValue
from .services import coerce_setting_value, get_effective_setting, update_setting


class ConfigurationCentreTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Configuration Test School", subdomain="config-test",
            email="config@example.test", status="active",
        )
        self.campus = self.school.campuses.get(code="MAIN")
        self.admin = get_user_model().objects.create_user(
            username="config-admin", email="admin@example.test", password="test",
        )
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin")
        self.teacher = get_user_model().objects.create_user(
            username="config-teacher", email="teacher@example.test", password="test",
        )
        SchoolUser.objects.create(user=self.teacher, school=self.school, role="teacher")
        self.definition = SettingDefinition.objects.create(
            key="test.example", category="Testing", label="Example",
            value_type="boolean", default_value=False,
            allowed_scopes=["school", "campus", "user"],
            allowed_roles=["admin", "headmaster", "teacher"],
        )

    def test_scope_precedence_platform_school_campus_user(self):
        self.assertEqual(get_effective_setting(
            key=self.definition.key, school=self.school, campus=self.campus, user=self.teacher
        )[0], False)
        SettingValue.objects.create(
            school=self.school, definition=self.definition, value=True, updated_by=self.admin
        )
        self.assertEqual(get_effective_setting(
            key=self.definition.key, school=self.school, campus=self.campus, user=self.teacher
        )[0], True)
        SettingValue.objects.create(
            school=self.school, definition=self.definition, campus=self.campus,
            value=False, updated_by=self.admin,
        )
        self.assertEqual(get_effective_setting(
            key=self.definition.key, school=self.school, campus=self.campus, user=self.teacher
        )[0], False)
        SettingValue.objects.create(
            school=self.school, definition=self.definition, user=self.teacher,
            value=True, updated_by=self.teacher,
        )
        self.assertEqual(get_effective_setting(
            key=self.definition.key, school=self.school, campus=self.campus, user=self.teacher
        )[0], True)

    def test_invalid_typed_value_is_rejected(self):
        with self.assertRaises(ValidationError):
            coerce_setting_value(self.definition, "maybe")

    def test_school_settings_are_restricted_to_admin_roles(self):
        with self.assertRaises(Exception):
            update_setting(
                key=self.definition.key, raw_value="true", school=self.school,
                actor=self.teacher, scope="school",
            )


    def test_configuration_page_and_personal_setting_save(self):
        from django.urls import reverse

        self.client.force_login(self.teacher)
        url = reverse("configcenter:dashboard")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Show AI insights")
        response = self.client.post(url, {
            "key": "workspace.show_ai_insights",
            "scope": "user",
            "value": "false",
            "reason": "Prefer a simpler dashboard",
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SettingValue.objects.filter(
            school=self.school, user=self.teacher,
            definition__key="workspace.show_ai_insights", value=False,
        ).exists())
