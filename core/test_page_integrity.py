from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import TemplateSyntaxError, engines
from django.test import SimpleTestCase, TestCase

from core.models import ModuleDefinition, SchoolModule
from schools.models import School, SchoolUser


# Superseded by core/workspace.html and not rendered by any view.
UNUSED_TEMPLATES = {"schools/dashboard_parent.html"}


class ProjectIntegrityTests(SimpleTestCase):
    """Catch breakage that only shows up on a fresh database or a live page."""

    def _local_app_paths(self):
        base = Path(settings.BASE_DIR).resolve()
        for config in apps.get_app_configs():
            path = Path(config.path).resolve()
            if path.parent == base:
                yield config.label, path

    def test_every_migrations_folder_is_a_python_package(self):
        # Without __init__.py Django silently ignores the migrations. The test
        # database still gets the tables, but a real deployment does not.
        missing = [
            label for label, path in self._local_app_paths()
            if (path / "migrations").is_dir()
            and not (path / "migrations" / "__init__.py").exists()
        ]
        self.assertEqual(missing, [])

    def test_every_project_template_compiles(self):
        engine = engines["django"].engine
        roots = [Path(settings.BASE_DIR) / "templates"]
        roots += [path / "templates" for _, path in self._local_app_paths()]
        broken = []
        for root in roots:
            for template in sorted(root.rglob("*.html")):
                if template.relative_to(root).as_posix() in UNUSED_TEMPLATES:
                    continue
                try:
                    engine.from_string(template.read_text(encoding="utf-8"))
                except TemplateSyntaxError as error:
                    broken.append(f"{template.relative_to(root)}: {error}")
        self.assertEqual(broken, [])


class CorePageSmokeTests(TestCase):
    """Open key pages through the real URL, middleware and template stack."""

    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(
            name="Smoke School", subdomain="smoke-school",
            email="smoke@example.test", status="active", is_demo=True,
        )
        for key in (
            "students", "academics", "timetable", "communication", "accounting", "hr-payroll",
        ):
            module = ModuleDefinition.objects.get(key=key)
            SchoolModule.objects.update_or_create(
                school=cls.school, module=module,
                defaults={
                    "is_installed": True, "is_enabled": True,
                    "entitlement_status": "not_required", "allowed_roles": [],
                },
            )
        cls.users = {}
        for role in ("admin", "teacher", "parent", "student"):
            user = get_user_model().objects.create_user(
                username=f"smoke-{role}", email=f"smoke-{role}@example.test",
            )
            SchoolUser.objects.create(user=user, school=cls.school, role=role, is_active=True)
            cls.users[role] = user

    def test_home_page_opens_for_every_role(self):
        for role, user in self.users.items():
            with self.subTest(role=role):
                self.client.force_login(user)
                self.assertEqual(self.client.get("/workspace/").status_code, 200)

    def test_hr_timetable_and_messages_open_for_an_administrator(self):
        self.client.force_login(self.users["admin"])
        for url in ("/hr/", "/hr/employees/", "/timetable/", "/timetable/classes/", "/messages/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_only_administrators_see_channel_configuration(self):
        notice = "Channel settings, templates and campaigns are available to school administrators."
        self.client.force_login(self.users["admin"])
        response = self.client.get("/messages/")
        self.assertContains(response, "Channel configuration")
        self.assertNotContains(response, notice)

        self.client.force_login(self.users["teacher"])
        response = self.client.get("/messages/")
        self.assertContains(response, notice)
        self.assertContains(response, "Internal conversations")
        self.assertNotContains(response, "Channel configuration")
