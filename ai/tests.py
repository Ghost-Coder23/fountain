import json
from io import BytesIO
from openpyxl import Workbook
from unittest.mock import patch
from django.test import SimpleTestCase, TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import get_template
from .views import _read_import_file, _prepare_import_records, _resolve_ai_module_context
from .models import AIWorkspaceAccess, AIImportBatch, AIConversation
from schools.models import School
from academics.models import Student, StudentCampusEnrollment
from .student_imports import prepare_student_roster, create_student_roster
from .services import DATA_QUESTION_KEYWORDS, REPORT_PERMISSION_MODULES, _aggregate_context, require_ai_dataset_permission, detect_report_request, detect_report_requests, detect_data_question, detect_data_questions, request_completion
from reports.report_builder_views import REPORTS
from .knowledge import retrieve_product_documentation, _documentation_sections
from core.permissions import default_role_permissions


class AIProductKnowledgeTests(SimpleTestCase):
    def test_product_guide_covers_all_major_application_areas(self):
        guide = "\n".join(heading for heading, _body in _documentation_sections())
        for term in (
            "Students, admissions and guardians", "Academics", "Timetable",
            "Attendance", "Examinations and results", "Fees", "Basic Accounting",
            "Full Accounting", "Human Resources and Payroll", "Communication Centre",
            "Reports and Analytics", "Library", "Learning Management System",
            "Hostel and Boarding", "Transport", "Canteen and Meals", "Inventory",
            "Health and Clinic", "Discipline and Safeguarding", "Parent and Student Portal",
            "Users, Roles and Access Control", "School Settings and Campuses", "Audit Trail",
        ):
            with self.subTest(term=term):
                self.assertIn(term, guide)

    def test_financial_trend_questions_resolve_live_financial_data(self):
        for prompt in ("Show me our financial trends", "Analyse monthly income and expenses", "What is the revenue trend?"):
            with self.subTest(prompt=prompt):
                self.assertIn("financial_statements", detect_data_questions(prompt))

    def test_contextual_retrieval_returns_relevant_module_workflow(self):
        guide = retrieve_product_documentation(
            "How do I publish a timetable?", context_module="timetable", limit=3
        )
        self.assertIn("Timetable", guide)
        self.assertIn("conflicts", guide.lower())
        self.assertIn("published", guide.lower())

    def test_role_defaults_allow_ai_help_without_granting_operational_approval(self):
        for role in ("central_bursar", "secretary", "teacher", "senior", "student", "parent"):
            with self.subTest(role=role):
                permissions = default_role_permissions(role)["ai"]
                self.assertTrue(permissions["access"])
                self.assertTrue(permissions["read"])
                self.assertTrue(permissions["create"])
                self.assertFalse(permissions["approve"])
                self.assertFalse(permissions["delete"])


