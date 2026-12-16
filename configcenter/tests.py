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


    def test_module_settings_are_isolated_to_the_selected_application(self):
        from django.urls import reverse
        from core.models import ModuleDefinition

        accounting_module, _ = ModuleDefinition.objects.get_or_create(
            key="accounting",
            defaults={"name": "Full Accounting", "app_label": "finance", "category": "finance", "icon": "bank"},
        )
        from core.models import SchoolModule
        SchoolModule.objects.create(
            school=self.school, module=accounting_module,
            is_installed=True, is_enabled=True,
        )
        accounting_setting = SettingDefinition.objects.create(
            key="accounting.test_setting", module_key="accounting",
            category="Accounting", label="Accounting-specific setting",
            value_type="boolean", default_value=True,
            allowed_scopes=["school"], allowed_roles=["admin"],
        )
        SettingDefinition.objects.create(
            key="fees.test_setting", module_key="fees",
            category="Fees", label="Fees-only setting",
            value_type="boolean", default_value=False,
            allowed_scopes=["school"], allowed_roles=["admin"],
        )
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("configcenter:module_settings", kwargs={"module_key": "accounting"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Accounting-specific setting")
        self.assertNotContains(response, "Fees-only setting")
        response = self.client.post(
            reverse("configcenter:module_settings", kwargs={"module_key": "accounting"}),
            {"key": accounting_setting.key, "scope": "school", "value": "false"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/settings/modules/accounting/", response.url)
        self.assertTrue(SettingValue.objects.filter(
            school=self.school, definition=accounting_setting, value=False
        ).exists())


    def test_sidebar_shows_only_current_application_with_icon_navigation(self):
        from django.test import RequestFactory
        from django.urls import resolve, reverse
        from core.models import ModuleDefinition, SchoolModule
        from schools.context_processors import school_context

        accounting, _ = ModuleDefinition.objects.get_or_create(
            key="accounting",
            defaults={"name": "Full Accounting", "app_label": "finance", "category": "finance", "icon": "calculator"},
        )
        fees, _ = ModuleDefinition.objects.get_or_create(
            key="fees",
            defaults={"name": "Fees", "app_label": "fees", "category": "finance", "icon": "wallet2"},
        )
        SchoolModule.objects.create(
            school=self.school, module=accounting,
            is_installed=True, is_enabled=True,
        )
        SchoolModule.objects.create(
            school=self.school, module=fees,
            is_installed=True, is_enabled=True,
        )
        path = reverse("finance:accounting_dashboard")
        request = RequestFactory().get(path)
        request.user = self.admin
        request.resolver_match = resolve(path)
        context = school_context(request)
        self.assertEqual(context["active_sidebar_module_key"], "accounting")
        self.assertEqual(
            [item["module"].key for item in context["sidebar_modules"]],
            ["accounting"],
        )
        self.assertTrue(all(child.get("icon") for child in context["sidebar_modules"][0]["children"]))
        self.assertEqual(context["sidebar_modules"][0]["children"][-1]["label"], "Settings")


    def test_application_settings_are_registered_and_active(self):
        expected = {
            "students.show_inactive_by_default": "students",
            "admissions.require_application_review": "students",
            "academics.promote_requires_fee_clearance": "academics",
            "examinations.require_result_approval": "examinations",
            "fees.allow_partial_payments": "fees",
            "timetable.prevent_teacher_double_booking": "timetable",
            "timetable.prevent_room_double_booking": "timetable",
            "timetable.require_teacher_subject_match": "timetable",
            "inventory.require_asset_location": "inventory",
            "inventory.require_asset_condition": "inventory",
            "communication.allow_direct_messaging": "communication",
            "notifications.allow_announcements": "notifications",
        }
        for key, module_key in expected.items():
            definition = SettingDefinition.objects.get(key=key)
            self.assertTrue(definition.is_active)
            self.assertEqual(definition.module_key, module_key)

    def test_back_to_module_opens_the_module_instead_of_the_catalogue(self):
        from core.services import activate_module, ensure_core_modules, install_module
        ensure_core_modules(self.school)
        self.client.force_login(self.admin)
        for key, home in (("library", "/library/"), ("transport", "/transport/")):
            install_module(school=self.school, module_key=key)
            activate_module(school=self.school, module_key=key)
            with self.subTest(module=key):
                response = self.client.get(f"/settings/modules/{key}/")
                self.assertEqual(response.context["module_home_url"], home)
