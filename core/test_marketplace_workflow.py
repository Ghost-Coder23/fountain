"""End-to-end marketplace, navigation and onboarding behaviour for one school."""
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from core.app_navigation import APP_NAVIGATION
from core.models import ModuleDefinition, SchoolModule
from core.navigation import NavigationGate
from core.platform_views import MODULE_NAVIGATION
from core.services import activate_module, ensure_core_modules, install_module, user_can_access_module
from schools.models import CampusUserAssignment, School, SchoolRole, SchoolUser

User = get_user_model()


class MarketplaceTestCase(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Marketplace School", subdomain="marketplace", email="m@example.test", status="active",
        )
        self.admin = self.member("market-admin", "admin")
        ensure_core_modules(self.school)

    def member(self, username, role, **extra):
        user = User.objects.create_user(username=username, email=f"{username}@example.test")
        SchoolUser.objects.create(user=user, school=self.school, role=role, is_active=True, **extra)
        return user

    def enable(self, *keys):
        for key in keys:
            install_module(school=self.school, module_key=key)
            activate_module(school=self.school, module_key=key)

    def post(self, key, action, **data):
        return self.client.post(
            f"/apps/{key}/{action}/", data, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )

    def dependency_order(self):
        ordered = []

        def visit(module):
            for link in module.dependency_links.select_related("dependency"):
                visit(link.dependency)
            if module not in ordered:
                ordered.append(module)

        for module in ModuleDefinition.objects.filter(is_listed=True):
            visit(module)
        return ordered


class ModuleLifecycleWorkflowTests(MarketplaceTestCase):
    def test_every_optional_app_completes_its_lifecycle_on_a_new_school(self):
        self.client.force_login(self.admin)
        optional = [
            module for module in self.dependency_order()
            if not module.is_core and module.availability_status == "available"
        ]
        self.assertTrue(optional)
        for module in optional:
            with self.subTest(step="install", module=module.key):
                response = self.post(module.key, "install")
                self.assertEqual(response.status_code, 200, response.content)
                self.assertTrue(response.json()["is_enabled"], response.json())
        homes = {
            module.key: reverse(MODULE_NAVIGATION[module.key][0][1]) for module in optional
        }
        for key, url in homes.items():
            with self.subTest(step="open", module=key):
                self.assertEqual(self.client.get(url).status_code, 200)
        for module in reversed(optional):
            with self.subTest(step="deactivate and reactivate", module=module.key):
                self.assertEqual(self.post(module.key, "deactivate").status_code, 200)
                # Administrators retain the school workspace; the portal gate
                # applies to parent and student workspace accounts.
                if module.key != "portals":
                    self.assertEqual(self.client.get(homes[module.key]).status_code, 403)
                self.assertEqual(self.post(module.key, "activate").status_code, 200)
                self.assertEqual(self.client.get(homes[module.key]).status_code, 200)
                # Dependencies below can only be switched off once this one is.
                self.assertEqual(self.post(module.key, "deactivate").status_code, 200)

    def test_planned_apps_explain_that_they_cannot_be_installed(self):
        self.client.force_login(self.admin)
        for module in ModuleDefinition.objects.filter(availability_status="planned", is_listed=True):
            with self.subTest(module=module.key):
                response = self.post(module.key, "install")
                self.assertEqual(response.status_code, 400)
                self.assertFalse(SchoolModule.objects.filter(
                    school=self.school, module=module, is_installed=True
                ).exists())

    def test_every_menu_link_shown_to_an_administrator_opens(self):
        # Only the core apps are active, as on the school's first day.
        self.client.force_login(self.admin)
        response = self.client.get("/workspace/")
        for item in response.context["sidebar_modules"]:
            for child in item["children"]:
                with self.subTest(module=item["module"].key, link=child["url"]):
                    self.assertEqual(self.client.get(child["url"]).status_code, 200)

    def test_terms_are_available_before_examinations_is_installed(self):
        self.client.force_login(self.admin)
        self.assertFalse(SchoolModule.objects.filter(
            school=self.school, module__key="examinations", is_installed=True
        ).exists())
        self.assertEqual(self.client.get(reverse("results:term_list")).status_code, 200)

    def test_announcements_do_not_need_the_communication_app(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("notifications:announcements")).status_code, 200)


class HRPayrollAvailabilityTests(MarketplaceTestCase):
    def test_hr_payroll_is_installable_for_a_regular_school(self):
        self.assertFalse(self.school.is_demo)
        # Payroll journal posting integrates with Full Accounting; activate
        # that prerequisite before testing the HR & Payroll app lifecycle.
        self.enable("accounting")
        module = ModuleDefinition.objects.get(key="hr-payroll")
        self.assertEqual(module.availability_status, "available")
        self.client.force_login(self.admin)
        response = self.post("hr-payroll", "install")
        self.assertEqual(response.status_code, 200, response.content)
        installation = SchoolModule.objects.get(school=self.school, module=module)
        self.assertTrue(installation.is_installed)
        self.assertTrue(installation.is_enabled)

    def test_hr_and_payroll_pages_open_after_installation(self):
        self.enable("accounting", "hr-payroll")
        self.client.force_login(self.admin)
        for route in (
            "hr:dashboard", "hr:employee_list", "hr:department_list",
            "hr:contract_list", "hr:payroll_period_list", "hr:payroll_run_list",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200, response.content)

    def test_central_bursar_can_open_hr_payroll_when_app_is_enabled(self):
        self.enable("accounting", "hr-payroll")
        bursar = self.member("hr-central-bursar", "central_bursar")
        self.client.force_login(bursar)
        response = self.client.get(reverse("hr:dashboard"))
        self.assertEqual(response.status_code, 200, response.content)