class AIReportIntentTests(SimpleTestCase):
    def test_assistant_chat_uses_a_bounded_internal_scroll_region(self):
        from pathlib import Path
        template_path = Path(__file__).parent / "templates" / "ai" / "assistant.html"
        source = template_path.read_text()
        self.assertIn(".ai-scroll{flex:1 1 0;min-height:0;overflow-x:hidden;overflow-y:auto", source)
        self.assertIn("overflow-anchor:none", source)
        self.assertIn("box.scrollTop=box.scrollHeight", source)
        self.assertIn("window.scrollTo({top:pageScrollY,left:0,behavior:\"instant\"})", source)
        self.assertIn('const box=document.getElementById("ai-scroll");', source)
        self.assertIn('data-ai-import-confirm', source)
        self.assertIn("{% if can_manage_ai and request.GET.embedded != \"1\" %}", source)
        self.assertIn("or not can_manage_ai", source)

    def test_contextual_ai_launcher_opens_a_drawer_without_leaving_module(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        base = (root / "templates" / "base_academialink.html").read_text()
        drawer_js = (root / "static" / "js" / "academialink-ai-drawer.js").read_text()
        self.assertIn('id="al-ai-launcher"', base)
        self.assertIn('id="al-ai-frame"', base)
        self.assertIn('data-ai-module=', base)
        self.assertIn("url.searchParams.set('embedded','1')", drawer_js)
        self.assertIn("event.preventDefault();open(url.href);", drawer_js)

    def test_embedded_ai_keeps_context_when_starting_or_switching_conversations(self):
        from pathlib import Path
        template_path = Path(__file__).parent / "templates" / "ai" / "assistant.html"
        source = template_path.read_text()
        self.assertIn("request.GET.embedded == '1'", source)
        self.assertIn("module={{ context_module|urlencode }}", source)

    def test_contextual_assistant_resolves_module_names_and_legacy_aliases(self):
        self.assertEqual(_resolve_ai_module_context("fees"), ("fees", "Fees"))
        self.assertEqual(_resolve_ai_module_context("results"), ("examinations", "Examinations"))
        self.assertEqual(_resolve_ai_module_context("hr"), ("hr-payroll", "HR & Payroll"))
        self.assertEqual(_resolve_ai_module_context("finance"), ("accounting", "Full Accounting"))
        self.assertEqual(_resolve_ai_module_context("analytics"), ("reports", "Reports & Analytics"))
        self.assertEqual(_resolve_ai_module_context("not-a-module"), ("", ""))

    def test_every_report_builder_dataset_has_an_ai_data_intent(self):
        self.assertTrue(set(REPORTS).issubset(DATA_QUESTION_KEYWORDS))

    def test_every_report_builder_dataset_has_a_module_permission_mapping(self):
        self.assertTrue(set(REPORTS).issubset(REPORT_PERMISSION_MODULES))
        self.assertEqual(REPORT_PERMISSION_MODULES["fee_invoices"], "fees")
        self.assertEqual(REPORT_PERMISSION_MODULES["results"], "examinations")
        self.assertEqual(REPORT_PERMISSION_MODULES["lms_submissions"], "academics")

    def test_operational_datasets_have_explicit_module_permissions(self):
        expected = {
            "admission_applications": "academics",
            "parent_links": "students",
            "timetable_entries": "academics",
            "supplier_bills": "accounting",
            "supplier_payments": "accounting",
            "bank_reconciliations": "accounting",
            "library_purchase_orders": "library",
            "notifications": "communication",
            "announcements": "communication",
            "audit_events": "users",
            "staff_directory": "users",
        }
        for dataset, module in expected.items():
            with self.subTest(dataset=dataset):
                self.assertEqual(REPORT_PERMISSION_MODULES[dataset], module)
                self.assertIn(dataset, DATA_QUESTION_KEYWORDS)

    def test_hr_report_datasets_require_hr_payroll_permission(self):
        expected = {
            "hr_employees": "hr-payroll",
            "hr_contracts": "hr-payroll",
            "hr_attendance": "hr-payroll",
            "hr_leave": "hr-payroll",
            "hr_overtime": "hr-payroll",
            "hr_payroll": "hr-payroll",
            "hr_loans": "hr-payroll",
        }
        for dataset, module in expected.items():
            with self.subTest(dataset=dataset):
                self.assertEqual(REPORT_PERMISSION_MODULES[dataset], module)
                self.assertIn(dataset, DATA_QUESTION_KEYWORDS)

    def test_detects_hr_data_questions(self):
        examples = [
            ("hr_employees", "How many employees are on the staff register?"),
            ("hr_contracts", "Show employment contracts"),
            ("hr_attendance", "Summarise staff attendance"),
            ("hr_leave", "How much staff leave has been approved?"),
            ("hr_overtime", "How many overtime hours were approved?"),
            ("hr_payroll", "Summarise payroll costs and net pay"),
            ("hr_loans", "What are the outstanding staff advances?"),
        ]
        for expected, question in examples:
            with self.subTest(question=question):
                self.assertEqual(detect_data_question(question), expected)

    def test_detects_operational_data_questions(self):
        examples = [
            ("admission_applications", "How many admission applications were received?"),
            ("parent_links", "How many parent accounts are linked?"),
            ("timetable_entries", "Show the published class timetable"),
            ("supplier_bills", "What are our supplier bills?"),
            ("supplier_payments", "How much did we pay to suppliers?"),
            ("bank_reconciliations", "Show bank reconciliation status"),
            ("library_purchase_orders", "How many library purchase orders were made?"),
            ("notifications", "How many unread notifications do I have?"),
            ("announcements", "Show active school announcements"),
            ("audit_events", "Summarise the audit trail"),
            ("staff_directory", "How many teachers and staff do we have?"),
        ]
        for expected, question in examples:
            with self.subTest(question=question):
                self.assertEqual(detect_data_question(question), expected)
    def test_detects_hr_payroll_report(self):
        self.assertEqual(detect_report_request("Generate the payroll report"), "hr_payroll")

    def test_detects_employee_loan_report(self):
        self.assertEqual(detect_report_request("Generate the employee loans report"), "hr_loans")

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

    def test_aggregate_context_excludes_employee_and_loan_identifiers(self):
        summary = _aggregate_context(
            ["Employee", "Employee No.", "Contract No.", "Loan Reference", "Description", "Amount"],
            [["Example Employee", "EMP-001", "CON-001", "ADV-001", "Medical emergency", "100.00"]],
            {},
        )
        self.assertEqual(summary["field_summaries"], {"Amount": {"100.00": 1}})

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

    def test_detects_multiple_live_data_domains_in_one_question(self):
        self.assertEqual(
            set(detect_data_questions("Compare attendance, outstanding fees and library loans")),
            {"attendance", "fee_invoices", "library_loans"},
        )

    def test_detects_data_questions_for_all_report_builder_domains(self):
        examples = {
            "transport_runs": "How many bus trips were completed?",
            "transport_maintenance": "Show vehicle servicing and maintenance costs",
            "hostel_roll_calls": "Summarise boarding attendance",
            "hostel_leave_passes": "How many hostel leave passes were issued?",
            "hostel_visitors": "Summarise boarding visitors",
            "hostel_inspections": "Show dormitory inspection results",
            "library_copies": "How many books are in the library catalogue?",
            "library_reservations": "How many books are reserved?",
            "inventory_stocktakes": "Show the latest stocktake variance",
            "hr_employees": "Show the HR employee register",
            "hr_contracts": "Show employment contracts",
            "hr_attendance": "Summarise staff attendance",
            "hr_leave": "Show staff leave balances",
            "hr_overtime": "Show overtime hours",
            "hr_payroll": "Show payroll components",
            "hr_loans": "Show employee loan repayments",
        }
        for expected, question in examples.items():
            with self.subTest(question=question):
                self.assertEqual(detect_data_question(question), expected)

    def test_detects_discipline_data_question(self):
        self.assertEqual(detect_data_question("Summarise discipline incidents"), "discipline_cases")

    def test_detects_natural_language_library_questions(self):
        examples = [
            ("library_reservations", "How many books are reserved?"),
            ("library_reservations", "Show books on hold"),
            ("library_copies", "How many books are in the library?"),
            ("library_loans", "How many books have been checked out?"),
        ]
        for expected, question in examples:
            with self.subTest(question=question):
                self.assertEqual(detect_data_question(question), expected)




    @patch("ai.services.get_default_school")
    @patch("schools.models.SchoolUser.objects.filter")
    def test_student_and_parent_accounts_can_read_only_personal_datasets(self, membership_filter, get_school):
        from types import SimpleNamespace
        from django.core.exceptions import PermissionDenied

        get_school.return_value = SimpleNamespace(pk=1, name="Example School")
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True, is_superuser=False))
        personal = {"students", "attendance", "results", "fee_invoices", "fee_payments", "lms_submissions", "lms_quiz_attempts"}
        for role in ("student", "parent"):
            with self.subTest(role=role):
                membership_filter.return_value.first.return_value = SimpleNamespace(role=role)
                for dataset in personal:
                    self.assertEqual(require_ai_dataset_permission(request, dataset, "read").pk, 1)
                for dataset in ("staff_directory", "hr_payroll", "discipline_cases", "parent_links"):
                    with self.subTest(dataset=dataset):
                        with self.assertRaises(PermissionDenied):
                            require_ai_dataset_permission(request, dataset, "read")
                with self.assertRaises(PermissionDenied):
                    require_ai_dataset_permission(request, "fee_invoices", "export")

    def test_ai_financial_statements_apply_authorised_campus_scope(self):
        from pathlib import Path
        source = (Path(__file__).parent / "services.py").read_text()
        start = source.index("def _financial_data_context(")
        end = source.index("\ndef ", start + 5)
        financial_context = source[start:end]
        self.assertIn("_accessible_campus_ids(request, school)", financial_context)
        self.assertIn("period.filter(entry__campus_id__in=campus_ids)", financial_context)
        self.assertIn("cumulative.filter(entry__campus_id__in=campus_ids)", financial_context)

    def test_teacher_ai_context_is_scoped_to_assigned_classes_and_subjects(self):
        from pathlib import Path
        source = (Path(__file__).parent / "services.py").read_text()
        self.assertIn("teacher=membership, school=school", source)
        self.assertIn("class_teacher=membership", source)
        self.assertIn("class_section_id__in=section_ids", source)
        self.assertIn("subject_id__in=assigned_subject_ids", source)
        self.assertIn('status__in=("approved", "locked")', source)
        self.assertIn("Teachers may use AI analysis only for assigned-class academic data.", source)
        self.assertIn("action != \"read\" or report_type not in {\"students\", \"attendance\", \"results\"}", source)
        self.assertIn("exports are not enabled", source)
        self.assertIn("Do not reveal individual learner identities", source)

    def test_personal_ai_context_uses_explicit_linked_students_and_hides_unapproved_marks(self):
        from pathlib import Path
        source = (Path(__file__).parent / "services.py").read_text()
        self.assertIn("parent=membership, student__school=school, student__is_active=True", source)
        self.assertIn('status__in=("approved", "locked")', source)
        self.assertIn("student_id__in=student_ids", source)
        self.assertIn("This dataset is not available to student or parent accounts.", source)

    @patch("ai.services.has_school_permission")
    @patch("ai.services.get_default_school")
    @patch("schools.models.SchoolUser.objects.filter")
    def test_staff_dataset_access_requires_both_reports_and_module_permission(
        self, membership_filter, get_school, permission_check
    ):
        from types import SimpleNamespace
        from django.core.exceptions import PermissionDenied

        get_school.return_value = SimpleNamespace(pk=1, name="Example School")
        membership_filter.return_value.first.return_value = SimpleNamespace(role="teacher")
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True, is_superuser=False))
        permission_check.side_effect = lambda user, module, action, school: (
            module == "reports" and action == "read"
        )
        with self.assertRaises(PermissionDenied):
            require_ai_dataset_permission(request, "fee_invoices", "read")
        self.assertEqual(
            [call.args[1:3] for call in permission_check.call_args_list],
            [("reports", "read"), ("fees", "read")],
        )

    @patch("ai.services.has_school_permission")
    @patch("ai.services.get_default_school")
    @patch("schools.models.SchoolUser.objects.filter")
    def test_ai_report_exports_require_export_permission_on_dataset_module(
        self, membership_filter, get_school, permission_check
    ):
        from types import SimpleNamespace
        from django.core.exceptions import PermissionDenied

        get_school.return_value = SimpleNamespace(pk=1, name="Example School")
        membership_filter.return_value.first.return_value = SimpleNamespace(role="teacher")
        request = SimpleNamespace(user=SimpleNamespace(is_authenticated=True, is_superuser=False))
        permission_check.side_effect = lambda user, module, action, school: (
            module == "reports" and action == "export"
        )
        with self.assertRaises(PermissionDenied):
            require_ai_dataset_permission(request, "hr_payroll", "export")
        self.assertEqual(
            [call.args[1:3] for call in permission_check.call_args_list],
            [("reports", "export"), ("hr-payroll", "export")],
        )

    def test_detects_common_school_management_analysis_phrases(self):
        examples = {
            "attendance": "What is our attendance rate and absenteeism?",
            "fee_invoices": "List overdue invoices and fees due",
            "fee_payments": "Analyse our fee collection rate",
            "results": "Compare pass rates and subject averages",
            "hr_payroll": "What is our monthly salary expenditure?",
        }
        for expected, question in examples.items():
            with self.subTest(question=question):
                self.assertIn(expected, detect_data_questions(question))

    def test_ai_analysis_instructions_require_grounded_dataset_comparisons(self):
        from pathlib import Path
        source = (Path(__file__).parent / "views.py").read_text()
        for instruction in (
            "answer the actual question using those figures",
            "State the dataset, currency where applicable, date range and campus scope",
            "distinguish invoiced amounts, payments received and outstanding balances",
            "Do not invent missing months, causes, forecasts, benchmarks or currency conversions",
            "say exactly what cannot be established",
        ):
            with self.subTest(instruction=instruction):
                self.assertIn(instruction, source)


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


