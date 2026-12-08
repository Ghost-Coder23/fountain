from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.urls.resolvers import ResolverMatch
from schools.models import School, SchoolRole, SchoolUser
from core.permissions import has_school_permission
from core.module_access_middleware import ModuleAccessMiddleware
from core.services import user_can_access_module
from core.models import ModuleDefinition, SchoolModule


class SchoolRolePermissionTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Role Test School", subdomain="role-test", email="roles@example.test", status="active")
        self.user = User.objects.create_user(username="teacher", password="test")
        self.membership = SchoolUser.objects.create(user=self.user, school=self.school, role="teacher", is_active=True)

    def test_builtin_teacher_defaults_are_restricted(self):
        self.assertTrue(has_school_permission(self.user, "attendance", "create", self.school))
        self.assertFalse(has_school_permission(self.user, "fees", "delete", self.school))
        self.assertFalse(has_school_permission(self.user, "users", "edit", self.school))

    def test_custom_role_overrides_builtin_role_permissions(self):
        role = SchoolRole.objects.create(school=self.school, name="Read-only finance", permissions={"fees": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": True}})
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertTrue(has_school_permission(self.user, "fees", "read", self.school))
        self.assertTrue(has_school_permission(self.user, "fees", "export", self.school))
        self.assertFalse(has_school_permission(self.user, "fees", "create", self.school))
        self.assertFalse(has_school_permission(self.user, "attendance", "read", self.school))

    def test_inactive_custom_role_denies_access(self):
        role = SchoolRole.objects.create(school=self.school, name="Disabled profile", permissions={"students": {"read": True}}, is_active=False)
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertFalse(has_school_permission(self.user, "students", "read", self.school))

    def test_admin_role_retains_administrator_access(self):
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.assertTrue(has_school_permission(self.user, "accounting", "delete", self.school))

    def test_custom_role_cannot_be_reused_across_schools(self):
        other = School.objects.create(name="Other School", subdomain="other-school", email="other@example.test", status="active")
        role = SchoolRole.objects.create(school=other, name="Other school's role", permissions={"students": {"read": True}})
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertFalse(has_school_permission(self.user, "students", "read", self.school))

    def test_custom_role_limits_module_navigation_access(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="No fees access",
            permissions={"fees": {"read": False}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertFalse(user_can_access_module(user=self.user, school=self.school, module_key="fees"))

    def test_custom_role_enforces_action_at_route_boundary(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Read-only fees",
            permissions={"fees": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        request = RequestFactory().post("/fees/invoices/add/")
        request.user = self.user
        request.resolver_match = ResolverMatch(lambda request: None, (), {}, url_name="invoice_add", app_names=["fees"], namespaces=["fees"])
        middleware = ModuleAccessMiddleware(lambda request: None)
        with self.assertRaises(PermissionDenied):
            middleware.process_view(request, lambda request: None, (), {})

    def test_admin_can_open_role_manager(self):
        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.login(username="teacher", password="test")
        response = self.client.get(reverse("school_roles"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Roles & permissions")

    def test_create_only_permission_does_not_require_read(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Fee creator",
            permissions={"fees": {"read": False, "create": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertTrue(user_can_access_module(user=self.user, school=self.school, module_key="fees"))
        self.assertFalse(has_school_permission(self.user, "fees", "read", self.school))
        self.assertTrue(has_school_permission(self.user, "fees", "create", self.school))