class RoleAccessFormTests(MarketplaceTestCase):
    def setUp(self):
        super().setUp()
        self.enable("library")
        self.client.force_login(self.admin)

    def roles(self):
        return SchoolModule.objects.get(school=self.school, module__key="library").allowed_roles

    def test_newly_ticked_choice_wins_when_all_and_specific_roles_are_submitted(self):
        # The app is open to all, so "all roles" is still ticked in the form.
        response = self.post("library", "roles", allow_all_roles="on", allowed_roles=["teacher"])
        self.assertEqual(self.roles(), ["teacher"])
        self.assertIn("Open to: Teacher", response.json()["message"])
        # Now the app is restricted, and the administrator ticks "all roles".
        self.post("library", "roles", allow_all_roles="on", allowed_roles=["teacher"])
        self.assertEqual(self.roles(), [])

    def test_message_names_roles_without_permission_inside_the_app(self):
        response = self.post("library", "roles", allowed_roles=["teacher"])
        self.assertIn("no built-in permission in Library", response.json()["message"])


class NavigationMatchesAccessTests(MarketplaceTestCase):
    """A menu must never offer a page that answers 403 to the same person."""

    def setUp(self):
        super().setUp()
        self.enable(
            "attendance", "examinations", "fees", "communication", "timetable", "reports", "lms",
        )

    def assert_links_open(self, user):
        self.client.force_login(user)
        response = self.client.get("/workspace/")
        self.assertEqual(response.status_code, 200)
        urls = {item["url"] for item in response.context["active_modules"]}
        urls |= {item["url"] for item in response.context["dashboard_quick_actions"]}
        for item in response.context["sidebar_modules"]:
            urls |= {child["url"] for child in item["children"]}
        for url in sorted(urls):
            with self.subTest(user=user.username, url=url):
                self.assertNotIn(self.client.get(url).status_code, (403, 404, 500))
        return response

    def test_workspace_links_open_for_each_staff_role(self):
        for role in ("teacher", "secretary", "central_bursar", "senior"):
            self.assert_links_open(self.member(f"nav-{role}", role))

    def test_sidebar_never_offers_application_settings_to_a_teacher(self):
        self.client.force_login(self.member("nav-settings", "teacher"))
        response = self.client.get(reverse("academics:student_list"))
        labels = [
            child["label"] for item in response.context["sidebar_modules"] for child in item["children"]
        ]
        self.assertNotIn("Settings", labels)

    def test_gate_agrees_with_the_server_for_every_catalogue_route(self):
        user = self.member("nav-gate", "teacher")
        gate = NavigationGate(
            user=user, school=self.school,
            membership=SchoolUser.objects.get(user=user, school=self.school),
        )
        self.client.force_login(user)
        routes = {
            entry[1] for catalogue in (MODULE_NAVIGATION, APP_NAVIGATION)
            for entries in catalogue.values() for entry in entries
        }
        for route in sorted(routes):
            with self.subTest(route=route):
                opened = self.client.get(reverse(route)).status_code not in (403, 404, 500)
                self.assertEqual(gate.can_open(route), opened)

    def test_gate_agrees_for_a_custom_role_that_may_read_every_app(self):
        from core.permissions import MODULES
        keys = [
            module.key for module in self.dependency_order()
            if not module.is_core and module.availability_status == "available"
        ]
        self.enable(*keys)
        role = SchoolRole.objects.create(
            school=self.school, name="Observer",
            permissions={item["key"]: {"access": True, "read": True} for item in MODULES},
        )
        user = self.member("nav-observer", "secretary", custom_role=role)
        gate = NavigationGate(user=user, school=self.school, membership=SchoolUser.objects.get(user=user))
        self.client.force_login(user)
        routes = {route for entries in MODULE_NAVIGATION.values() for _label, route in entries}
        for route in sorted(routes):
            with self.subTest(route=route):
                opened = self.client.get(reverse(route)).status_code not in (403, 404, 500)
                self.assertEqual(gate.can_open(route), opened)

    def test_campus_bursar_sees_the_fees_app_restricted_to_bursars(self):
        user = self.member("nav-campus-bursar", "teacher")
        CampusUserAssignment.objects.create(
            school_user=SchoolUser.objects.get(user=user), campus=self.school.campuses.first(), role="bursar",
        )
        SchoolModule.objects.filter(school=self.school, module__key="fees").update(
            allowed_roles=["admin", "central_bursar"]
        )
        response = self.assert_links_open(user)
        self.assertIn("fees", {item["module"].key for item in response.context["active_modules"]})

    def test_custom_role_member_sees_only_the_permitted_app(self):
        self.enable("library")
        role = SchoolRole.objects.create(
            school=self.school, name="Librarian", permissions={"library": {"access": True, "read": True}},
        )
        response = self.assert_links_open(self.member("nav-librarian", "secretary", custom_role=role))
        self.assertEqual({item["module"].key for item in response.context["active_modules"]}, {"library"})
        self.assertEqual(self.client.get(reverse("fees:home")).status_code, 403)


