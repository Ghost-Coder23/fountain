from django.contrib.auth import get_user_model
from django.test import TestCase
from unittest.mock import patch
import base64
import json
from django.urls import reverse

from schools.models import School, SchoolUser
from .models import ExtensionSubmission, ModuleDefinition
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



class GitHubRepositoryInspectionTests(TestCase):
    def test_only_canonical_public_github_repository_urls_are_accepted(self):
        from .github_extensions import GitHubInspectionError, parse_public_repository_url

        self.assertEqual(
            parse_public_repository_url("https://github.com/acme/library-tools.git"),
            ("acme", "library-tools"),
        )
        for url in (
            "http://github.com/acme/library-tools",
            "https://evil.example/acme/library-tools",
            "https://github.com/acme/library-tools/tree/main",
            "https://user:pass@github.com/acme/library-tools",
        ):
            with self.subTest(url=url), self.assertRaises(GitHubInspectionError):
                parse_public_repository_url(url)

    @patch("core.github_extensions._github_get")
    def test_repository_inspection_reads_manifest_and_commit_ci(self, github_get):
        from .github_extensions import inspect_public_repository

        manifest = {
            "schema_version": "1.0",
            "key": "library-tools",
            "name": "Library Tools",
            "version": "1.0.0",
            "description": "Library extension.",
            "category": "operations",
            "package": "library_tools",
        }
        encoded = base64.b64encode(json.dumps(manifest).encode()).decode()
        github_get.side_effect = [
            {"private": False, "archived": False, "default_branch": "main"},
            {"sha": "a" * 40},
            {"type": "file", "encoding": "base64", "content": encoded},
            {"workflow_runs": [{
                "head_sha": "a" * 40,
                "status": "completed",
                "conclusion": "success",
            }]},
        ]
        result = inspect_public_repository("https://github.com/acme/library-tools")
        self.assertEqual(result["commit_sha"], "a" * 40)
        self.assertEqual(result["manifest"]["key"], "library-tools")
        self.assertEqual(result["ci_status"], "completed")
        self.assertEqual(result["ci_conclusion"], "success")
        self.assertEqual(github_get.call_count, 4)


class ExtensionRevisionHistoryTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Revision History School",
            subdomain="revision-history-school",
            email="revision-history@example.test",
            status="active",
        )
        self.admin = get_user_model().objects.create_user(
            username="revision-admin", password="revision-password"
        )
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin", is_active=True)
        self.manifest_v1 = {
            "schema_version": "1.0", "key": "library-tools", "name": "Library Tools",
            "version": "1.0.0", "description": "Library extension.",
            "category": "operations", "package": "library_tools", "dependencies": [],
        }

    @patch("core.github_extensions.inspect_public_repository")
    def test_new_commit_preserves_approved_revision_and_platform_can_restore_it(self, inspect):
        previous = ExtensionSubmission.objects.create(
            school=self.school,
            repository_url="https://github.com/acme/library-tools",
            repository_owner="acme", repository_name="library-tools", branch="main",
            commit_sha="a" * 40, manifest=self.manifest_v1,
            validation_results={"ok": True, "errors": [], "warnings": []},
            ci_status="completed", ci_conclusion="success", status="approved",
        )
        next_manifest = dict(self.manifest_v1, version="1.1.0")
        inspect.return_value = {
            "owner": "acme", "repository": "library-tools",
            "repository_url": "https://github.com/acme/library-tools", "branch": "main",
            "commit_sha": "b" * 40, "manifest": next_manifest,
            "ci_status": "completed", "ci_conclusion": "success",
        }
        self.client.login(username="revision-admin", password="revision-password")
        response = self.client.post(
            reverse("core:developer_studio"),
            {"action": "connect_repository", "repository_url": "https://github.com/acme/library-tools"},
        )
        self.assertEqual(response.status_code, 302)
        previous.refresh_from_db()
        self.assertEqual(previous.commit_sha, "b" * 40)
        self.assertEqual(previous.status, "draft")
        self.assertEqual(previous.version_history[0]["commit_sha"], "a" * 40)
        self.assertEqual(previous.version_history[0]["status"], "approved")

        reviewer = get_user_model().objects.create_superuser(
            username="revision-reviewer", email="revision-reviewer@example.test", password="review-password"
        )
        self.client.force_login(reviewer)
        response = self.client.post(
            reverse("core:developer_studio"),
            {"action": "restore_approved_version", "submission_id": previous.pk, "commit_sha": "a" * 40},
        )
        self.assertEqual(response.status_code, 302)
        previous.refresh_from_db()
        self.assertEqual(previous.commit_sha, "a" * 40)
        self.assertEqual(previous.manifest["version"], "1.0.0")
        self.assertEqual(previous.status, "approved")

    @patch("core.github_extensions.inspect_public_repository")
    def test_update_cannot_reuse_or_decrease_the_previous_semver(self, inspect):
        submission = ExtensionSubmission.objects.create(
            school=self.school,
            repository_url="https://github.com/acme/library-tools",
            repository_owner="acme", repository_name="library-tools", branch="main",
            commit_sha="a" * 40, manifest=self.manifest_v1,
            validation_results={"ok": True, "errors": [], "warnings": []},
            ci_status="completed", ci_conclusion="success", status="approved",
        )
        inspect.return_value = {
            "owner": "acme", "repository": "library-tools",
            "repository_url": "https://github.com/acme/library-tools", "branch": "main",
            "commit_sha": "c" * 40, "manifest": self.manifest_v1,
            "ci_status": "completed", "ci_conclusion": "success",
        }
        self.client.login(username="revision-admin", password="revision-password")
        self.client.post(
            reverse("core:developer_studio"),
            {"action": "connect_repository", "repository_url": "https://github.com/acme/library-tools"},
        )
        submission.refresh_from_db()
        self.assertFalse(submission.validation_results["ok"])
        self.assertTrue(any("increase the version number" in error for error in submission.validation_results["errors"]))


class AppToggleShortcutTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="App Toggle School", subdomain="app-toggle-school",
            email="app-toggle@example.test", status="active",
        )
        self.admin = get_user_model().objects.create_user(
            username="toggle-admin", password="toggle-password"
        )
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin", is_active=True)
        self.module = ModuleDefinition.objects.create(
            key="toggle-test-app", name="Toggle test app", app_label="toggle_test_app", category="operations",
            is_core=False, is_listed=True,
        )
        from .models import SchoolModule
        self.installation = SchoolModule.objects.create(
            school=self.school, module=self.module, is_installed=True, is_enabled=True,
        )

    def test_apps_catalogue_renders_one_tap_switch_for_installed_modules(self):
        self.client.login(username="toggle-admin", password="toggle-password")
        response = self.client.get(reverse("core:apps"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'role="switch"')
        self.assertContains(response, "Turn app off")

    def test_switch_target_deactivates_module_without_uninstalling_it(self):
        self.client.login(username="toggle-admin", password="toggle-password")
        response = self.client.post(reverse("core:deactivate_module", args=[self.module.key]))
        self.assertEqual(response.status_code, 302)
        self.installation.refresh_from_db()
        self.assertTrue(self.installation.is_installed)
        self.assertFalse(self.installation.is_enabled)


class ExtensionSubmissionWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Extension Review School",
            subdomain="extension-review-school",
            email="extension-review@example.test",
            status="active",
        )
        self.admin = get_user_model().objects.create_user(
            username="extension-admin", password="extension-password"
        )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True
        )
        self.manifest = {
            "schema_version": "1.0",
            "key": "library-tools",
            "name": "Library Tools",
            "version": "1.0.0",
            "description": "Library extension.",
            "category": "operations",
            "package": "library_tools",
            "dependencies": [],
        }

    @patch("core.github_extensions.inspect_public_repository")
    def test_school_admin_can_connect_repository_as_draft(self, inspect):
        inspect.return_value = {
            "owner": "acme",
            "repository": "library-tools",
            "repository_url": "https://github.com/acme/library-tools",
            "branch": "main",
            "commit_sha": "a" * 40,
            "manifest": self.manifest,
            "ci_status": "completed",
            "ci_conclusion": "success",
        }
        self.client.login(username="extension-admin", password="extension-password")
        response = self.client.post(
            reverse("core:developer_studio"),
            {"action": "connect_repository", "repository_url": "https://github.com/acme/library-tools"},
        )
        self.assertEqual(response.status_code, 302)
        submission = ExtensionSubmission.objects.get(school=self.school)
        self.assertEqual(submission.status, "draft")
        self.assertTrue(submission.validation_results["ok"])

    def test_school_admin_cannot_approve_platform_submissions(self):
        submission = ExtensionSubmission.objects.create(
            school=self.school,
            repository_url="https://github.com/acme/library-tools",
            repository_owner="acme",
            repository_name="library-tools",
            branch="main",
            commit_sha="a" * 40,
            manifest=self.manifest,
            validation_results={"ok": True, "errors": [], "warnings": []},
            ci_status="completed",
            ci_conclusion="success",
            status="submitted",
        )
        self.client.login(username="extension-admin", password="extension-password")
        response = self.client.post(
            reverse("core:developer_studio"),
            {"action": "approve_extension", "submission_id": submission.pk},
        )
        self.assertEqual(response.status_code, 403)
        submission.refresh_from_db()
        self.assertEqual(submission.status, "submitted")

    def test_platform_approval_requires_successful_ci_for_inspected_commit(self):
        submission = ExtensionSubmission.objects.create(
            school=self.school,
            repository_url="https://github.com/acme/library-tools",
            repository_owner="acme",
            repository_name="library-tools",
            branch="main",
            commit_sha="a" * 40,
            manifest=self.manifest,
            validation_results={"ok": True, "errors": [], "warnings": []},
            ci_status="stale",
            ci_conclusion="",
            status="submitted",
        )
        reviewer = get_user_model().objects.create_superuser(
            username="platform-reviewer",
            email="reviewer@example.test",
            password="review-password",
        )
        self.client.force_login(reviewer)
        url = reverse("core:developer_studio")
        self.client.post(url, {"action": "approve_extension", "submission_id": submission.pk})
        submission.refresh_from_db()
        self.assertEqual(submission.status, "submitted")

        submission.ci_status = "completed"
        submission.ci_conclusion = "success"
        submission.save()
        self.client.post(url, {"action": "approve_extension", "submission_id": submission.pk})
        submission.refresh_from_db()
        self.assertEqual(submission.status, "approved")
        self.assertEqual(submission.reviewed_by, reviewer)
