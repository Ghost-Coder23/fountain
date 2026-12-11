from django.test import SimpleTestCase
from .services import detect_report_request, detect_report_requests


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
