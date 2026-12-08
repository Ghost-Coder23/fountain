from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from schools.models import School, SchoolUser
from .models import ModuleDefinition
from .manifests import validate_module_manifest


class ModuleManifestValidationTests(TestCase):
    def setUp(self):
        self.valid_manifest = {
            "schema_version": "1.0",
            "key": "library-tools",
            "name": "Library Tools",
            "version": "1.2.0",
            "description": "Additional library workflows.",
            "category": "operations",
            "publisher": "Example Developer",
            "package": "library_tools",
            "dependencies": ["students"],
        }

    def test_valid_manifest_passes_without_loading_package(self):
        manifest, errors, warnings = validate_module_manifest(self.valid_manifest)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertEqual(manifest["key"], "library-tools")

    def test_invalid_semver_and_package_path_are_rejected(self):
        payload = dict(self.valid_manifest, version="latest", package="../unsafe")
        _manifest, errors, _warnings = validate_module_manifest(payload)
        self.assertTrue(any("semantic versioning" in error for error in errors))
        self.assertTrue(any("dotted Python package path" in error for error in errors))

    def test_unknown_fields_are_rejected(self):
        payload = dict(self.valid_manifest, execute="import os")
        _manifest, errors, _warnings = validate_module_manifest(payload)
        self.assertTrue(any("Unsupported manifest fields" in error for error in errors))

    def test_duplicate_dependencies_are_rejected(self):
        payload = dict(self.valid_manifest, dependencies=["students", "students"])
        _manifest, errors, _warnings = validate_module_manifest(payload)
        self.assertTrue(any("duplicates" in error for error in errors))

    def test_manifest_must_be_json_object(self):
        _manifest, errors, _warnings = validate_module_manifest(["not", "an", "object"])
        self.assertTrue(errors)


class DeveloperStudioAccessTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Developer Studio School",
            subdomain="developer-studio-school",
            email="developer-studio@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="studio-admin", password="studio-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)

    def test_school_admin_can_open_developer_studio(self):
        self.client.login(username="studio-admin", password="studio-password")
        response = self.client.get(reverse("core:developer_studio"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Manifest Validator")
        self.assertContains(response, "Module Manager")

    def test_non_admin_school_member_cannot_open_developer_studio(self):
        member = get_user_model().objects.create_user(
            username="studio-teacher", password="studio-password"
        )
        SchoolUser.objects.create(user=member, school=self.school, role="teacher", is_active=True)
        self.client.login(username="studio-teacher", password="studio-password")
        response = self.client.get(reverse("core:developer_studio"))
        self.assertEqual(response.status_code, 403)
