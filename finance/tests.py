from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
from schools.models import School
from .models import JournalEntry, JournalLine
from .services import ensure_finance_setup, post_entry, reverse_entry


class DoubleEntryLedgerTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Ledger Test School", subdomain="ledger-test", email="ledger@example.test", status="active")
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")

    def test_balanced_entry_posts_and_is_immutable(self):
        entry = post_entry(school=self.school, journal=self.journal, description="Test income", currency="USD",
                           lines=[{"account": self.accounts["1000"], "debit": "25.00"},
                                  {"account": self.accounts["4100"], "credit": "25.00"}])
        self.assertEqual(entry.status, "posted")
        self.assertEqual(entry.total_debit, Decimal("25.00"))
        self.assertEqual(entry.total_credit, Decimal("25.00"))
        entry.description = "Changed after posting"
        with self.assertRaises(ValidationError):
            entry.save()
        with self.assertRaises(ValidationError):
            entry.lines.first().delete()

    def test_unbalanced_entry_is_rejected(self):
        with self.assertRaises(ValidationError):
            post_entry(school=self.school, journal=self.journal, description="Unbalanced", currency="USD",
                       lines=[{"account": self.accounts["1000"], "debit": "25.00"},
                              {"account": self.accounts["4100"], "credit": "24.00"}])
        self.assertEqual(JournalEntry.objects.filter(school=self.school).count(), 0)

    def test_cross_school_account_is_rejected(self):
        other = School.objects.create(name="Other School", subdomain="ledger-other", email="other@example.test", status="active")
        other_accounts = ensure_finance_setup(other)
        with self.assertRaises(ValidationError):
            post_entry(school=self.school, journal=self.journal, description="Wrong tenant", currency="USD",
                       lines=[{"account": self.accounts["1000"], "debit": "10.00"},
                              {"account": other_accounts["4100"], "credit": "10.00"}])

    def test_reversal_posts_counter_entry_and_marks_original_reversed(self):
        entry = post_entry(school=self.school, journal=self.journal, description="To reverse", currency="USD",
                           reference="REVTEST", lines=[{"account": self.accounts["1000"], "debit": "50.00"},
                                                        {"account": self.accounts["4100"], "credit": "50.00"}])
        reversal = reverse_entry(entry=entry, reason="Entered incorrectly")
        entry.refresh_from_db()
        self.assertEqual(entry.status, "reversed")
        self.assertEqual(reversal.status, "posted")
        self.assertEqual(reversal.total_debit, Decimal("50.00"))
        self.assertEqual(reversal.total_credit, Decimal("50.00"))
        with self.assertRaises(ValidationError):
            reverse_entry(entry=entry, reason="Duplicate reversal")

    def test_setup_is_idempotent(self):
        ensure_finance_setup(self.school)
        ensure_finance_setup(self.school)
        self.assertEqual(self.school.finance_accounts.count(), 11)
        self.assertEqual(self.school.finance_journals.count(), 3)
