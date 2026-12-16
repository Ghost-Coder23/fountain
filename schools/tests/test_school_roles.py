from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.urls.resolvers import ResolverMatch
from schools.models import School, SchoolRole, SchoolUser
from core.permissions import has_school_permission
from core.module_access_middleware import (
    ModuleAccessMiddleware,
    MODULE_ROUTE_PREFIXES,
    permission_action_for_request,
)
from core.services import user_can_access_module
from core.models import ModuleDefinition, SchoolModule


class SchoolRolePermissionTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Role Test School", subdomain="role-test", email="roles@example.test", status="active")
        self.user = User.objects.create_user(username="teacher", password="test")
        self.membership = SchoolUser.objects.create(user=self.user, school=self.school, role="teacher", is_active=True)


    def test_builtin_role_action_permission_matrix(self):
        matrix = {
            "admin": {
                "fees": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
                "attendance": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
                "users": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
            },
            "headmaster": {
                "fees": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
                "attendance": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
                "users": {"read": True, "create": True, "edit": True, "delete": True, "approve": True, "export": True},
            },
            "central_bursar": {
                "fees": {"read": True, "create": True, "edit": True, "delete": False, "approve": True, "export": True},
                "attendance": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
            "secretary": {
                "fees": {"read": True, "create": True, "edit": False, "delete": False, "approve": False, "export": True},
                "attendance": {"read": True, "create": True, "edit": True, "delete": False, "approve": False, "export": True},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
            "teacher": {
                "fees": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "attendance": {"read": True, "create": True, "edit": True, "delete": False, "approve": False, "export": False},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
            "senior": {
                "fees": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "attendance": {"read": True, "create": True, "edit": True, "delete": False, "approve": False, "export": True},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
            "student": {
                "fees": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "attendance": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
            "parent": {
                "fees": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "attendance": {"read": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
                "users": {"read": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False},
            },
        }
        actions = ("read", "create", "edit", "delete", "approve", "export")
        for role_name, modules in matrix.items():
            self.membership.role = role_name
            self.membership.custom_role = None
            self.membership.save(update_fields=["role", "custom_role"])
            for module, permissions in modules.items():
                for action in actions:
                    with self.subTest(role=role_name, module=module, action=action):
                        self.assertEqual(
                            has_school_permission(self.user, module, action, self.school),
                            permissions[action],
                        )

    def test_builtin_teacher_defaults_are_restricted(self):
        self.assertTrue(has_school_permission(self.user, "attendance", "create", self.school))
        self.assertFalse(has_school_permission(self.user, "fees", "delete", self.school))
        self.assertFalse(has_school_permission(self.user, "users", "edit", self.school))


    def test_middleware_enforces_builtin_role_action_matrix(self):
        from unittest.mock import patch

        for module_key in ("fees", "attendance"):
            module = ModuleDefinition.objects.get(key=module_key)
            SchoolModule.objects.update_or_create(
                school=self.school, module=module,
                defaults={"is_installed": True, "is_enabled": True},
            )

        cases = [
            ("teacher", "/fees/invoices/add/", "invoice_add", "POST", False),
            ("teacher", "/attendance/mark/", "attendance_mark", "POST", True),
            ("teacher", "/attendance/export/", "attendance_export", "GET", False),
            ("central_bursar", "/fees/payments/record/", "record_payment", "POST", True),
            ("central_bursar", "/attendance/", "attendance_list", "GET", False),
            ("secretary", "/fees/", "invoice_list", "GET", True),
            ("secretary", "/fees/invoices/1/edit/", "invoice_edit", "POST", False),
            ("admin", "/fees/invoices/1/delete/", "invoice_delete", "POST", True),
        ]
        middleware = ModuleAccessMiddleware(lambda request: None)
        for role, path, route_name, method, allowed in cases:
            self.membership.role = role
            self.membership.custom_role = None
            self.membership.save(update_fields=["role", "custom_role"])
            request = getattr(RequestFactory(), method.lower())(path)
            request.user = self.user
            request.resolver_match = ResolverMatch(
                lambda request: None, (), {}, url_name=route_name,
                app_names=[], namespaces=[],
            )
            with patch(
                "core.module_access_middleware.get_default_school",
                return_value=self.school,
            ):
                with self.subTest(role=role, route=route_name, allowed=allowed):
                    if allowed:
                        self.assertIsNone(
                            middleware.process_view(request, lambda request: None, (), {})
                        )
                    else:
                        with self.assertRaises(PermissionDenied):
                            middleware.process_view(request, lambda request: None, (), {})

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
        from unittest.mock import patch
        from django.core.cache import cache
        cache.clear()
        with patch("schools.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("school_roles"))
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertContains(response, "Roles & permissions")

    def test_permission_role_creation_writes_audit_event(self):
        from unittest.mock import patch
        from audittrail.models import AuditEvent

        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.login(username="teacher", password="test")
        with patch("schools.views.get_default_school", return_value=self.school):
            response = self.client.post(reverse("school_role_create"), {
                "name": "Campus Finance Reviewer",
                "description": "Read-only campus finance access",
            })
        self.assertEqual(response.status_code, 302)
        role = SchoolRole.objects.get(school=self.school, name="Campus Finance Reviewer")
        event = AuditEvent.objects.get(
            school=self.school, module="access-control",
            object_type="SchoolRole", object_id=str(role.pk),
        )
        self.assertEqual(event.action, "create")
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.changes["name"]["after"], role.name)

    def test_permission_role_toggle_writes_access_audit_event(self):
        from unittest.mock import patch
        from audittrail.models import AuditEvent

        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.login(username="teacher", password="test")
        role = SchoolRole.objects.create(
            school=self.school, name="Temporary role", permissions={}
        )
        with patch("schools.views.get_default_school", return_value=self.school):
            response = self.client.post(reverse("school_role_toggle", args=[role.pk]))
        self.assertEqual(response.status_code, 302)
        role.refresh_from_db()
        self.assertFalse(role.is_active)
        event = AuditEvent.objects.get(
            school=self.school, module="access-control",
            object_type="SchoolRole", object_id=str(role.pk),
        )
        self.assertEqual(event.action, "access")
        self.assertEqual(event.changes["is_active"], {"before": True, "after": False})

    def test_adding_school_user_writes_access_audit_event(self):
        from unittest.mock import patch
        from audittrail.models import AuditEvent

        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        self.client.login(username="teacher", password="test")
        with patch("schools.views.get_default_school", return_value=self.school), patch(
            "schools.views.send_welcome_email"
        ):
            response = self.client.post(reverse("add_school_user"), {
                "first_name": "New", "last_name": "Teacher",
                "email": "new.teacher@example.test", "role": "teacher",
            })
        self.assertEqual(response.status_code, 302)
        target = SchoolUser.objects.get(school=self.school, user__email="new.teacher@example.test")
        event = AuditEvent.objects.get(
            school=self.school, module="access-control",
            object_type="SchoolUser", object_id=str(target.pk),
        )
        self.assertEqual(event.action, "create")
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.changes["role"], {"before": None, "after": "teacher"})

    def test_school_user_deactivation_and_reactivation_are_audited(self):
        from unittest.mock import patch
        from audittrail.models import AuditEvent

        self.membership.role = "admin"
        self.membership.save(update_fields=["role"])
        target_user = User.objects.create_user(username="target-user", password="test")
        target = SchoolUser.objects.create(user=target_user, school=self.school, role="teacher")
        self.client.login(username="teacher", password="test")
        with patch("schools.views.get_default_school", return_value=self.school):
            deactivated = self.client.post(reverse("user_deactivate", args=[target.pk]))
            reactivated = self.client.post(reverse("user_deactivate", args=[target.pk]))
        self.assertEqual(deactivated.status_code, 302)
        self.assertEqual(reactivated.status_code, 302)
        events = list(AuditEvent.objects.filter(
            school=self.school, module="access-control",
            object_type="SchoolUser", object_id=str(target.pk),
        ).order_by("created_at"))
        self.assertEqual([event.action for event in events], ["deactivate", "activate"])
        self.assertEqual(events[0].changes["is_active"], {"before": True, "after": False})
        self.assertEqual(events[1].changes["is_active"], {"before": False, "after": True})

    def test_create_only_permission_does_not_require_read(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Fee creator",
            permissions={"fees": {"access": True, "read": False, "create": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertTrue(user_can_access_module(user=self.user, school=self.school, module_key="fees"))
        self.assertFalse(has_school_permission(self.user, "fees", "read", self.school))
        self.assertTrue(has_school_permission(self.user, "fees", "create", self.school))

    def test_builtin_teacher_is_denied_finance_write_at_route_boundary(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        request = RequestFactory().post("/fees/invoices/add/")
        request.user = self.user
        request.resolver_match = ResolverMatch(
            lambda request: None, (), {}, url_name="invoice_add",
            app_names=["fees"], namespaces=["fees"],
        )
        middleware = ModuleAccessMiddleware(lambda request: None)
        with self.assertRaises(PermissionDenied):
            middleware.process_view(request, lambda request: None, (), {})

    def test_assigned_campus_bursar_can_collect_fees_without_delete_or_approve(self):
        from schools.models import CampusUserAssignment
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        CampusUserAssignment.objects.create(
            school_user=self.membership, campus=self.school.campuses.get(is_default=True),
            role="bursar", is_active=True,
        )
        self.assertTrue(user_can_access_module(
            user=self.user, school=self.school, module_key="fees"
        ))
        for action in ("access", "read", "create", "edit", "export"):
            self.assertTrue(has_school_permission(self.user, "fees", action, self.school), action)
        self.assertFalse(has_school_permission(self.user, "fees", "approve", self.school))
        self.assertFalse(has_school_permission(self.user, "fees", "delete", self.school))

    def test_campus_custom_role_cannot_open_professional_accounting(self):
        module = ModuleDefinition.objects.get(key="accounting")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Campus finance viewer",
            permissions={"accounting": {"access": True, "read": True, "export": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="accounting"
        ))
        self.assertFalse(has_school_permission(
            self.user, "accounting", "read", self.school
        ))

    def test_custom_role_must_have_app_access_even_when_read_is_granted(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Hidden fees app",
            permissions={"fees": {"access": False, "read": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="fees"
        ))

    def test_legacy_custom_role_uses_read_as_app_access_fallback(self):
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={"is_installed": True, "is_enabled": True},
        )
        role = SchoolRole.objects.create(
            school=self.school, name="Legacy read role",
            permissions={"fees": {"read": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        self.assertTrue(user_can_access_module(
            user=self.user, school=self.school, module_key="fees"
        ))

    def test_access_control_workspace_is_admin_only(self):
        admin = User.objects.create_user(username="access-admin", password="test")
        SchoolUser.objects.create(user=admin, school=self.school, role="admin", is_active=True)
        from unittest.mock import patch
        from django.core.cache import cache
        cache.clear()
        self.client.force_login(admin)
        with patch("schools.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("access_control"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Application visibility")
        self.client.force_login(self.user)
        with patch("schools.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("access_control"))
        self.assertEqual(response.status_code, 403)

    def test_existing_module_route_families_are_covered(self):
        configured = dict(MODULE_ROUTE_PREFIXES)
        expected = {
            "/academics/": "academics",
            "/academics/students/": "students",
            "/attendance/": "attendance",
            "/results/": "examinations",
            "/fees/": "fees",
            "/finance/basic/": "basic-finance",
            "/finance/accounting/": "accounting",
            "/reports/": "reports",
            "/timetable/": "timetable",
            "/inventory/": "inventory",
            "/messages/": "communication",
            "/notifications/": "notifications",
            "/audit/": "audit",
            "/ai/": "ai",
            "/library/": "library",
            "/lms/": "lms",
            "/hostel/": "hostel",
            "/transport/": "transport",
            "/canteen/": "canteen",
            "/discipline/": "discipline",
            "/hr/": "hr-payroll",
        }
        for prefix, module_key in expected.items():
            with self.subTest(prefix=prefix):
                self.assertEqual(configured[prefix], module_key)

    def test_new_module_routes_are_denied_when_app_access_is_missing(self):
        from unittest.mock import patch
        middleware = ModuleAccessMiddleware(lambda request: None)
        for prefix, module_key in MODULE_ROUTE_PREFIXES:
            if module_key not in {"audit", "ai", "library", "lms", "hostel", "transport", "canteen", "discipline", "hr-payroll"}:
                continue
            request = RequestFactory().get(prefix)
            request.user = self.user
            with patch("core.module_access_middleware.get_default_school", return_value=self.school), patch(
                "core.module_access_middleware.user_can_access_module", return_value=False
            ):
                with self.subTest(prefix=prefix), self.assertRaises(PermissionDenied):
                    middleware.process_view(request, lambda request: None, (), {})

    def test_route_names_resolve_create_approve_export_and_edit_actions(self):
        cases = [
            ("record_payment", "POST", "create"),
            ("approve_all", "POST", "approve"),
            ("export_student_excel", "GET", "export"),
            ("subject-update", "PUT", "edit"),
            ("invoice_list", "GET", "read"),
            ("quiz_start_attempt", "POST", "create"),
            ("quiz_start", "POST", "create"),
            ("quiz_answer_grade", "POST", "approve"),
            ("visitor_checkout", "POST", "approve"),
            ("student_autocomplete", "GET", "read"),
        ]
        for route_name, method, expected in cases:
            request = getattr(RequestFactory(), method.lower())("/")
            request.resolver_match = ResolverMatch(
                lambda request: None, (), {}, url_name=route_name,
                app_names=[], namespaces=[],
            )
            with self.subTest(route_name=route_name):
                self.assertEqual(permission_action_for_request(request), expected)


    def test_lms_roles_can_perform_their_required_workflows(self):
        from core.permissions import default_role_permissions
        teacher = default_role_permissions("teacher")["lms"]
        student = default_role_permissions("student")["lms"]
        parent = default_role_permissions("parent")["lms"]
        self.assertTrue(all(teacher[action] for action in ("read", "create", "edit", "approve")))
        self.assertTrue(student["read"])
        self.assertTrue(student["create"])
        self.assertFalse(student["approve"])
        self.assertTrue(parent["read"])
        self.assertFalse(parent["create"])
        self.assertTrue(default_role_permissions("parent")["communication"]["create"])


    def test_messaging_get_routes_require_read_and_post_routes_require_create(self):
        from django.urls.resolvers import ResolverMatch
        cases = [
            ("list", "GET", "read"),
            ("chat", "GET", "read"),
            ("get_messages", "GET", "read"),
            ("chat", "POST", "create"),
            ("start", "POST", "create"),
        ]
        for route_name, method, expected in cases:
            request = getattr(RequestFactory(), method.lower())("/")
            request.resolver_match = ResolverMatch(
                lambda request: None, (), {}, url_name=route_name,
                app_names=["messaging"], namespaces=["messaging"],
            )
            with self.subTest(route_name=route_name, method=method):
                self.assertEqual(permission_action_for_request(request), expected)


    def _parent_with_linked_student(self, allowed_roles):
        from academics.models import ParentStudentLink, Student
        module = ModuleDefinition.objects.get(key="fees")
        SchoolModule.objects.update_or_create(
            school=self.school, module=module,
            defaults={
                "is_installed": True, "is_enabled": True,
                "allowed_roles": allowed_roles,
            },
        )
        self.membership.role = "parent"
        self.membership.custom_role = None
        self.membership.save(update_fields=["role", "custom_role"])
        student_user = User.objects.create_user(
            username="linked-child-" + str(len(allowed_roles)),
            password="test",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="PARENT-CHILD-" + str(len(allowed_roles)),
            gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=self.membership, student=student,
        )
        return module

    def test_parent_link_does_not_override_module_allowed_role_restriction(self):
        self._parent_with_linked_student(["admin", "headmaster"])
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="fees",
        ))

    def test_parent_with_explicit_module_allowance_can_access_linked_child_module(self):
        self._parent_with_linked_student(["parent"])
        self.assertTrue(user_can_access_module(
            user=self.user, school=self.school, module_key="fees",
        ))


class UserManagementWorkflowTests(TestCase):
    def setUp(self):
        from core.services import ensure_core_modules
        self.school = School.objects.create(
            name="People School", subdomain="people-school", email="people@example.test", status="active",
        )
        ensure_core_modules(self.school)
        self.admin = self.member("people-admin", "admin")
        self.client.force_login(self.admin.user)

    def member(self, username, role, **extra):
        user = User.objects.create_user(username=username, email=f"{username}@example.test")
        return SchoolUser.objects.create(user=user, school=self.school, role=role, is_active=True, **extra)

    def add(self, **changes):
        data = {"first_name": "Ann", "last_name": "Moyo", "email": "ann@example.test", "role": "teacher"}
        data.update(changes)
        return self.client.post(reverse("add_school_user"), data, follow=True)

    def edit(self, member, **changes):
        data = {
            "first_name": "Ann", "last_name": "Moyo", "email": member.user.email,
            "role": member.role, "is_active": "on",
        }
        data.update(changes)
        return self.client.post(reverse("user_edit", args=[member.pk]), data, follow=True)

    def test_new_user_chooses_a_password_from_the_link_and_signs_in(self):
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend"):
            from unittest.mock import patch
            with patch("core.utils.send_mail"):
                response = self.add()
        self.assertContains(response, "one-time link to choose a password")
        import re
        link = re.search(r"http://testserver(/accounts/password/reset/\S+?/\S+?/)", response.content.decode()).group(1)
        self.client.logout()
        form_url = self.client.get(link).url
        self.client.post(form_url, {"new_password1": "Str0ng-Pass-77", "new_password2": "Str0ng-Pass-77"})
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {
            "username": "ann@example.test", "password": "Str0ng-Pass-77",
        })
        self.assertRedirects(response, "/workspace/")

    def test_mail_failure_does_not_lose_the_new_account(self):
        from unittest.mock import patch
        with patch("core.utils.send_mail", side_effect=OSError("mail server down")), self.assertLogs("core.utils", "ERROR"):
            response = self.add()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The welcome email could not be delivered.")
        self.assertTrue(SchoolUser.objects.filter(user__email="ann@example.test").exists())

    def test_rejected_new_user_is_explained(self):
        self.assertContains(
            self.add(email="PEOPLE-ADMIN@example.test"), "This person is already a member of this school."
        )

    def test_access_changes_are_audited_with_their_previous_values(self):
        from audittrail.models import AuditEvent
        member = self.member("people-teacher", "teacher")
        self.edit(member, role="secretary")
        event = AuditEvent.objects.get(object_id=str(member.pk))
        self.assertEqual(event.changes["role"], {"before": "teacher", "after": "secretary"})

    def test_duplicate_email_is_refused_on_edit(self):
        member = self.member("people-teacher", "teacher")
        self.assertContains(
            self.edit(member, email="people-admin@example.test"), "Another account already uses this email address."
        )

    def test_the_last_administrator_cannot_be_removed(self):
        self.assertContains(self.edit(self.admin, role="teacher"), "You cannot remove your own administrator access.")
        self.client.post(reverse("user_deactivate", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertEqual((self.admin.role, self.admin.is_active), ("admin", True))

    def test_delegated_user_manager_cannot_touch_an_administrator(self):
        role = SchoolRole.objects.create(
            school=self.school, name="Office", permissions={"users": {"read": True, "edit": True, "delete": True}},
        )
        self.client.force_login(self.member("people-office", "secretary", custom_role=role).user)
        self.assertEqual(self.edit(self.admin, email="taken@example.test").status_code, 403)
        self.assertEqual(self.client.post(reverse("user_deactivate", args=[self.admin.pk])).status_code, 403)
        teacher = self.member("people-teacher", "teacher")
        self.assertEqual(self.client.post(reverse("user_password_link", args=[teacher.pk])).status_code, 403)

    def test_password_link_is_never_issued_for_a_platform_owner(self):
        owner = self.member("people-owner", "teacher")
        User.objects.filter(pk=owner.user_id).update(is_superuser=True)
        self.assertEqual(self.client.post(reverse("user_password_link", args=[owner.pk])).status_code, 403)
