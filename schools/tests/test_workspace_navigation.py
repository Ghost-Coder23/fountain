from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import NoReverseMatch, reverse

from core.models import ModuleDefinition, SchoolModule
from core.platform_views import MODULE_NAVIGATION
from schools.context_processors import school_context
from schools.models import School, SchoolRole, SchoolUser


class WorkspaceNavigationPermissionTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Navigation Test School",
            subdomain="navigation-test",
            email="navigation@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="navigation-teacher",
            password="test-password",
        )
        self.membership = SchoolUser.objects.create(
            user=self.user,
            school=self.school,
            role="teacher",
            is_active=True,
        )
        self.request = RequestFactory().get("/workspace/")
        self.request.user = self.user
        self.fees = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school,
            module=self.fees,
            defaults={"is_installed": True, "is_enabled": True},
        )

    def visible_module_keys(self):
        context = school_context(self.request)
        return {item["module"].key for item in context["sidebar_modules"]}

    def test_builtin_teacher_does_not_see_unpermitted_fees_app(self):
        self.assertNotIn("fees", self.visible_module_keys())

    def test_custom_role_with_no_module_permission_hides_app(self):
        role = SchoolRole.objects.create(
            school=self.school,
            name="No fees",
            permissions={"fees": {"read": False, "create": False}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])

        self.assertNotIn("fees", self.visible_module_keys())

    def test_custom_role_with_module_permission_shows_app(self):
        role = SchoolRole.objects.create(
            school=self.school,
            name="Read fees",
            permissions={"fees": {"read": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])

        self.assertIn("fees", self.visible_module_keys())

    def test_application_overview_is_not_repeated_as_a_child_link(self):
        # Use an administrator so the app is visible independently of the
        # teacher's intentionally restricted built-in permissions.
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        context = school_context(self.request)
        fees = next(item for item in context["sidebar_modules"] if item["module"].key == "fees")
        self.assertEqual(fees["url"], reverse("fees:home"))
        self.assertFalse(any(child["url"] == fees["url"] for child in fees["children"]))

    def test_custom_role_with_export_only_permission_hides_app(self):
        role = SchoolRole.objects.create(
            school=self.school,
            name="Export only",
            permissions={"fees": {"export": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])

        self.assertNotIn("fees", self.visible_module_keys())

    def test_inactive_custom_role_hides_app(self):
        role = SchoolRole.objects.create(
            school=self.school,
            name="Inactive fees",
            permissions={"fees": {"read": True}},
            is_active=False,
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])

        self.assertNotIn("fees", self.visible_module_keys())



class ModuleNavigationRouteTests(TestCase):
    def test_every_catalogue_navigation_target_resolves(self):
        unresolved = []
        for module_key, entries in MODULE_NAVIGATION.items():
            for label, route_name in entries:
                try:
                    reverse(route_name)
                except NoReverseMatch:
                    unresolved.append(f"{module_key}: {label} -> {route_name}")

        self.assertEqual(
            unresolved,
            [],
            "Every app catalogue/sidebar destination must resolve to a real URL.",
        )
