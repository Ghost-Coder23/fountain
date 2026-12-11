from django.test import SimpleTestCase, override_settings
from .models import AIWorkspaceAccess
from .services import _aggregate_context, detect_report_request, detect_report_requests, detect_data_question


class AIReportIntentTests(SimpleTestCase):
    def test_detects_attendance_report(self):
        self.assertEqual(detect_report_request("Generate the attendance report"), "attendance")

    def test_detects_outstanding_fees_report(self):
        self.assertEqual(detect_report_request("Please generate an outstanding fees report"), "fee_invoices")

    def test_detects_academic_performance_report(self):
        self.assertEqual(detect_report_request("Generate the academic performance report"), "results")

    def test_does_not_treat_general_question_as_report(self):
        self.assertIsNone(detect_report_request("How can I improve parent engagement?"))

    def test_detects_multiple_report_requests(self):
        reports = detect_report_requests("Generate the attendance, outstanding fees and academic performance reports")
        self.assertEqual(reports, ["attendance", "fee_invoices", "results"])

    def test_aggregate_context_excludes_personal_identifiers(self):
        summary = _aggregate_context(
            ["Student Name", "Student", "Parent Phone", "Attendance"],
            [["Example Student", "Example Student", "0771234567", "Present"], ["Another Student", "Another Student", "0777654321", "Absent"]],
            {},
        )
        self.assertNotIn("Student Name", summary["field_summaries"])
        self.assertNotIn("Student", summary["field_summaries"])
        self.assertNotIn("Parent Phone", summary["field_summaries"])
        self.assertEqual(summary["field_summaries"]["Attendance"], {"Present": 1, "Absent": 1})

    def test_detects_financial_statement_reports(self):
        self.assertEqual(detect_report_requests("Generate the financial statements"), ["financial_statements"])

    def test_detects_lms_submission_report(self):
        self.assertEqual(detect_report_requests("Generate the assignment submissions report"), ["lms_submissions"])

    def test_detects_lms_quiz_report(self):
        self.assertEqual(detect_report_requests("Generate the LMS quiz attempts report"), ["lms_quiz_attempts"])

    def test_detects_restricted_discipline_report(self):
        self.assertEqual(detect_report_requests("Generate the safeguarding report"), ["discipline_cases"])

    def test_detects_lms_data_question(self):
        self.assertEqual(detect_data_question("How are assignment submissions progressing?"), "lms_submissions")

    def test_detects_discipline_data_question(self):
        self.assertEqual(detect_data_question("Summarise discipline incidents"), "discipline_cases")



class AIProviderTokenEncryptionTests(SimpleTestCase):
    @override_settings(ACADEMIALINK_AI_ENCRYPTION_KEY="test-only-stable-encryption-secret")
    def test_provider_token_is_encrypted_and_can_be_decrypted(self):
        access = AIWorkspaceAccess()
        token = "sk-or-v1-example-token-value-that-is-long-enough"
        access.set_provider_api_key(token)
        self.assertNotEqual(access.provider_api_key_encrypted, token)
        self.assertTrue(access.provider_is_configured)
        self.assertEqual(access.get_provider_api_key(), token)

    @override_settings(ACADEMIALINK_AI_ENCRYPTION_KEY="test-only-stable-encryption-secret")
    def test_clearing_provider_token_disables_ai(self):
        access = AIWorkspaceAccess()
        access.set_provider_api_key("sk-or-v1-example-token-value-that-is-long-enough")
        access.set_provider_api_key("")
        self.assertFalse(access.provider_is_configured)
        self.assertEqual(access.get_provider_api_key(), "")