@override_settings(ACADEMIALINK_AI_ENCRYPTION_KEY="provider-test-secret")
class AIProviderAdapterTests(SimpleTestCase):
    def _access(self, provider, model):
        access = AIWorkspaceAccess(provider_name=provider, provider_model=model)
        access.set_provider_api_key("test-provider-key-123456789012345")
        return access

    def _mock_response(self, payload):
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return json.dumps(payload).encode("utf-8")
        return Response()

    @patch("ai.services.urllib.request.urlopen")
    def test_openrouter_remains_supported_for_existing_schools(self, mocked):
        mocked.return_value = self._mock_response({"choices": [{"message": {"content": "Existing setup works"}}], "usage": {"total_tokens": 7}})
        answer, usage, model = request_completion([{"role": "user", "content": "Hi"}], self._access("openrouter", "openai/gpt-4o-mini"))
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-provider-key-123456789012345")
        self.assertEqual((answer, usage["total_tokens"], model), ("Existing setup works", 7, "openai/gpt-4o-mini"))

    @patch("ai.services.urllib.request.urlopen")
    def test_groq_uses_openai_compatible_endpoint_and_bearer_auth(self, mocked):
        mocked.return_value = self._mock_response({"choices": [{"message": {"content": "Groq reply"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9}})
        answer, usage, model = request_completion([{"role": "system", "content": "Be concise"}, {"role": "user", "content": "Hi"}], self._access("groq", "openai/gpt-oss-20b"))
        request = mocked.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-provider-key-123456789012345")
        self.assertEqual(request.get_header("User-agent"), "AcademiaLink/1.0")
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        self.assertEqual((answer, usage["total_tokens"], model), ("Groq reply", 9, "openai/gpt-oss-20b"))

    @patch("ai.services.urllib.request.urlopen")
    def test_openai_uses_openai_endpoint_and_bearer_auth(self, mocked):
        mocked.return_value = self._mock_response({"choices": [{"message": {"content": "Hello"}}], "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}})
        answer, usage, model = request_completion([{"role": "user", "content": "Hi"}], self._access("openai", "gpt-4o-mini"))
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-provider-key-123456789012345")
        self.assertEqual((answer, model, usage["total_tokens"]), ("Hello", "gpt-4o-mini", 6))

    @patch("ai.services.urllib.request.urlopen")
    def test_anthropic_maps_system_prompt_and_usage(self, mocked):
        mocked.return_value = self._mock_response({"content": [{"type": "text", "text": "Claude reply"}], "usage": {"input_tokens": 8, "output_tokens": 3}})
        answer, usage, model = request_completion([{"role": "system", "content": "Be concise"}, {"role": "user", "content": "Hi"}], self._access("anthropic", "claude-haiku-5-5"))
        request = mocked.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(request.get_header("X-api-key"), "test-provider-key-123456789012345")
        self.assertEqual(body["system"], "Be concise")
        self.assertNotIn("temperature", body)
        self.assertEqual(body["messages"][0]["role"], "user")
        self.assertEqual((answer, usage["total_tokens"], model), ("Claude reply", 11, "claude-haiku-5-5"))

    @patch("ai.services.urllib.request.urlopen")
    def test_gemini_maps_messages_and_usage(self, mocked):
        mocked.return_value = self._mock_response({"candidates": [{"content": {"parts": [{"text": "Gemini reply"}]}}], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 4, "totalTokenCount": 9}})
        answer, usage, model = request_completion([{"role": "system", "content": "Be concise"}, {"role": "assistant", "content": "Earlier"}, {"role": "user", "content": "Hi"}], self._access("gemini", "gemini-2.0-flash"))
        request = mocked.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertIn("/models/gemini-2.0-flash:generateContent", request.full_url)
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], "Be concise")
        self.assertEqual(body["contents"][0]["role"], "model")
        self.assertEqual((answer, usage["total_tokens"], model), ("Gemini reply", 9, "gemini-2.0-flash"))

    def test_unknown_provider_is_rejected(self):
        access = self._access("unsupported", "model-x")
        with self.assertRaisesMessage(RuntimeError, "Unsupported AI provider"):
            request_completion([{"role": "user", "content": "Hi"}], access)



class AIImportFileParsingTests(SimpleTestCase):
    def test_csv_subjects_are_mapped_to_academic_subjects(self):
        uploaded = SimpleUploadedFile(
            "subjects.csv",
            b"Subject Name,Code,Description\nMathematics,MATH,Core subject\nEnglish,ENG,Language\n",
            content_type="text/csv",
        )
        headers, rows = _read_import_file(uploaded)
        target, records = _prepare_import_records(headers, rows)
        self.assertEqual(target, "subjects")
        self.assertEqual(records[0]["name"], "Mathematics")
        self.assertEqual(records[0]["code"], "MATH")

    def test_grade_spreadsheet_is_mapped_to_class_levels(self):
        headers = ["grade", "education_stage", "order"]
        rows = [
            {"grade": "Grade 1", "education_stage": "primary", "order": "1"},
            {"grade": "Form 1", "education_stage": "secondary", "order": "8"},
        ]
        target, records = _prepare_import_records(headers, rows)
        self.assertEqual(target, "class_levels")
        self.assertEqual(records[1]["name"], "Form 1")
        self.assertEqual(records[1]["education_stage"], "secondary")
        self.assertEqual(records[1]["order"], 8)

    def test_grade_level_header_alias_is_supported(self):
        target, records = _prepare_import_records(
            ["grade_level", "stage"], [{"grade_level": "Grade 7", "stage": "primary"}]
        )
        self.assertEqual(target, "class_levels")
        self.assertEqual(records[0]["name"], "Grade 7")

    def test_unknown_spreadsheet_shape_is_rejected(self):
        with self.assertRaisesMessage(ValueError, "couldn't safely identify"):
            _prepare_import_records(["full_name", "phone"], [{"full_name": "Example", "phone": "0770000000"}])

    def test_empty_required_subject_name_is_rejected(self):
        with self.assertRaisesMessage(ValueError, "has no value"):
            _prepare_import_records(["subject_name"], [{"subject_name": ""}])

    def test_csv_requires_utf8(self):
        uploaded = SimpleUploadedFile("bad.csv", b"subject_name\n\xff", content_type="text/csv")
        with self.assertRaisesMessage(ValueError, "UTF-8"):
            _read_import_file(uploaded)

    def test_xlsx_subjects_are_supported(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Subject Name", "Code"])
        sheet.append(["Science", "SCI"])
        buffer = BytesIO()
        workbook.save(buffer)
        uploaded = SimpleUploadedFile(
            "subjects.xlsx", buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        headers, rows = _read_import_file(uploaded)
        target, records = _prepare_import_records(headers, rows)
        self.assertEqual(target, "subjects")
        self.assertEqual(records[0]["name"], "Science")

    def test_ai_message_template_compiles(self):
        get_template("ai/_message_list.html")



class AIStudentRosterImportTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Roster Test School", subdomain="roster-test", email="school@example.test"
        )
        self.admin = __import__("django.contrib.auth", fromlist=["get_user_model"]).get_user_model().objects.create_user(
            username="roster-admin", email="admin@example.test"
        )
        self.conversation = AIConversation.objects.create(school=self.school, user=self.admin)

    def test_student_roster_is_validated_and_campus_is_resolved(self):
        headers = ["admission_number", "first_name", "last_name", "gender", "address"]
        rows = [{
            "admission_number": "ST-001", "first_name": "Amina", "last_name": "Moyo",
            "gender": "Female", "address": "Harare",
        }]
        target, records = prepare_student_roster(headers, rows, self.school)
        self.assertEqual(target, "students")
        self.assertEqual(records[0]["gender"], "F")
        self.assertEqual(records[0]["campus_id"], self.school.campuses.get(code="MAIN").pk)

    def test_student_roster_rejects_duplicate_admission_numbers_in_file(self):
        headers = ["admission_number", "first_name", "last_name", "gender", "address"]
        row = {"admission_number": "ST-002", "first_name": "A", "last_name": "B", "gender": "M", "address": "X"}
        with self.assertRaisesMessage(ValueError, "more than once"):
            prepare_student_roster(headers, [row, row], self.school)

    def test_student_roster_requires_campus_when_school_has_multiple_campuses(self):
        from schools.models import Campus
        Campus.objects.create(school=self.school, name="West Campus", code="WEST")
        headers = ["admission_number", "first_name", "last_name", "gender", "address"]
        row = {"admission_number": "ST-003", "first_name": "A", "last_name": "B", "gender": "M", "address": "X"}
        with self.assertRaisesMessage(ValueError, "must specify a Campus"):
            prepare_student_roster(headers, [row], self.school)

    def test_confirmed_roster_creates_disabled_login_and_campus_enrollment(self):
        from schools.models import Campus
        campus = self.school.campuses.get(code="MAIN")
        batch = AIImportBatch.objects.create(
            school=self.school, conversation=self.conversation, created_by=self.admin,
            file_name="students.csv", target_module="students",
            records=[{
                "admission_number": "ST-004", "first_name": "Tariro", "last_name": "Dube",
                "gender": "F", "date_of_birth": "", "address": "Harare", "phone": "",
                "campus_id": campus.pk, "campus_name": campus.name,
                "parent_name": "Guardian", "parent_phone": "0770000000", "parent_email": "",
            }],
        )
        created = create_student_roster(batch, self.admin)
        student = Student.objects.get(admission_number="ST-004")
        self.assertEqual(created, 1)
        self.assertFalse(student.user.is_active)
        self.assertTrue(student.user.has_usable_password() is False)
        self.assertEqual(student.school_user.role, "student")
        self.assertEqual(StudentCampusEnrollment.objects.get(student=student).campus, campus)
        self.assertEqual(Student.objects.count(), 1)


class AIImportConfirmationAjaxTests(TestCase):
    def test_confirm_import_returns_updated_conversation_without_redirect(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from unittest.mock import patch
        from schools.models import SchoolUser

        school = School.objects.create(
            name="AI Import AJAX School", subdomain="ai-import-ajax",
            email="ai-import-ajax@example.test",
        )
        user = get_user_model().objects.create_user(username="ai-import-ajax-admin", password="test")
        SchoolUser.objects.create(user=user, school=school, role="admin")
        conversation = AIConversation.objects.create(school=school, user=user, title="Roster import")
        batch = AIImportBatch.objects.create(
            school=school, conversation=conversation, created_by=user,
            file_name="students.csv", target_module="students",
            records=[{"admission_number": "AJ-001"}],
        )
        client = Client()
        client.force_login(user)
        with patch("ai.views.create_student_roster", return_value=1):
            response = client.post(
                f"/ai/imports/{batch.pk}/confirm/",
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                HTTP_ACCEPT="application/json",
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["conversation_id"], conversation.pk)
        self.assertIn("Import finished", response.json()["messages_html"])
        batch.refresh_from_db()
        self.assertEqual(batch.status, "imported")
        self.assertEqual(batch.imported_count, 1)

    def test_import_preview_uses_ajax_confirmation_form(self):
        source = get_template("ai/_message_list.html").template.source
        self.assertIn('data-ai-import-confirm', source)
        self.assertNotIn('onsubmit="return confirm(', source)


class AIStaffDirectoryAccessTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import Campus
        User = get_user_model()
        self.school = School.objects.create(
            name="AI Staff Scope School", subdomain="ai-staff-scope",
            email="staff-scope@example.test", status="active",
        )
        self.main = Campus.objects.get(school=self.school, code="MAIN")
        self.other = Campus.objects.create(
            school=self.school, name="Second Campus", code="SECOND",
        )
        self.actor = User.objects.create_user(username="staff-ai-reader", password="test")
        self.teacher = User.objects.create_user(
            username="campus-teacher", password="test", first_name="Private", last_name="Teacher",
        )
        self.other_teacher = User.objects.create_user(
            username="other-campus-teacher", password="test",
        )
        from schools.models import SchoolUser, CampusUserAssignment
        self.actor_membership = SchoolUser.objects.create(user=self.actor, school=self.school, role="admin")
        self.teacher_membership = SchoolUser.objects.create(user=self.teacher, school=self.school, role="teacher")
        self.other_teacher_membership = SchoolUser.objects.create(user=self.other_teacher, school=self.school, role="teacher")
        CampusUserAssignment.objects.create(school_user=self.teacher_membership, campus=self.main, role="teacher")
        CampusUserAssignment.objects.create(school_user=self.other_teacher_membership, campus=self.other, role="teacher")

    @patch("ai.services.get_default_school")
    @patch("ai.services.has_school_permission", return_value=True)
    @patch("reports.report_builder_views._accessible_campus_ids")
    def test_staff_ai_context_is_limited_to_assigned_campus_and_omits_identity(self, campus_scope, _permission, school_lookup):
        from types import SimpleNamespace
        from ai.services import build_school_data_context
        school_lookup.return_value = self.school
        campus_scope.return_value = [self.main.pk]
        context = build_school_data_context(
            SimpleNamespace(user=self.actor), "staff_directory", "How many staff do we have?",
        )
        self.assertEqual(context["data"]["record_count"], 1)
        self.assertEqual(context["data"]["teacher_count"], 1)
        self.assertNotIn("Private", str(context))
        self.assertNotIn("campus-teacher", str(context))
        self.assertNotIn("other-campus-teacher", str(context))
        self.assertIn("not a payroll dataset", context["data"]["instruction"])

    @patch("ai.services.get_default_school")
    @patch("ai.services.has_school_permission", return_value=False)
    def test_staff_ai_context_requires_hr_read_permission(self, _permission, school_lookup):
        from types import SimpleNamespace
        from django.core.exceptions import PermissionDenied
        from ai.services import build_school_data_context
        school_lookup.return_value = self.school
        with self.assertRaises(PermissionDenied):
            build_school_data_context(
                SimpleNamespace(user=self.actor), "staff_directory", "How many staff do we have?",
            )


class AIStaffRosterImportTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.school = School.objects.create(
            name="Staff Import School", subdomain="staff-import-school",
            email="staff-import@example.test",
        )
        self.admin = get_user_model().objects.create_user(username="staff-import-admin")
        self.campus = self.school.campuses.get(code="MAIN")

    def test_staff_roster_requires_work_email_role_and_campus(self):
        from ai.staff_imports import prepare_staff_roster
        with self.assertRaisesMessage(ValueError, "missing required columns"):
            prepare_staff_roster(["first_name", "last_name"], [], self.school)

    def test_staff_roster_validates_role_and_campus(self):
        from ai.staff_imports import prepare_staff_roster
        headers = ["first_name", "last_name", "email", "role", "campus"]
        row = {"first_name": "Tariro", "last_name": "Moyo", "email": "tariro@example.test", "role": "admin", "campus": "MAIN"}
        with self.assertRaisesMessage(ValueError, "Teacher or Secretary only"):
            prepare_staff_roster(headers, [row], self.school)

    def test_staff_roster_is_staged_without_sending_identity_sample(self):
        from ai.staff_imports import prepare_staff_roster
        headers = ["first_name", "last_name", "email", "role", "campus"]
        row = {"first_name": "Tariro", "last_name": "Moyo", "email": "tariro@example.test", "role": "teacher", "campus": "MAIN"}
        target, records = prepare_staff_roster(headers, [row], self.school)
        self.assertEqual(target, "staff")
        self.assertEqual(records[0]["campus_id"], self.campus.pk)
        self.assertEqual(records[0]["email"], "tariro@example.test")

    def test_confirmed_staff_roster_creates_disabled_account_and_campus_assignment(self):
        from ai.staff_imports import create_staff_roster
        from schools.models import SchoolUser, CampusUserAssignment
        batch = AIImportBatch.objects.create(
            school=self.school, created_by=self.admin, file_name="staff.csv",
            target_module="staff", records=[{
                "first_name": "Tariro", "last_name": "Moyo",
                "email": "tariro@example.test", "role": "teacher",
                "campus_id": self.campus.pk, "campus_name": self.campus.name,
            }],
        )
        self.assertEqual(create_staff_roster(batch), 1)
        membership = SchoolUser.objects.get(school=self.school, user__email="tariro@example.test")
        self.assertEqual(membership.role, "teacher")
        self.assertFalse(membership.user.is_active)
        self.assertFalse(membership.user.has_usable_password())
        self.assertEqual(CampusUserAssignment.objects.get(school_user=membership).campus, self.campus)



class ModuleInsightEntryPointTests(SimpleTestCase):
    def test_ask_ai_entrypoint_opens_contextual_dialog_not_ai_navigation_link(self):
        from types import SimpleNamespace
        from django.test import RequestFactory
        from django.urls.resolvers import ResolverMatch

        request = RequestFactory().get("/fees/")
        request.user = SimpleNamespace(is_superuser=False)
        request.resolver_match = ResolverMatch(
            lambda request: None, (), {}, url_name="home",
            app_names=["fees"], namespaces=["fees"],
        )
        rendered = get_template("ai/_module_insight.html").render({
            "request": request,
            "school_role": "admin",
            "ai_prompt_label": "Review fee collections",
            "ai_prompt": "Summarise fee collections",
        })
        self.assertIn("<dialog", rendered)
        self.assertIn("data-ai-launch-url=", rendered)
        self.assertIn("module=fees", rendered)
        self.assertNotIn('href="/ai/', rendered)



class ContextualAssistantRequestTests(TestCase):
    def test_embedded_assistant_receives_validated_module_context(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from unittest.mock import patch
        from schools.models import SchoolUser

        school = School.objects.create(
            name="Contextual AI School",
            subdomain="contextual-ai-school",
            email="contextual-ai@example.test",
            status="active",
        )
        user = get_user_model().objects.create_user(
            username="contextual-ai-admin", password="test-password",
        )
        SchoolUser.objects.create(
            user=user, school=school, role="admin", is_active=True,
        )
        previous_conversation = AIConversation.objects.create(
            school=school, user=user, title="Previous general conversation",
        )
        AIWorkspaceAccess.objects.create(
            school=school, provider_api_key_encrypted="test-encrypted-provider-key",
        )
        client = Client()
        client.force_login(user)

        with patch("ai.views.get_default_school", return_value=school), patch(
            "ai.views.detect_report_requests", return_value=[]
        ), patch("ai.views.detect_data_questions", return_value=[]), patch(
            "ai.views.get_max_response_tokens", return_value=32
        ), patch(
            "ai.views.request_completion",
            return_value=("Fees are recorded in the Fees module.", {"total_tokens": 12}, "test-model"),
        ) as completion:
            response = client.post(
                "/ai/?embedded=1&module=fees",
                {"message": "Explain this module", "context_module": "fees"},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                HTTP_ACCEPT="application/json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertTrue(response.json()["created_conversation"])
        self.assertNotEqual(response.json()["conversation_id"], previous_conversation.pk)
        provider_messages = completion.call_args.args[0]
        self.assertIn("Fees module", provider_messages[0]["content"])
        self.assertIn("not automatically visible", provider_messages[0]["content"])
        self.assertIn("embedded=1", response.json()["conversation_url"])
        self.assertIn("module=fees", response.json()["conversation_url"])


class AIProviderSettingsWorkflowTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser

        self.school = School.objects.create(
            name="AI Provider Setup School",
            subdomain="ai-provider-setup",
            email="ai-provider-setup@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="ai-provider-admin", password="test-password",
        )
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True,
        )
        from django.test import Client
        self.client = Client()
        self.client.force_login(self.user)

    @override_settings(ACADEMIALINK_AI_ENCRYPTION_KEY="stable-ai-test-secret")
    @patch("ai.views.request_completion")
    @patch("ai.views.get_default_school")
    def test_successful_provider_test_saves_key_and_opens_assistant(
        self, get_school, completion,
    ):
        get_school.return_value = self.school
        completion.return_value = ("OK", {"total_tokens": 1}, "gpt-4o-mini")

        response = self.client.post("/ai/settings/save/", {
            "provider_name": "openai",
            "provider_api_key": "sk-test-provider-key-123456789",
            "provider_model": "gpt-4o-mini",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/ai/")
        access = AIWorkspaceAccess.objects.get(school=self.school)
        self.assertTrue(access.provider_is_configured)
        self.assertEqual(access.get_provider_api_key(), "sk-test-provider-key-123456789")
        self.assertEqual(access.provider_name, "openai")
        self.assertEqual(access.status, "approved")
        completion.assert_called_once()

    @override_settings(ACADEMIALINK_AI_ENCRYPTION_KEY="stable-ai-test-secret")
    @patch("ai.views.request_completion")
    @patch("ai.views.get_default_school")
    def test_failed_provider_test_does_not_save_key_or_change_provider(
        self, get_school, completion,
    ):
        get_school.return_value = self.school
        completion.side_effect = RuntimeError("The openai provider returned HTTP 401. Invalid API key.")

        response = self.client.post("/ai/settings/save/", {
            "provider_name": "openai",
            "provider_api_key": "sk-test-provider-key-123456789",
            "provider_model": "gpt-4o-mini",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/ai/settings/")
        access = AIWorkspaceAccess.objects.get(school=self.school)
        self.assertFalse(access.provider_is_configured)
        self.assertEqual(access.provider_name, "openrouter")
        completion.assert_called_once()


class AIProviderFallbackPoolTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="AI Fallback School", subdomain="ai-fallback-school",
            email="ai-fallback@example.test",
        )
        self.access = AIWorkspaceAccess.objects.create(school=self.school)

    def test_multiple_encrypted_provider_keys_are_tried_in_priority_order(self):
        from .models import AIProviderCredential
        from .services import request_completion
        first = AIProviderCredential(
            workspace=self.access, provider="openai", model="gpt-4o-mini", priority=10,
        )
        first.set_api_key("sk-first-fallback-key-123456789")
        first.save()
        second = AIProviderCredential(
            workspace=self.access, provider="deepseek", model="deepseek-chat", priority=20,
        )
        second.set_api_key("sk-deepseek-fallback-key-123456789")
        second.save()

        with patch("ai.services._request_completion_single", side_effect=[
            RuntimeError("HTTP 429 rate limit"),
            ("Recovered using fallback", {"total_tokens": 5}, "deepseek-chat"),
        ]) as provider_call:
            result = request_completion([{"role": "user", "content": "Hello"}], self.access)

        self.assertEqual(result[0], "Recovered using fallback")
        self.assertEqual(provider_call.call_count, 2)
        self.assertEqual(provider_call.call_args_list[0].args[1].provider_name, "openai")
        self.assertEqual(provider_call.call_args_list[1].args[1].provider_name, "deepseek")
        self.assertEqual(first.get_api_key(), "sk-first-fallback-key-123456789")
        self.assertNotIn("sk-first-fallback-key", str(first.api_key_encrypted))