class FamilyPortalAccessTests(MarketplaceTestCase):
    def setUp(self):
        super().setUp()
        from academics.models import ParentStudentLink
        self.enable("portals", "communication", "timetable", "attendance", "fees")
        self.parent = self.member("portal-parent", "parent")
        self.child = self.student("portal-child")
        self.stranger = self.student("portal-stranger")
        ParentStudentLink.objects.create(
            school=self.school, parent=SchoolUser.objects.get(user=self.parent), student=self.child,
        )

    def student(self, username):
        from academics.models import Student
        user = self.member(username, "student")
        return Student.objects.create(
            user=user, school=self.school, school_user=SchoolUser.objects.get(user=user),
            admission_number=username.upper(), gender="F", address="Harare",
        )

    def test_parent_opens_every_link_for_their_own_child_only(self):
        self.client.force_login(self.parent)
        card = self.client.get("/workspace/").context["parent_children"][0]
        for key in ("attendance_url", "fee_url", "timetable_url"):
            with self.subTest(link=key):
                self.assertEqual(self.client.get(card[key]).status_code, 200)
                other = card[key].replace(str(self.child.pk), str(self.stranger.pk))
                self.assertEqual(self.client.get(other).status_code, 404)
        self.assertEqual(self.client.get(reverse("timetable:dashboard")).status_code, 403)

    def test_disabling_portal_blocks_parent_workspace_but_not_admin_workspace(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.post("portals", "deactivate").status_code, 200)
        self.assertEqual(self.client.get("/workspace/").status_code, 200)
        self.client.force_login(self.parent)
        self.assertEqual(self.client.get("/workspace/").status_code, 403)

    def test_linked_parent_can_open_messages_and_notifications(self):
        self.client.force_login(self.parent)
        for route in ("messaging:list", "notifications:list", "notifications:announcements"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_allow_list_still_excludes_parents(self):
        SchoolModule.objects.filter(school=self.school, module__key="communication").update(
            allowed_roles=["teacher"]
        )
        self.assertFalse(user_can_access_module(
            user=self.parent, school=self.school, module_key="communication",
        ))


class SchoolOnboardingTests(TestCase):
    def test_platform_owner_creates_the_first_school_and_headmaster_signs_in(self):
        owner = User.objects.create_superuser("owner", "owner@example.test", "pass-Word-123")
        self.client.force_login(owner)
        self.assertRedirects(self.client.get("/workspace/"), reverse("superadmin:school_setup"))
        response = self.client.post(reverse("superadmin:school_setup"), {
            "name": "First School", "subdomain": "first", "headmaster_first_name": "Ruth",
            "headmaster_last_name": "Dube", "headmaster_email": "ruth@example.test",
            "headmaster_password": "Str0ng-Pass-77", "headmaster_password_confirm": "Str0ng-Pass-77",
        })
        self.assertRedirects(response, "/workspace/")
        school = School.objects.get()
        self.assertTrue(school.campuses.filter(is_default=True).exists())
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {
            "username": "ruth@example.test", "password": "Str0ng-Pass-77",
        })
        self.assertRedirects(response, "/workspace/")

    def test_headmaster_needs_a_different_email_from_the_platform_owner(self):
        owner = User.objects.create_superuser("owner", "owner@example.test", "pass-Word-123")
        self.client.force_login(owner)
        response = self.client.post(reverse("superadmin:school_setup"), {
            "name": "First School", "subdomain": "first", "headmaster_first_name": "Ruth",
            "headmaster_last_name": "Dube", "headmaster_email": "OWNER@example.test",
            "headmaster_password": "Str0ng-Pass-77", "headmaster_password_confirm": "Str0ng-Pass-77",
        })
        self.assertContains(response, "A user with this email already exists.")
        self.assertFalse(School.objects.exists())

    def test_a_second_school_cannot_replace_the_existing_one(self):
        School.objects.create(name="Real School", subdomain="real", email="r@example.test", status="active")
        owner = User.objects.create_superuser("owner", "owner@example.test", "pass-Word-123")
        self.client.force_login(owner)
        self.assertRedirects(
            self.client.get(reverse("superadmin:school_setup")), reverse("superadmin:dashboard")
        )
        self.assertEqual(self.client.get(reverse("admin:schools_school_add")).status_code, 403)
        with patch.dict(os.environ, {"DJANGO_BOOTSTRAP_ADMIN_PASSWORD": "pass-Word-123"}):
            with self.assertRaises(CommandError):
                call_command("bootstrap_academialink")
        self.assertEqual(School.objects.count(), 1)
