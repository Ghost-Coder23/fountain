from types import SimpleNamespace
from unittest.mock import Mock

from django.test import SimpleTestCase

from .views import (
    _instance_is_in_campus_scope,
    _scope_staff_queryset,
    _related_object_campus_id,
    _validated_relations_are_in_scope,
)


class OfflineSyncScopeTests(SimpleTestCase):
    def test_sync_rejects_foreign_school_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=11)
        self.assertFalse(_validated_relations_are_in_scope(
            {"student": related}, school, None
        ))

    def test_sync_accepts_same_school_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=10)
        self.assertTrue(_validated_relations_are_in_scope(
            {"student": related}, school, None
        ))

    def test_sync_rejects_foreign_campus_relationships(self):
        school = SimpleNamespace(pk=10)
        related = SimpleNamespace(_meta=object(), school_id=10, campus_id=22)
        self.assertFalse(_validated_relations_are_in_scope(
            {"class_section": related}, school, [21]
        ))

    def test_sync_allows_records_only_within_assigned_campus(self):
        allowed = SimpleNamespace(campus_id=21)
        denied = SimpleNamespace(campus_id=22)
        self.assertTrue(_instance_is_in_campus_scope(allowed, [21]))
        self.assertFalse(_instance_is_in_campus_scope(denied, [21]))

    def test_nested_fee_payment_scope_resolves_invoice_student_campus(self):
        student = SimpleNamespace(current_class=SimpleNamespace(campus_id=21))
        invoice = SimpleNamespace(student=student)
        payment = SimpleNamespace(invoice=invoice)
        self.assertEqual(_related_object_campus_id(payment), 21)
        self.assertTrue(_instance_is_in_campus_scope(payment, [21]))
        self.assertFalse(_instance_is_in_campus_scope(payment, [22]))

    def test_staff_directory_scope_filters_to_assigned_campuses(self):
        queryset = Mock()
        _scope_staff_queryset(queryset, [4, 7])
        queryset.filter.assert_called_once_with(
            campus_assignments__is_active=True,
            campus_assignments__campus_id__in=[4, 7],
        )
        queryset.filter.return_value.distinct.assert_called_once_with()

    def test_staff_directory_scope_returns_no_records_without_assignments(self):
        queryset = Mock()
        _scope_staff_queryset(queryset, [])
        queryset.none.assert_called_once_with()

    def test_school_wide_role_can_sync_all_campuses(self):
        record = SimpleNamespace(campus_id=22)
        self.assertTrue(_instance_is_in_campus_scope(record, None))
