"""The app shell: navigation hand-off, application links and icons."""
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponseRedirect
from django.test import RequestFactory, SimpleTestCase, TestCase

from academics.models import Student
from ai.templatetags.ai_text import ai_text
from core.app_navigation import APP_NAVIGATION
from core.models import ModuleDefinition, SchoolModule
from core.navigation_middleware import NavigationMiddleware
from core.templatetags.app_icons import APP_COLOURS
from schools.models import School, SchoolUser


class NavigationMiddlewareTests(SimpleTestCase):
    def respond(self, location, **headers):
        middleware = NavigationMiddleware(lambda request: HttpResponseRedirect(location))
        return middleware(RequestFactory().get("/fees/", **headers))

    def test_redirects_to_other_sites_are_handed_to_the_browser(self):
        response = self.respond(
            "https://pay.example.test/checkout", HTTP_X_ACADEMIALINK_NAVIGATION="1"
        )
        self.assertNotIn("Location", response)
        self.assertEqual(
            response["X-AcademiaLink-Location"], "https://pay.example.test/checkout"
        )

    def test_ordinary_requests_and_local_redirects_are_unchanged(self):
        self.assertEqual(self.respond("https://pay.example.test/")["Location"], "https://pay.example.test/")
        self.assertEqual(
            self.respond("/apps/", HTTP_X_ACADEMIALINK_NAVIGATION="1")["Location"], "/apps/"
        )


class ApplicationIconTests(TestCase):
    def test_every_application_has_its_own_icon(self):
        sprite = (Path(settings.BASE_DIR) / "static/icons/academialink-apps.svg").read_text("utf-8")
        symbols = set(re.findall(r'<symbol[^>]*id="([^"]+)"', sprite))
        for key in ModuleDefinition.objects.values_list("key", flat=True):
            self.assertIn(key, APP_COLOURS)
            self.assertIn(key, symbols)
        self.assertIn("app", symbols)


class ApplicationLinkTests(TestCase):
    """Nobody should be offered a page that then refuses to open."""

    def test_every_link_offered_to_each_role_opens(self):
        school = School.objects.create(
            name="Link School", subdomain="link-school",
            email="links@example.test", status="active", is_demo=True,
        )
        for module in ModuleDefinition.objects.all():
            SchoolModule.objects.update_or_create(
                school=school, module=module,
                defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "active"},
            )
        for role in ("headmaster", "admin", "secretary", "teacher", "parent", "student"):
            user = get_user_model().objects.create_user(
                username=f"link-{role}", email=f"{role}@example.test", first_name=role, last_name="Link",
            )
            membership = SchoolUser.objects.create(user=user, school=school, role=role, is_active=True)
            if role == "student":
                Student.objects.create(
                    user=user, school=school, school_user=membership,
                    admission_number="LINK-1", gender="F", address="Harare",
                )
            self.client.force_login(user)
            home = self.client.get("/workspace/")
            self.assertEqual(home.status_code, 200, role)
            links = {
                child["url"]
                for item in (home.context["sidebar_modules"] or [])
                for child in item["children"]
            }
            links.update(re.findall(r'class="al-app-tile" href="([^"]+)"', home.content.decode()))
            for url in sorted(links):
                with self.subTest(role=role, url=url):
                    self.assertEqual(self.client.get(url, follow=True).status_code, 200)

    def test_navigation_routes_have_labels_and_icons(self):
        for key, entries in APP_NAVIGATION.items():
            for label, route, icon in entries:
                self.assertTrue(label and route and icon, key)


class AssistantTextTests(SimpleTestCase):
    def test_markdown_is_formatted(self):
        html = ai_text("**Bold**\n- one\n- two\n\n| A | B |\n|---|---|\n| 1 | 2 |")
        self.assertIn("<strong>Bold</strong>", html)
        self.assertIn("<li>one</li><li>two</li>", html)
        self.assertIn("<td>1</td><td>2</td>", html)

    def test_answers_cannot_add_markup(self):
        self.assertNotIn("<script", ai_text("<script>alert(1)</script> **<img src=x>**"))
