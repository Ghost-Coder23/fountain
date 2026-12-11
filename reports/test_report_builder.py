from types import SimpleNamespace
from unittest.mock import patch
import unittest.mock

from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase

from reports.models import ReportDefinition
from reports.report_builder_views import REPORTS, _rows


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
