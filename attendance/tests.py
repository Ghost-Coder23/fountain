from types import SimpleNamespace

from django.test import SimpleTestCase

from .views import VALID_STATUSES, _can_correct_finalized


class AttendancePermissionRuleTests(SimpleTestCase):
    def test_only_school_admin_roles_can_correct_submitted_registers(self):
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="admin"),
        ))
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="headmaster"),
        ))
        self.assertFalse(_can_correct_finalized(
            SimpleNamespace(is_superuser=False),
            SimpleNamespace(role="teacher"),
        ))

    def test_superuser_can_correct_submitted_registers(self):
        self.assertTrue(_can_correct_finalized(
            SimpleNamespace(is_superuser=True), None
        ))

    def test_attendance_statuses_match_supported_register_values(self):
        self.assertEqual(VALID_STATUSES, {"present", "absent", "late", "excused"})
