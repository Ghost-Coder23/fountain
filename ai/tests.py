from django.test import SimpleTestCase
from .services import _aggregate_context, detect_report_request, detect_report_requests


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
