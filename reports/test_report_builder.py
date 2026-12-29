from types import SimpleNamespace
from unittest.mock import patch
import unittest.mock

from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase

from reports.models import ReportDefinition
from reports.report_builder_views import REPORTS, _rows, _require_sensitive_report_access, _accessible_campus_ids


class ReportBuilderRegistryTests(SimpleTestCase):
    def test_supported_report_types_have_field_definitions(self):
        self.assertEqual(
            set(REPORTS),
            {
                'students', 'attendance', 'fee_invoices', 'results', 'fee_payments',
                'transport_allocations', 'hostel_residents', 'inventory_assets',
                'transport_runs', 'hostel_roll_calls', 'hostel_leave_passes',
                'hostel_visitors', 'library_copies', 'library_loans',
                'library_reservations', 'hostel_inspections', 'inventory_stocktakes',
                'transport_maintenance', 'canteen_sales', 'lms_submissions',
                'lms_quiz_attempts', 'discipline_cases',
                'hr_employees', 'hr_contracts', 'hr_attendance',
                'hr_leave', 'hr_overtime', 'hr_payroll', 'hr_loans',
            },
        )
        for report_type, spec in REPORTS.items():
            self.assertTrue(spec['fields'], report_type)
            self.assertTrue(all(callable(item[1]) for item in spec['fields'].values()))

    @patch('reports.report_builder_views._queryset')
    def test_inventory_report_respects_campus_scope(self, queryset):
        queryset.return_value = []
        definition = ReportDefinition(report_type='inventory_assets', columns=[], filters={})
        _rows(definition, SimpleNamespace(), campus_ids=[1, 2])
        queryset.assert_called_once_with('inventory_assets', unittest.mock.ANY, {}, campus_ids=[1, 2])

    @patch('reports.report_builder_views._queryset')
    def test_report_uses_only_selected_whitelisted_columns(self, queryset):
        user = SimpleNamespace(get_full_name=lambda: 'Test Learner')
        student = SimpleNamespace(
            admission_number='A-001', user=user, current_class='Grade 1 A',
            get_gender_display=lambda: 'Female', phone='0770000000',
            parent_name='Guardian', parent_phone='0771111111',
            date_joined='2026-01-01', is_active=True,
        )
        queryset.return_value = [student]
        definition = ReportDefinition(
            report_type='students',
            columns=['admission_number', 'student_name', 'unknown_field'],
            filters={},
        )

        headers, rows = _rows(definition, SimpleNamespace())

        self.assertEqual(headers, ['Admission No.', 'Student Name'])
        self.assertEqual(rows, [['A-001', 'Test Learner']])

    @patch('reports.report_builder_views._queryset')
    def test_empty_column_selection_falls_back_to_report_defaults(self, queryset):
        user = SimpleNamespace(get_full_name=lambda: 'Test Learner')
        student = SimpleNamespace(
            admission_number='A-001', user=user, current_class=None,
            get_gender_display=lambda: 'Female', phone='', parent_name='',
            parent_phone='', date_joined='2026-01-01', is_active=True,
        )
        queryset.return_value = [student]
        definition = ReportDefinition(report_type='students', columns=[], filters={})

        headers, rows = _rows(definition, SimpleNamespace())

        self.assertEqual(len(headers), len(REPORTS['students']['fields']))
        self.assertEqual(len(rows[0]), len(headers))



class HRReportAccessTests(SimpleTestCase):
    @patch("reports.report_builder_views.SchoolUser.objects.filter")
    def test_teacher_cannot_access_restricted_hr_reports(self, membership_query):
        membership_query.return_value.first.return_value = SimpleNamespace(role="teacher")
        request = SimpleNamespace(user=SimpleNamespace(is_superuser=False))
        with self.assertRaises(PermissionDenied):
            _require_sensitive_report_access(request, "hr_payroll", SimpleNamespace())

    @patch("reports.report_builder_views.has_school_permission", return_value=True)
    @patch("reports.report_builder_views.SchoolUser.objects.filter")
    def test_custom_hr_role_with_explicit_read_permission_can_access_hr_reports(self, membership_query, permission):
        membership_query.return_value.first.return_value = SimpleNamespace(role="teacher")
        request = SimpleNamespace(user=SimpleNamespace(is_superuser=False))
        _require_sensitive_report_access(request, "hr_payroll", SimpleNamespace())
        permission.assert_called_once_with(request.user, "hr-payroll", "read", unittest.mock.ANY)

    @patch("reports.report_builder_views.has_school_permission", return_value=True)
    @patch("reports.report_builder_views.SchoolUser.objects.filter")
    def test_central_bursar_with_hr_read_permission_can_access_hr_reports(self, membership_query, permission):
        membership_query.return_value.first.return_value = SimpleNamespace(role="central_bursar")
        request = SimpleNamespace(user=SimpleNamespace(is_superuser=False))
        _require_sensitive_report_access(request, "hr_payroll", SimpleNamespace())
        permission.assert_called_once_with(request.user, "hr-payroll", "read", unittest.mock.ANY)



class CampusReportScopeTests(SimpleTestCase):
    @patch("reports.report_builder_views.CampusUserAssignment.objects.filter")
    @patch("reports.report_builder_views.SchoolUser.objects.filter")
    def test_central_bursar_has_school_wide_report_scope(self, membership_query, assignments_query):
        membership_query.return_value.first.return_value = SimpleNamespace(role="central_bursar")
        request = SimpleNamespace(user=SimpleNamespace(is_superuser=False))

        self.assertIsNone(_accessible_campus_ids(request, SimpleNamespace()))
        assignments_query.assert_not_called()

    @patch("reports.report_builder_views.CampusUserAssignment.objects.filter")
    @patch("reports.report_builder_views.SchoolUser.objects.filter")
    def test_campus_bursar_is_limited_to_active_campus_assignments(self, membership_query, assignments_query):
        membership_query.return_value.first.return_value = SimpleNamespace(role="secretary")
        assignments_query.return_value.values_list.return_value = [3, 7]
        request = SimpleNamespace(user=SimpleNamespace(is_superuser=False))

        self.assertEqual(_accessible_campus_ids(request, SimpleNamespace()), [3, 7])
        assignments_query.assert_called_once()

    def test_fee_reports_include_current_campus_enrolments(self):
        import inspect
        from reports.report_builder_views import _queryset

        source = inspect.getsource(_queryset)
        self.assertIn("student__campus_enrollments__is_current=True", source)
        self.assertIn("invoice__student__campus_enrollments__is_current=True", source)
