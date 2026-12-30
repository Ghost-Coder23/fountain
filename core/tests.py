from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from types import SimpleNamespace
from unittest.mock import patch
from datetime import timedelta
from django.utils import timezone

from schools.models import School, SchoolUser
from .models import ModuleDefinition, ModuleDependency, SchoolModule
from .services import activate_module, deactivate_module, install_module, uninstall_module
from .platform_views import _school_and_membership


class ModuleLifecycleTests(TestCase):
    def test_app_launcher_and_marketplace_use_the_shared_grid_styles(self):
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.user)

        for path in ("/workspace/", "/apps/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            head = response.content.decode().split("</head>")[0]
            self.assertIn("css/academialink-app-tiles", head)
            self.assertIn("css/academialink-shell", head)
            self.assertEqual(head.count("<style"), head.count("</style>"))

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="module-admin", password="test-password"
        )
        self.school = School.objects.create(
            name="Test School", subdomain="module-test",
            email="school@example.test", status="active",
        )
        self.students = ModuleDefinition.objects.create(
            key="test-students", name="Students", app_label="students",
            is_core=False, category="academic",
        )
        self.library = ModuleDefinition.objects.create(
            key="test-library", name="Library", app_label="library",
            category="operations",
        )
        ModuleDependency.objects.create(module=self.library, dependency=self.students)


    def test_app_detail_uses_compact_apps_sidebar_and_no_generic_feature_claims(self):
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.user)
        response = self.client.get(f"/apps/{self.students.key}/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Apps Marketplace", html)
        self.assertIn("Dashboard", html)
        self.assertIn("Settings", html)
        self.assertNotIn("Students overview", html)
        self.assertNotIn("Purpose-built workflows", html)
        self.assertIn("A detailed feature list has not yet been published", html)

    def test_catalogue_has_specific_descriptions_and_feature_lists_for_all_published_apps(self):
        expected_keys = {
            "students", "academics", "attendance", "examinations", "fees",
            "reports", "timetable", "inventory", "communication",
            "notifications", "audit", "library", "hostel", "lms",
            "transport", "assets-maintenance", "canteen", "health",
            "hr-payroll", "portals", "discipline", "ai", "access-control",
            "basic-finance", "accounting",
        }
        modules = ModuleDefinition.objects.filter(key__in=expected_keys)
        self.assertEqual(set(modules.values_list("key", flat=True)), expected_keys)
        for module in modules:
            with self.subTest(module=module.key):
                self.assertTrue(module.description.strip())
                self.assertTrue(module.tagline.strip())
                self.assertIsInstance(module.features, list)
                self.assertGreaterEqual(len(module.features), 1)
                self.assertTrue(all(isinstance(feature, str) and feature.strip() for feature in module.features))

    def test_workspace_shell_changes_pages_without_a_browser_refresh(self):
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.user)
        html = self.client.get("/workspace/").content.decode()
        self.assertIn("js/academialink-shell", html)
        for hook in (
            'name="al-page-styles-start"', 'name="al-page-styles-end"',
            'id="al-sidebar"', 'id="al-page-content"', 'id="al-page-scripts"',
        ):
            self.assertEqual(html.count(hook), 1, hook)
        self.assertNotIn("htmx", html)

    def test_module_can_be_installed_and_activated(self):
        install_module(school=self.school, module_key="test-students", actor=self.user)
        record = activate_module(
            school=self.school, module_key="test-students", actor=self.user
        )
        self.assertTrue(record.is_installed)
        self.assertTrue(record.is_enabled)

    def test_install_endpoint_activates_app_and_makes_it_workspace_ready(self):
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.client.force_login(self.user)
        with patch("core.platform_views.record_event"):
            response = self.client.post(
                f"/apps/{self.students.key}/install/"
            )
        self.assertEqual(response.status_code, 302)
        installation = SchoolModule.objects.get(
            school=self.school, module=self.students
        )
        self.assertTrue(installation.is_installed)
        self.assertTrue(installation.is_enabled)


    def test_ajax_install_returns_json_and_activates_module(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        with patch("core.platform_views.record_event"):
            response = self.client.post(
                f"/apps/{self.students.key}/install/",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                HTTP_ACCEPT="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["module_key"], self.students.key)
        self.assertTrue(response.json()["is_installed"])
        self.assertTrue(response.json()["is_enabled"])

    def test_ajax_activation_and_deactivation_return_json_without_redirects(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        install_module(school=self.school, module_key=self.students.key, actor=self.user)
        with patch("core.platform_views.record_event"):
            activated = self.client.post(
                f"/apps/{self.students.key}/activate/",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
            self.assertEqual(activated.status_code, 200)
            self.assertTrue(activated.json()["is_enabled"])
            deactivated = self.client.post(
                f"/apps/{self.students.key}/deactivate/",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(deactivated.status_code, 200)
        self.assertTrue(deactivated.json()["is_installed"])
        self.assertFalse(deactivated.json()["is_enabled"])
        self.assertEqual(SchoolModule.objects.get(school=self.school, module=self.students).is_enabled, False)

    def test_ajax_role_access_update_returns_json_without_redirect(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        installation = SchoolModule.objects.create(
            school=self.school, module=self.students, is_installed=True,
            allowed_roles=["admin"],
        )
        with patch("core.platform_views.record_event"):
            response = self.client.post(
                f"/apps/{self.students.key}/roles/",
                {"allowed_roles": ["teacher"]},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                HTTP_ACCEPT="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["allowed_roles"], ["teacher"])
        installation.refresh_from_db()
        self.assertEqual(installation.allowed_roles, ["teacher"])

    def test_ajax_role_access_rejects_empty_selection_without_redirect(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        SchoolModule.objects.create(
            school=self.school, module=self.students, is_installed=True,
            allowed_roles=["admin"],
        )
        response = self.client.post(
            f"/apps/{self.students.key}/roles/",
            {},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertIn("select at least one", response.json()["error"].lower())

    def test_ajax_activation_validation_error_is_json(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        with patch("core.platform_views.record_event"):
            response = self.client.post(
                f"/apps/{self.library.key}/activate/",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertIn("install this module", response.json()["error"].lower())

    def test_non_ajax_activation_keeps_redirect_fallback(self):
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        self.client.force_login(self.user)
        install_module(school=self.school, module_key=self.students.key, actor=self.user)
        with patch("core.platform_views.record_event"):
            response = self.client.post(f"/apps/{self.students.key}/activate/")
        self.assertEqual(response.status_code, 302)

    def test_school_operations_and_lms_apps_have_correct_availability(self):
        expected = {
            "transport", "hostel", "library", "lms", "assets-maintenance",
            "canteen", "health", "hr-payroll", "portals", "discipline",
        }
        registered = set(ModuleDefinition.objects.filter(
            key__in=expected
        ).values_list("key", flat=True))
        self.assertEqual(registered, expected)
        self.assertEqual(
            ModuleDefinition.objects.get(key="transport").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="hostel").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="library").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="lms").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="assets-maintenance").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="canteen").availability_status,
            "available",
        )
        self.assertEqual(
            ModuleDefinition.objects.get(key="discipline").availability_status,
            "available",
        )
        self.assertFalse(ModuleDefinition.objects.filter(
            key__in=expected - {"transport", "hostel", "library", "lms", "assets-maintenance", "canteen", "discipline", "hr-payroll", "portals"}
        ).exclude(availability_status="planned").exists())

    def test_roadmap_module_cannot_be_installed_or_activated(self):
        planned = ModuleDefinition.objects.create(
            key="planned-transport", name="Transport",
            app_label="transport", category="operations",
            availability_status="planned",
        )
        with self.assertRaises(ValidationError):
            install_module(school=self.school, module_key=planned.key)
        SchoolModule.objects.create(
            school=self.school, module=planned, is_installed=True,
        )
        with self.assertRaises(ValidationError):
            activate_module(school=self.school, module_key=planned.key)

    def test_paid_module_requires_entitlement(self):
        paid = ModuleDefinition.objects.create(
            key="accounting-pro", name="Accounting Pro",
            app_label="accounting_pro", is_paid=True, requires_subscription=True,
            category="finance",
        )
        with self.assertRaises(ValidationError):
            install_module(school=self.school, module_key=paid.key)

    def test_dependency_must_be_enabled_before_activation(self):
        install_module(school=self.school, module_key="test-library", actor=self.user)
        with self.assertRaises(ValidationError):
            activate_module(school=self.school, module_key="test-library")

    def test_deactivation_preserves_installation_and_blocks_dependents(self):
        install_module(school=self.school, module_key="test-students")
        activate_module(school=self.school, module_key="test-students")
        install_module(school=self.school, module_key="test-library")
        activate_module(school=self.school, module_key="test-library")
        with self.assertRaises(ValidationError):
            deactivate_module(school=self.school, module_key="test-students")

        deactivate_module(school=self.school, module_key="test-library")
        students = deactivate_module(school=self.school, module_key="test-students")
        self.assertTrue(students.is_installed)
        self.assertFalse(students.is_enabled)
        self.assertEqual(SchoolModule.objects.count(), 2)


    def test_core_modules_cannot_be_deactivated(self):
        core_module = ModuleDefinition.objects.create(
            key="test-core", name="Core", app_label="core",
            is_core=True, category="platform",
        )
        install_module(school=self.school, module_key=core_module.key)
        activate_module(school=self.school, module_key=core_module.key)
        with self.assertRaises(ValidationError):
            deactivate_module(school=self.school, module_key=core_module.key)


    def test_expired_active_subscription_cannot_be_installed(self):
        paid = ModuleDefinition.objects.create(
            key="paid-expired", name="Paid Expired",
            app_label="paid_expired", requires_subscription=True,
            category="finance",
        )
        SchoolModule.objects.create(
            school=self.school, module=paid, entitlement_status="active",
            subscription_expires_at=timezone.now() - timedelta(days=1),
        )
        with self.assertRaises(ValidationError):
            install_module(school=self.school, module_key=paid.key)

    def test_expired_active_subscription_cannot_be_activated(self):
        paid = ModuleDefinition.objects.create(
            key="paid-activate-expired", name="Paid Activate Expired",
            app_label="paid_activate_expired", requires_subscription=True,
            category="finance",
        )
        SchoolModule.objects.create(
            school=self.school, module=paid, is_installed=True,
            entitlement_status="active",
            subscription_expires_at=timezone.now() - timedelta(days=1),
        )
        with self.assertRaises(ValidationError):
            activate_module(school=self.school, module_key=paid.key)

    def test_dependency_with_expired_subscription_cannot_be_activated(self):
        paid_dependency = ModuleDefinition.objects.create(
            key="paid-dependency", name="Paid Dependency",
            app_label="paid_dependency", requires_subscription=True,
            category="operations",
        )
        dependent = ModuleDefinition.objects.create(
            key="dependent-app", name="Dependent App",
            app_label="dependent_app", category="operations",
        )
        ModuleDependency.objects.create(module=dependent, dependency=paid_dependency)
        SchoolModule.objects.create(
            school=self.school, module=paid_dependency, is_installed=True,
            is_enabled=True, entitlement_status="active",
            subscription_expires_at=timezone.now() - timedelta(days=1),
        )
        SchoolModule.objects.create(
            school=self.school, module=dependent, is_installed=True,
        )
        with self.assertRaises(ValidationError):
            activate_module(school=self.school, module_key=dependent.key)



    def test_uninstall_removes_registration_but_preserves_installation_record(self):
        # The library requires Students to be active before it can be activated.
        install_module(school=self.school, module_key="test-students", actor=self.user)
        activate_module(school=self.school, module_key="test-students", actor=self.user)
        record = install_module(school=self.school, module_key="test-library", actor=self.user)
        activate_module(school=self.school, module_key="test-library", actor=self.user)
        installed_at = record.installed_at
        result = uninstall_module(school=self.school, module_key="test-library")
        result.refresh_from_db()
        self.assertFalse(result.is_installed)
        self.assertFalse(result.is_enabled)
        self.assertEqual(result.installed_at, installed_at)
        self.assertEqual(SchoolModule.objects.filter(school=self.school, module=self.library).count(), 1)

    def test_uninstall_requires_dependent_apps_to_be_uninstalled_first(self):
        install_module(school=self.school, module_key="test-students")
        install_module(school=self.school, module_key="test-library")
        with self.assertRaises(ValidationError):
            uninstall_module(school=self.school, module_key="test-students")

    def test_financial_apps_are_protected_from_uninstall(self):
        fees = ModuleDefinition.objects.create(
            key="fees-protected", name="Fees", app_label="fees", category="finance",
        )
        install_module(school=self.school, module_key=fees.key)
        with self.assertRaises(ValidationError):
            uninstall_module(school=self.school, module_key=fees.key)

    def test_core_apps_are_protected_from_uninstall(self):
        core_module = ModuleDefinition.objects.create(
            key="core-protected", name="Core Protected", app_label="core_protected",
            is_core=True, category="platform",
        )
        install_module(school=self.school, module_key=core_module.key)
        with self.assertRaises(ValidationError):
            uninstall_module(school=self.school, module_key=core_module.key)

class StagingWorkspaceAccessTests(TestCase):
    def test_reserved_staging_admin_is_repaired_and_granted_school_membership(self):
        school = School.objects.create(
            name="Workspace Access Test", subdomain="workspace-access-test",
            email="workspace@example.test", status="active",
        )
        user = get_user_model().objects.create_user(
            username="admin", email="admin@academialink.local", password="test",
            is_staff=True, is_superuser=False,
        )
        request = SimpleNamespace(user=user)
        with patch.dict("os.environ", {
            "ACADEMIALINK_STAGING_BOOTSTRAP_ADMIN": "1",
            "ACADEMIALINK_TEST_ADMIN_EMAIL": "admin@academialink.local",
        }):
            resolved_school, membership = _school_and_membership(request)

        user.refresh_from_db()
        self.assertEqual(resolved_school, school)
        self.assertTrue(user.is_superuser)
        self.assertIsNotNone(membership)
        self.assertEqual(membership.role, "admin")
        self.assertTrue(membership.is_active)
        self.assertTrue(SchoolUser.objects.filter(
            user=user, school=school, role="admin", is_active=True
        ).exists())

    def test_staging_admin_gets_demo_school_when_sqlite_starts_empty(self):
        user = get_user_model().objects.create_user(
            username="admin", email="admin@academialink.local", password="test",
            is_staff=True, is_superuser=False,
        )
        request = SimpleNamespace(user=user)
        with patch.dict("os.environ", {
            "ACADEMIALINK_STAGING_BOOTSTRAP_ADMIN": "1",
            "ACADEMIALINK_TEST_ADMIN_EMAIL": "admin@academialink.local",
        }):
            school, membership = _school_and_membership(request)

        self.assertEqual(school.name, "AcademiaLink Demo School")
        self.assertTrue(school.is_demo)
        self.assertEqual(membership.role, "admin")
        self.assertTrue(school.campuses.filter(code="MAIN", is_default=True).exists())


class WorkspaceModuleVisibilityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Workspace Visibility School",
            subdomain="workspace-visibility",
            email="workspace-visibility@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="workspace-teacher", password="test-password"
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="teacher", is_active=True
        )
        self.module = ModuleDefinition.objects.get(key="fees")
        self.installation = SchoolModule.objects.create(
            school=self.school, module=self.module, is_installed=True, is_enabled=True
        )
        self.request = SimpleNamespace(user=self.user)

    def test_builtin_role_does_not_see_app_without_read_permission(self):
        from .platform_views import _user_can_access_module
        self.assertFalse(
            _user_can_access_module(self.request, self.membership, self.installation)
        )

    def test_export_only_custom_role_does_not_see_app(self):
        from schools.models import SchoolRole
        role = SchoolRole.objects.create(
            school=self.school, name="Fees export only",
            permissions={"fees": {"export": True}},
        )
        self.membership.custom_role = role
        self.membership.save(update_fields=["custom_role"])
        from .platform_views import _user_can_access_module
        self.assertFalse(
            _user_can_access_module(self.request, self.membership, self.installation)
        )


    def test_parent_workspace_lists_only_explicitly_linked_children(self):
        portal_module, _ = ModuleDefinition.objects.get_or_create(
            key="portals",
            defaults={"name": "Parent & Student Portal", "app_label": "portals", "category": "academic"},
        )
        SchoolModule.objects.update_or_create(
            school=self.school, module=portal_module,
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        from academics.models import ParentStudentLink, Student
        parent = get_user_model().objects.create_user(
            username="portal-parent", first_name="Parent", password="test-password"
        )
        parent_membership = SchoolUser.objects.create(
            user=parent, school=self.school, role="parent", is_active=True
        )
        linked_user = get_user_model().objects.create_user(
            username="portal-linked-child", first_name="Linked", last_name="Child"
        )
        linked_membership = SchoolUser.objects.create(
            user=linked_user, school=self.school, role="student", is_active=True
        )
        linked_student = Student.objects.create(
            user=linked_user, school=self.school, school_user=linked_membership,
            admission_number="PORTAL-LINKED", gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=linked_student,
        )
        other_user = get_user_model().objects.create_user(
            username="portal-unlinked-child", first_name="Unlinked", last_name="Child"
        )
        other_membership = SchoolUser.objects.create(
            user=other_user, school=self.school, role="student", is_active=True
        )
        Student.objects.create(
            user=other_user, school=self.school, school_user=other_membership,
            admission_number="PORTAL-UNLINKED", gender="M", address="Harare",
        )
        self.client.force_login(parent)
        with patch("core.platform_views.get_default_school", return_value=self.school):
            response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Linked Child", html)
        self.assertNotIn("Unlinked Child", html)

    def test_student_workspace_shows_only_the_authenticated_students_profile(self):
        portal_module, _ = ModuleDefinition.objects.get_or_create(
            key="portals",
            defaults={"name": "Parent & Student Portal", "app_label": "portals", "category": "academic"},
        )
        SchoolModule.objects.update_or_create(
            school=self.school, module=portal_module,
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        from academics.models import Student
        student_user = get_user_model().objects.create_user(
            username="portal-own-student", first_name="Own", last_name="Student"
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True
        )
        Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="PORTAL-OWN", gender="F", address="Harare",
        )
        other_user = get_user_model().objects.create_user(
            username="portal-other-student", first_name="Other", last_name="Student"
        )
        other_membership = SchoolUser.objects.create(
            user=other_user, school=self.school, role="student", is_active=True
        )
        Student.objects.create(
            user=other_user, school=self.school, school_user=other_membership,
            admission_number="PORTAL-OTHER", gender="M", address="Harare",
        )
        lms_module, _ = ModuleDefinition.objects.get_or_create(
            key="lms",
            defaults={"name": "Learning Management System", "app_label": "lms", "category": "academic"},
        )
        SchoolModule.objects.create(
            school=self.school, module=lms_module, is_installed=True, is_enabled=True,
        )
        self.client.force_login(student_user)
        with patch("core.platform_views.get_default_school", return_value=self.school):
            response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("PORTAL-OWN", html)
        self.assertNotIn("PORTAL-OTHER", html)
        self.assertContains(response, 'href="/lms/"')
        self.assertContains(response, "My learning")



    def test_parent_portal_requires_school_installation(self):
        from academics.models import ParentStudentLink, Student
        parent = get_user_model().objects.create_user(username="portal-disabled-parent")
        parent_membership = SchoolUser.objects.create(
            user=parent, school=self.school, role="parent", is_active=True,
        )
        child_user = get_user_model().objects.create_user(username="portal-disabled-child")
        child_membership = SchoolUser.objects.create(
            user=child_user, school=self.school, role="student", is_active=True,
        )
        child = Student.objects.create(
            user=child_user, school=self.school, school_user=child_membership,
            admission_number="PORTAL-DISABLED", gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=child,
        )
        self.client.force_login(parent)
        with patch("core.platform_views.get_default_school", return_value=self.school):
            response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 403)

    def test_portal_installation_can_be_limited_to_student_role(self):
        portal_module, _ = ModuleDefinition.objects.get_or_create(
            key="portals",
            defaults={"name": "Parent & Student Portal", "app_label": "portals", "category": "academic"},
        )
        SchoolModule.objects.update_or_create(
            school=self.school, module=portal_module,
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": ["student"]},
        )
        parent = get_user_model().objects.create_user(username="portal-role-limited-parent")
        SchoolUser.objects.create(user=parent, school=self.school, role="parent", is_active=True)
        self.client.force_login(parent)
        with patch("core.platform_views.get_default_school", return_value=self.school):
            response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 403)


    def test_parent_module_route_uses_its_own_permission_when_portal_shell_is_disabled(self):
        from academics.models import ParentStudentLink, Student
        from .services import user_can_access_module

        parent = get_user_model().objects.create_user(username="portal-gate-parent")
        parent_membership = SchoolUser.objects.create(
            user=parent, school=self.school, role="parent", is_active=True,
        )
        child_user = get_user_model().objects.create_user(username="portal-gate-child")
        child_membership = SchoolUser.objects.create(
            user=child_user, school=self.school, role="student", is_active=True,
        )
        child = Student.objects.create(
            user=child_user, school=self.school, school_user=child_membership,
            admission_number="PORTAL-GATE-001", gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=child,
        )
        fees_module, _ = ModuleDefinition.objects.get_or_create(
            key="fees", defaults={"name": "Fees", "app_label": "fees", "category": "finance"},
        )
        SchoolModule.objects.update_or_create(
            school=self.school, module=fees_module,
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        self.assertTrue(user_can_access_module(user=parent, school=self.school, module_key="fees"))

    def test_portal_role_allow_list_controls_workspace_not_individual_module_routes(self):
        from academics.models import ParentStudentLink, Student
        from .services import user_can_access_module

        parent = get_user_model().objects.create_user(username="portal-role-parent")
        parent_membership = SchoolUser.objects.create(
            user=parent, school=self.school, role="parent", is_active=True,
        )
        child_user = get_user_model().objects.create_user(username="portal-role-child")
        child_membership = SchoolUser.objects.create(
            user=child_user, school=self.school, role="student", is_active=True,
        )
        child = Student.objects.create(
            user=child_user, school=self.school, school_user=child_membership,
            admission_number="PORTAL-ROLE-001", gender="F", address="Harare",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=child,
        )
        portal_module, _ = ModuleDefinition.objects.get_or_create(
            key="portals",
            defaults={"name": "Parent & Student Portal", "app_label": "portals", "category": "academic"},
        )
        SchoolModule.objects.update_or_create(
            school=self.school, module=portal_module,
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": ["student"]},
        )
        self.assertTrue(user_can_access_module(user=parent, school=self.school, module_key="fees"))


class HRPayrollDemoAvailabilityTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="hr-demo-admin")
        self.school = School.objects.create(
            name="Payroll Test School", subdomain="hr-demo-gate",
            email="hr-demo-gate@example.test", status="active",
        )
        self.module, _ = ModuleDefinition.objects.get_or_create(
            key="hr-payroll",
            defaults={
                "name": "HR & Payroll", "app_label": "hr",
                "category": "operations", "availability_status": "available",
            },
        )
        self.module.availability_status = "available"
        self.module.save(update_fields=["availability_status"])

    def test_hr_payroll_can_be_installed_in_a_test_workspace(self):
        install_module(school=self.school, module_key="accounting", actor=self.user)
        activate_module(school=self.school, module_key="accounting", actor=self.user)
        install_module(school=self.school, module_key="hr-payroll", actor=self.user)
        record = activate_module(
            school=self.school, module_key="hr-payroll", actor=self.user,
        )
        self.assertTrue(record.is_installed)
        self.assertTrue(record.is_enabled)


class HRPayrollDemoCommandTests(TestCase):
    def test_demo_seeder_produces_a_two_currency_calculation(self):
        from io import StringIO
        from django.core.management import call_command
        from hr.models import Employee, PayrollRun
        from hr.payroll_services import calculate_payroll_run, payroll_currency_summary

        school = School.objects.create(
            name="Payroll Seed Acceptance School",
            subdomain="payroll-seed-acceptance",
            email="payroll-seed-acceptance@example.test",
            status="active",
            is_demo=True,
        )
        user = get_user_model().objects.create_user(username="payroll-seed-acceptance-admin")
        SchoolUser.objects.create(user=user, school=school, role="admin", is_active=True)
        call_command(
            "seed_hr_payroll_demo", school_subdomain=school.subdomain,
            stdout=StringIO(),
        )
        self.assertEqual(Employee.objects.filter(school=school).count(), 2)
        run = PayrollRun.objects.get(school=school, run_number__startswith="DEMO-PAY-")
        result = calculate_payroll_run(run=run, actor=user)
        totals = payroll_currency_summary(result["run"])
        self.assertEqual(result["employee_count"], 2)
        self.assertGreater(totals["USD"]["gross_earnings"], 0)
        self.assertGreater(totals["ZWG"]["gross_earnings"], 0)
