from decimal import Decimal
from django.core.exceptions import ValidationError
from django.test import TestCase
from schools.models import School
from .models import Account, BankReconciliation, JournalEntry, JournalLine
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
        self.assertEqual(self.school.finance_accounts.count(), 14)
        self.assertEqual(self.school.finance_journals.count(), 3)


class FeeLedgerIntegrationTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from academics.models import Student
        from fees.models import FeeInvoice
        self.school = School.objects.create(name="Fee Sync School", subdomain="fee-sync-test", email="fees@example.test", status="active")
        user = get_user_model().objects.create_user(username="fee-sync-student", password="test")
        school_user = SchoolUser.objects.create(user=user, school=self.school, role="student")
        self.student = Student.objects.create(
            user=user, school=self.school, school_user=school_user,
            admission_number="SYNC-001", gender="M", address="Test address",
        )
        self.invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student, invoice_number="SYNC-INV-001",
            amount=Decimal("100.00"), currency="USD",
        )

    def test_new_invoice_and_confirmed_payment_post_to_ledger(self):
        from fees.models import FeePayment
        invoice_entry = JournalEntry.objects.get(
            school=self.school, source="fee_invoice", source_object_id=str(self.invoice.pk)
        )
        self.assertEqual(invoice_entry.total_debit, Decimal("100.00"))
        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("40.00"), currency="USD",
            method="cash", status="confirmed",
        )
        payment_entry = JournalEntry.objects.get(
            school=self.school, source="fee_payment", source_object_id=str(payment.pk)
        )
        self.assertEqual(payment_entry.total_debit, Decimal("40.00"))
        self.assertEqual(payment_entry.total_credit, Decimal("40.00"))

    def test_fee_entries_carry_the_students_campus(self):
        from datetime import date
        from academics.models import AcademicYear, ClassLevel, ClassSection
        from fees.models import FeeInvoice, FeePayment
        campus = self.school.campuses.get(is_default=True)
        year = AcademicYear.objects.create(
            school=self.school, campus=campus, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        level = ClassLevel.objects.create(school=self.school, name="Form 1")
        self.student.current_class = ClassSection.objects.create(
            school=self.school, campus=campus, class_level=level, academic_year=year, section_name="A",
        )
        self.student.save()
        invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student, invoice_number="SYNC-INV-002", amount=Decimal("30.00"), currency="USD",
        )
        payment = FeePayment.objects.create(
            invoice=invoice, amount=Decimal("30.00"), currency="USD", method="cash", status="confirmed",
        )
        for source, pk in (("fee_invoice", invoice.pk), ("fee_payment", payment.pk)):
            entry = JournalEntry.objects.get(school=self.school, source=source, source_object_id=str(pk))
            self.assertEqual(entry.campus, campus)

    def test_reversed_fee_payment_posts_counter_entry_with_supplied_reason(self):
        from fees.models import FeePayment

        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("15.00"), currency="USD",
            method="cash", status="confirmed", reference="REV-REASON-001",
        )
        original = JournalEntry.objects.get(
            school=self.school, source="fee_payment",
            source_object_id=str(payment.pk), status="posted",
        )
        payment.status = "reversed"
        payment.notes = "Duplicate cash receipt entered in error"
        payment.save()

        original.refresh_from_db()
        reversal = JournalEntry.objects.get(reversed_entry=original)
        self.assertEqual(original.status, "reversed")
        self.assertIn("Duplicate cash receipt entered in error", reversal.description)
        self.assertEqual(reversal.total_debit, original.total_credit)
        self.assertEqual(reversal.total_credit, original.total_debit)

    def test_payment_channels_post_to_the_correct_cash_or_clearing_account(self):
        from fees.models import FeePayment
        expected_accounts = {
            "cash": "1000",
            "bank_transfer": "1010",
            "paynow": "1020",
            "ecocash": "1020",
            "onemoney": "1020",
            "zimswitch": "1020",
            "other": "1020",
        }
        for index, (method, account_code) in enumerate(expected_accounts.items(), 1):
            with self.subTest(method=method):
                payment = FeePayment.objects.create(
                    invoice=self.invoice, amount=Decimal("5.00"), currency="USD",
                    method=method, status="confirmed", reference=f"CHANNEL-{index}",
                )
                entry = JournalEntry.objects.get(
                    school=self.school, source="fee_payment",
                    source_object_id=str(payment.pk), status="posted",
                )
                cash_line = entry.lines.get(account__code=account_code)
                self.assertEqual(cash_line.debit, Decimal("5.00"))
                self.assertEqual(cash_line.credit, Decimal("0.00"))

    def test_payment_currency_must_match_invoice_currency(self):
        from fees.models import FeePayment
        with self.assertRaisesMessage(ValidationError, "Payment currency must match"):
            FeePayment.objects.create(
                invoice=self.invoice, amount=Decimal("10.00"),
                currency="ZWG", method="cash", status="confirmed",
            )
        self.assertFalse(FeePayment.objects.filter(invoice=self.invoice).exists())

    def test_recorded_payment_cannot_be_moved_to_another_invoice(self):
        from fees.models import FeeInvoice, FeePayment
        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("10.00"), currency="USD",
            method="cash", status="confirmed",
        )
        other_invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="SYNC-INV-002", amount=Decimal("50.00"), currency="USD",
        )
        payment.invoice = other_invoice
        with self.assertRaisesMessage(ValidationError, "cannot be moved to another invoice"):
            payment.save()
        payment.refresh_from_db()
        self.assertEqual(payment.invoice_id, self.invoice.pk)

    def test_amended_invoice_is_reversed_and_reposted_to_ledger(self):
        original = JournalEntry.objects.get(
            school=self.school, source="fee_invoice",
            source_object_id=str(self.invoice.pk), status="posted",
        )
        self.invoice.amount = Decimal("125.00")
        self.invoice.save()
        original.refresh_from_db()

        self.assertEqual(original.status, "reversed")
        corrected = JournalEntry.objects.filter(
            school=self.school, source="fee_invoice",
            source_object_id__startswith=f"{self.invoice.pk}:v", status="posted",
        ).first()
        self.assertIsNotNone(corrected)
        self.assertEqual(corrected.total_debit, Decimal("125.00"))
        self.assertEqual(corrected.total_credit, Decimal("125.00"))
        self.assertTrue(original.reversal_entries.filter(status="posted").exists())

    def test_amended_confirmed_payment_is_reversed_and_reposted(self):
        from fees.models import FeePayment
        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("20.00"), currency="USD",
            method="cash", status="confirmed",
        )
        original = JournalEntry.objects.get(
            school=self.school, source="fee_payment", source_object_id=str(payment.pk)
        )
        payment.amount = Decimal("30.00")
        payment.save()
        original.refresh_from_db()
        self.assertEqual(original.status, "reversed")
        corrected = JournalEntry.objects.filter(
            school=self.school, source="fee_payment", source_object_id__startswith=f"{payment.pk}:v",
            status="posted",
        ).first()
        self.assertIsNotNone(corrected)
        self.assertEqual(corrected.total_debit, Decimal("30.00"))
        self.assertEqual(corrected.total_credit, Decimal("30.00"))


    def test_reversing_overpayment_removes_credit_and_restores_invoice_balance(self):
        from fees.models import FeePayment, StudentCredit

        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("120.00"), currency="USD",
            method="cash", status="confirmed",
        )
        credit = StudentCredit.objects.get(school=self.school, student=self.student)
        self.invoice.refresh_from_db()
        self.assertEqual(credit.balance, Decimal("20.00"))
        self.assertEqual(payment.applied_amount, Decimal("100.00"))
        self.assertEqual(self.invoice.balance, Decimal("0.00"))

        payment.status = "reversed"
        payment.save()
        credit.refresh_from_db()
        self.invoice.refresh_from_db()

        self.assertEqual(credit.balance, Decimal("0.00"))
        self.assertEqual(self.invoice.balance, Decimal("100.00"))
        original_entry = JournalEntry.objects.get(
            school=self.school, source="fee_payment",
            source_object_id=str(payment.pk),
        )
        self.assertEqual(original_entry.status, "reversed")
        self.assertTrue(original_entry.reversal_entries.filter(status="posted").exists())

    def test_overpayment_posts_cash_receivable_and_student_credit_then_reverses_cleanly(self):
        from fees.models import FeePayment, StudentCredit

        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("120.00"), currency="USD",
            method="cash", status="confirmed",
        )
        original = JournalEntry.objects.get(
            school=self.school, source="fee_payment", source_object_id=str(payment.pk),
        )
        original_lines = {
            line.account.code: (line.debit, line.credit)
            for line in original.lines.select_related("account")
        }
        self.assertEqual(original_lines["1000"], (Decimal("120.00"), Decimal("0.00")))
        self.assertEqual(original_lines["1100"], (Decimal("0.00"), Decimal("100.00")))
        self.assertEqual(original_lines["2100"], (Decimal("0.00"), Decimal("20.00")))
        self.assertEqual(original.total_debit, original.total_credit)

        payment.status = "reversed"
        payment.save()
        original.refresh_from_db()
        reversal = original.reversal_entries.get(status="posted")
        self.assertEqual(original.status, "reversed")
        self.assertEqual(reversal.total_debit, Decimal("120.00"))
        self.assertEqual(reversal.total_credit, Decimal("120.00"))
        reversal_lines = {
            line.account.code: (line.debit, line.credit)
            for line in reversal.lines.select_related("account")
        }
        self.assertEqual(reversal_lines["1000"], (Decimal("0.00"), Decimal("120.00")))
        self.assertEqual(reversal_lines["1100"], (Decimal("100.00"), Decimal("0.00")))
        self.assertEqual(reversal_lines["2100"], (Decimal("20.00"), Decimal("0.00")))
        self.assertEqual(
            StudentCredit.objects.get(school=self.school, student=self.student).balance,
            Decimal("0.00"),
        )

    def test_reversing_fully_applied_payment_does_not_create_student_credit(self):
        from fees.models import FeePayment, StudentCredit

        payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("40.00"), currency="USD",
            method="cash", status="confirmed",
        )
        payment.status = "reversed"
        payment.save()

        self.assertFalse(StudentCredit.objects.filter(
            school=self.school, student=self.student, balance__gt=0
        ).exists())
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.balance, Decimal("100.00"))


class BankReconciliationTests(TestCase):
    def setUp(self):
        from .models import BankReconciliation, BankReconciliationItem
        self.school = School.objects.create(name="Bank Match School", subdomain="bank-match-test", email="bank@example.test", status="active")
        self.accounts = ensure_finance_setup(self.school)
        self.bank = self.accounts["1010"]
        self.journal = self.school.finance_journals.get(code="BNK")
        self.entry = post_entry(
            school=self.school, journal=self.journal, description="Deposit", currency="USD",
            lines=[{"account": self.bank, "debit": "125.00"},
                   {"account": self.accounts["4100"], "credit": "125.00"}],
        )
        self.bank_line = self.entry.lines.get(account=self.bank)

    def test_reconciliation_calculates_statement_difference(self):
        from .models import BankReconciliation, BankReconciliationItem
        reconciliation = BankReconciliation.objects.create(
            school=self.school, account=self.bank,
            period_start=self.entry.entry_date, period_end=self.entry.entry_date,
            currency="USD", opening_balance=Decimal("25.00"),
            statement_balance=Decimal("150.00"),
        )
        BankReconciliationItem.objects.create(reconciliation=reconciliation, journal_line=self.bank_line)
        reconciliation.refresh_from_db()
        self.assertEqual(reconciliation.matched_movement, Decimal("125.00"))
        self.assertEqual(reconciliation.calculated_closing_balance, Decimal("150.00"))
        self.assertEqual(reconciliation.difference, Decimal("0.00"))

    def test_reconciliation_rejects_a_transaction_from_another_account(self):
        from .models import BankReconciliation, BankReconciliationItem
        other_bank = self.accounts["1000"]
        other_entry = post_entry(
            school=self.school, journal=self.journal, description="Cash deposit",
            currency="USD",
            lines=[
                {"account": other_bank, "debit": "25.00"},
                {"account": self.accounts["4100"], "credit": "25.00"},
            ],
        )
        reconciliation = BankReconciliation.objects.create(
            school=self.school, account=self.bank,
            period_start=other_entry.entry_date, period_end=other_entry.entry_date,
            currency="USD", opening_balance=Decimal("0.00"),
            statement_balance=Decimal("25.00"),
        )
        with self.assertRaisesMessage(ValidationError, "must use the bank or cash account"):
            BankReconciliationItem.objects.create(
                reconciliation=reconciliation,
                journal_line=other_entry.lines.get(account=other_bank),
            )

    def test_reconciliation_rejects_wrong_currency_and_out_of_period_transactions(self):
        from datetime import timedelta
        from .models import BankReconciliation, BankReconciliationItem
        wrong_currency_entry = post_entry(
            school=self.school, journal=self.journal, description="ZAR deposit",
            currency="ZAR",
            lines=[
                {"account": self.bank, "debit": "50.00"},
                {"account": self.accounts["4100"], "credit": "50.00"},
            ],
        )
        reconciliation = BankReconciliation.objects.create(
            school=self.school, account=self.bank,
            period_start=self.entry.entry_date, period_end=self.entry.entry_date,
            currency="USD", opening_balance=Decimal("0.00"),
            statement_balance=Decimal("125.00"),
        )
        with self.assertRaisesMessage(ValidationError, "currency must match"):
            BankReconciliationItem.objects.create(
                reconciliation=reconciliation,
                journal_line=wrong_currency_entry.lines.get(account=self.bank),
            )

        outside_entry = post_entry(
            school=self.school, journal=self.journal, description="Next day deposit",
            currency="USD", entry_date=self.entry.entry_date + timedelta(days=1),
            lines=[
                {"account": self.bank, "debit": "10.00"},
                {"account": self.accounts["4100"], "credit": "10.00"},
            ],
        )
        with self.assertRaisesMessage(ValidationError, "fall within the reconciliation period"):
            BankReconciliationItem.objects.create(
                reconciliation=reconciliation,
                journal_line=outside_entry.lines.get(account=self.bank),
            )

    def test_same_bank_line_cannot_be_reconciled_twice(self):
        from .models import BankReconciliation, BankReconciliationItem
        first = BankReconciliation.objects.create(
            school=self.school, account=self.bank,
            period_start=self.entry.entry_date, period_end=self.entry.entry_date,
            currency="USD", opening_balance=Decimal("0.00"),
            statement_balance=Decimal("125.00"),
        )
        second = BankReconciliation.objects.create(
            school=self.school, account=self.bank,
            period_start=self.entry.entry_date, period_end=self.entry.entry_date,
            currency="USD", opening_balance=Decimal("0.00"),
            statement_balance=Decimal("125.00"),
        )
        BankReconciliationItem.objects.create(reconciliation=first, journal_line=self.bank_line)
        with self.assertRaises(Exception):
            BankReconciliationItem.objects.create(reconciliation=second, journal_line=self.bank_line)


class LegacyExpenseLedgerIntegrationTests(TestCase):
    def setUp(self):
        from fees.models import Expense
        self.Expense = Expense
        self.school = School.objects.create(
            name="Expense Sync School", subdomain="expense-sync-test",
            email="expense@example.test", status="active",
        )

    def test_legacy_expense_is_posted_to_the_shared_ledger(self):
        expense = self.Expense.objects.create(
            school=self.school, title="School electricity",
            amount=Decimal("35.00"), currency="USD",
        )
        entry = JournalEntry.objects.get(
            school=self.school, source="legacy_expense",
            source_object_id=str(expense.pk), status="posted",
        )
        self.assertEqual(entry.total_debit, Decimal("35.00"))
        self.assertEqual(entry.total_credit, Decimal("35.00"))
        self.assertEqual(
            entry.lines.get(account__code="5000").debit, Decimal("35.00")
        )
        self.assertEqual(
            entry.lines.get(account__code="1000").credit, Decimal("35.00")
        )

    def test_amended_legacy_expense_reverses_and_reposts(self):
        expense = self.Expense.objects.create(
            school=self.school, title="Water bill",
            amount=Decimal("20.00"), currency="USD",
        )
        original = JournalEntry.objects.get(
            school=self.school, source="legacy_expense",
            source_object_id=str(expense.pk),
        )
        expense.amount = Decimal("28.00")
        expense.save()
        original.refresh_from_db()
        self.assertEqual(original.status, "reversed")
        corrected = JournalEntry.objects.get(
            school=self.school, source="legacy_expense",
            source_object_id=f"{expense.pk}:v1", status="posted",
        )
        self.assertEqual(corrected.total_debit, Decimal("28.00"))
        self.assertEqual(corrected.total_credit, Decimal("28.00"))

    def test_ledger_linked_legacy_expense_cannot_be_deleted(self):
        expense = self.Expense.objects.create(
            school=self.school, title="Stationery",
            amount=Decimal("12.00"), currency="USD",
        )
        with self.assertRaises(ValidationError):
            expense.delete()


class FinanceModuleInstallationTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        self.school = School.objects.create(
            name="Finance Modules School", subdomain="finance-modules-test",
            email="modules@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="campus-bursar", password="test"
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="teacher"
        )

    def test_finance_modules_install_independently_with_safe_default_roles(self):
        from core.models import ModuleDefinition, SchoolModule
        from core.services import install_module, activate_module, user_can_access_module
        basic = ModuleDefinition.objects.get(key="basic-finance")
        accounting = ModuleDefinition.objects.get(key="accounting")
        basic_installation = install_module(
            school=self.school, module_key=basic.key
        )
        accounting_installation = install_module(
            school=self.school, module_key=accounting.key
        )
        activate_module(school=self.school, module_key=basic.key)
        activate_module(school=self.school, module_key=accounting.key)
        self.assertEqual(
            set(basic_installation.allowed_roles),
            {"admin", "headmaster", "central_bursar"},
        )
        self.assertEqual(
            set(accounting_installation.allowed_roles),
            {"admin", "headmaster", "central_bursar"},
        )
        self.assertEqual(
            SchoolModule.objects.filter(school=self.school, is_enabled=True).count(),
            2,
        )
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="basic-finance"
        ))
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="accounting"
        ))

    def test_assigned_campus_bursar_can_access_basic_finance_only(self):
        from schools.models import CampusUserAssignment
        from core.models import ModuleDefinition
        from core.services import install_module, activate_module, user_can_access_module
        campus = self.school.campuses.get(is_default=True)
        CampusUserAssignment.objects.create(
            school_user=self.membership, campus=campus,
            role="bursar", is_active=True,
        )
        for key in ("basic-finance", "accounting"):
            install_module(school=self.school, module_key=key)
            activate_module(school=self.school, module_key=key)
        self.assertTrue(user_can_access_module(
            user=self.user, school=self.school, module_key="basic-finance"
        ))
        self.assertFalse(user_can_access_module(
            user=self.user, school=self.school, module_key="accounting"
        ))


class FinancialStatementPeriodTests(TestCase):
    def setUp(self):
        from datetime import date
        self.school = School.objects.create(
            name="Statement Period School", subdomain="statement-period",
            email="statement@example.test", status="active",
        )
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")

    def test_report_period_can_be_customised_without_changing_balance_sheet_cutoff(self):
        from datetime import date
        from .models import JournalLine
        from django.db.models import Sum

        # Prior-period income and current-period operating expense.
        post_entry(
            school=self.school, journal=self.journal, description="Prior tuition receipt",
            currency="USD", entry_date=date(2026, 1, 10),
            lines=[
                {"account": self.accounts["1000"], "debit": "200.00"},
                {"account": self.accounts["4000"], "credit": "200.00"},
            ],
        )
        post_entry(
            school=self.school, journal=self.journal, description="Current utilities",
            currency="USD", entry_date=date(2026, 2, 10),
            lines=[
                {"account": self.accounts["5100"], "debit": "50.00"},
                {"account": self.accounts["1000"], "credit": "50.00"},
            ],
        )
        period_lines = JournalLine.objects.filter(
            entry__school=self.school, entry__currency="USD",
            entry__status__in=("posted", "reversed"),
            entry__entry_date__gte=date(2026, 2, 1),
            entry__entry_date__lte=date(2026, 2, 28),
        )
        income = period_lines.filter(account__account_type="income").aggregate(v=Sum("credit") - Sum("debit"))["v"] or Decimal("0")
        expenses = period_lines.filter(account__account_type="expense").aggregate(v=Sum("debit") - Sum("credit"))["v"] or Decimal("0")
        cash_movement = period_lines.filter(account__is_cash_account=True).aggregate(v=Sum("debit") - Sum("credit"))["v"] or Decimal("0")
        self.assertEqual(income, Decimal("0"))
        self.assertEqual(expenses, Decimal("50.00"))
        self.assertEqual(cash_movement, Decimal("-50.00"))

        # The statement of financial position remains cumulative through the report end date.
        cash_lines = JournalLine.objects.filter(
            account=self.accounts["1000"], entry__school=self.school,
            entry__currency="USD", entry__status__in=("posted", "reversed"),
            entry__entry_date__lte=date(2026, 2, 28),
        )
        cash_balance = (cash_lines.aggregate(v=Sum("debit"))["v"] or Decimal("0")) - (cash_lines.aggregate(v=Sum("credit"))["v"] or Decimal("0"))
        self.assertEqual(cash_balance, Decimal("150.00"))


class FinanceCampusIsolationTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from core.services import install_module, activate_module
        self.school = School.objects.create(
            name="Finance Isolation School", subdomain="finance-isolation",
            email="finance-isolation@example.test", status="active",
        )
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")
        self.user = get_user_model().objects.create_user(
            username="finance-unassigned-staff", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="teacher")
        install_module(school=self.school, module_key="basic-finance")
        activate_module(school=self.school, module_key="basic-finance")
        install_module(school=self.school, module_key="accounting")
        activate_module(school=self.school, module_key="accounting")
        self.entry = post_entry(
            school=self.school, journal=self.journal,
            description="Confidential school-wide journal", currency="USD",
            lines=[
                {"account": self.accounts["1000"], "debit": "125.00"},
                {"account": self.accounts["4100"], "credit": "125.00"},
            ],
        )
        self.client.force_login(self.user)

    def test_unassigned_staff_gets_no_school_wide_basic_finance_totals(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.views.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        ), patch("core.module_access_middleware.user_can_access_module", return_value=True), patch(
            "core.module_access_middleware.has_school_permission", return_value=True
        ):
            response = self.client.get(reverse("finance:basic_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.entry, response.context["recent_entries"])

    def test_unassigned_staff_cannot_open_full_accounting_dashboard(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.module_views.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        ), patch("core.module_access_middleware.user_can_access_module", return_value=True), patch(
            "core.module_access_middleware.has_school_permission", return_value=True
        ):
            response = self.client.get(reverse("finance:accounting_dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_unassigned_staff_cannot_open_full_journal_register(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.views.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        ), patch("core.module_access_middleware.user_can_access_module", return_value=True), patch(
            "core.module_access_middleware.has_school_permission", return_value=True
        ):
            response = self.client.get(reverse("finance:journals"))
        self.assertEqual(response.status_code, 403)



class BasicCashbookViewTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        self.school = School.objects.create(
            name="Cashbook View School", subdomain="cashbook-view-test",
            email="cashbook@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="cashbook-admin", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="headmaster")
        from core.services import install_module, activate_module
        install_module(school=self.school, module_key="basic-finance")
        activate_module(school=self.school, module_key="basic-finance")
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")
        self.client.force_login(self.user)

    def test_cash_direction_filters_use_posted_cash_lines_and_reversal_audit(self):
        from unittest.mock import patch
        from django.urls import reverse

        entry = post_entry(
            school=self.school, journal=self.journal,
            description="Tuition received", currency="USD",
            lines=[
                {"account": self.accounts["1000"], "debit": "100.00"},
                {"account": self.accounts["4100"], "credit": "100.00"},
            ],
        )
        reversal = reverse_entry(entry=entry, reason="Test reversal")

        with patch("finance.module_views.get_default_school", return_value=self.school):
            money_in = self.client.get(reverse("finance:basic_transactions"), {"kind": "money_in"})
            money_out = self.client.get(reverse("finance:basic_transactions"), {"kind": "money_out"})
            all_activity = self.client.get(reverse("finance:basic_transactions"))

            self.assertEqual(money_in.status_code, 200)
            self.assertEqual(money_out.status_code, 200)
            self.assertEqual(all_activity.status_code, 200)
            self.assertNotIn(entry.id, [item.id for item in money_in.context["entries"]])
            self.assertIn(reversal.id, [item.id for item in money_out.context["entries"]])
            self.assertIn(entry.id, [item.id for item in all_activity.context["entries"]])

            detail = self.client.get(reverse(
                "finance:basic_transaction_detail", kwargs={"entry_id": entry.id}
            ))
            self.assertEqual(detail.status_code, 200)
            self.assertContains(detail, "This transaction has been reversed.")

    def test_campus_bursar_cashbook_is_limited_to_assigned_campus(self):
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from schools.models import Campus, CampusUserAssignment, SchoolUser

        assigned = self.school.campuses.get(is_default=True)
        other = Campus.objects.create(school=self.school, name="Other Campus", code="OTHER")
        user = get_user_model().objects.create_user(username="limited-bursar", password="test")
        membership = SchoolUser.objects.create(
            user=user, school=self.school, role="teacher", is_active=True
        )
        CampusUserAssignment.objects.create(
            school_user=membership, campus=assigned, role="bursar", is_active=True
        )
        visible = post_entry(
            school=self.school, journal=self.journal, description="Assigned campus cash",
            currency="USD", campus=assigned,
            lines=[
                {"account": self.accounts["1000"], "debit": "40.00"},
                {"account": self.accounts["4100"], "credit": "40.00"},
            ],
        )
        hidden = post_entry(
            school=self.school, journal=self.journal, description="Other campus cash",
            currency="USD", campus=other,
            lines=[
                {"account": self.accounts["1000"], "debit": "20.00"},
                {"account": self.accounts["4100"], "credit": "20.00"},
            ],
        )
        unassigned = post_entry(
            school=self.school, journal=self.journal, description="Unassigned legacy cash",
            currency="USD",
            lines=[
                {"account": self.accounts["1000"], "debit": "10.00"},
                {"account": self.accounts["4100"], "credit": "10.00"},
            ],
        )
        self.client.force_login(user)
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), patch(
            "finance.module_views.get_default_school", return_value=self.school
        ):
            response = self.client.get(reverse("finance:basic_transactions"))
            self.assertEqual(response.status_code, 200)
            visible_ids = [item.id for item in response.context["entries"]]
            self.assertIn(visible.id, visible_ids)
            self.assertNotIn(hidden.id, visible_ids)
            self.assertNotIn(unassigned.id, visible_ids)
            self.assertEqual(self.client.get(reverse(
                "finance:basic_transaction_detail", kwargs={"entry_id": hidden.id}
            )).status_code, 403)
            self.assertEqual(self.client.get(reverse(
                "finance:basic_transaction_detail", kwargs={"entry_id": unassigned.id}
            )).status_code, 403)

    def test_invalid_date_range_is_reported_and_returns_no_rows(self):
        from unittest.mock import patch
        from django.urls import reverse

        with patch("finance.module_views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("finance:basic_transactions"), {
                "start": "2026-12-10", "end": "2026-12-01",
            })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["date_error"])
        self.assertEqual(response.context["entries"].paginator.count, 0)



class TrialBalanceCutoffTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from .models import Account
        self.school = School.objects.create(
            name="Trial Balance Cutoff School",
            subdomain="trial-balance-cutoff",
            email="trial-balance@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="trial-balance-admin", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="headmaster")
        from core.services import install_module, activate_module
        install_module(school=self.school, module_key="accounting")
        activate_module(school=self.school, module_key="accounting")
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")
        self.archived_income = Account.objects.create(
            school=self.school, code="4900", name="Archived income account",
            account_type="income", is_active=True,
        )
        self.client.force_login(self.user)

    def test_trial_balance_is_as_at_date_and_keeps_archived_accounts_with_balances(self):
        from datetime import date
        from unittest.mock import patch
        from django.urls import reverse

        post_entry(
            school=self.school, journal=self.journal,
            description="Earlier income", currency="USD",
            entry_date=date(2026, 1, 10),
            lines=[
                {"account": self.accounts["1000"], "debit": "150.00"},
                {"account": self.archived_income, "credit": "150.00"},
            ],
        )
        Account = type(self.archived_income)
        Account.objects.filter(pk=self.archived_income.pk).update(is_active=False)
        post_entry(
            school=self.school, journal=self.journal,
            description="Later expense", currency="USD",
            entry_date=date(2026, 2, 10),
            lines=[
                {"account": self.accounts["5100"], "debit": "40.00"},
                {"account": self.accounts["1000"], "credit": "40.00"},
            ],
        )
        with patch("finance.views.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        ), patch("core.module_access_middleware.user_can_access_module", return_value=True), patch(
            "core.module_access_middleware.has_school_permission", return_value=True
        ):
            response = self.client.get(
                reverse("finance:trial_balance"),
                {"currency": "USD", "as_at": "2026-01-31"},
            )

        self.assertEqual(response.status_code, 200, response.content.decode("utf-8", errors="replace")[:1200])
        self.assertEqual(response.context["total_debit"], Decimal("150.00"))
        self.assertEqual(response.context["total_credit"], Decimal("150.00"))
        self.assertTrue(response.context["is_balanced"])
        self.assertEqual(response.context["as_at"], date(2026, 1, 31))
        self.assertIn(
            self.archived_income,
            [row["account"] for row in response.context["rows"]],
        )
        self.assertNotIn(
            self.accounts["5100"],
            [row["account"] for row in response.context["rows"]],
        )

    def test_invalid_trial_balance_date_is_reported(self):
        from unittest.mock import patch
        from django.urls import reverse

        with patch("finance.views.get_default_school", return_value=self.school):
            response = self.client.get(
                reverse("finance:trial_balance"), {"as_at": "not-a-date"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["date_error"])



class FinancialStatementAccumulatedResultsTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        self.school = School.objects.create(
            name="Accumulated Results School", subdomain="accumulated-results",
            email="accumulated@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="accumulated-results-admin", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="headmaster")
        from core.services import install_module, activate_module
        install_module(school=self.school, module_key="accounting")
        activate_module(school=self.school, module_key="accounting")
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")
        self.client.force_login(self.user)

    def test_balance_sheet_uses_cumulative_results_not_selected_period_profit(self):
        from datetime import date
        from unittest.mock import patch
        from django.urls import reverse

        post_entry(
            school=self.school, journal=self.journal, description="Prior year income",
            currency="USD", entry_date=date(2025, 12, 15),
            lines=[
                {"account": self.accounts["1000"], "debit": "300.00"},
                {"account": self.accounts["4000"], "credit": "300.00"},
            ],
        )
        post_entry(
            school=self.school, journal=self.journal, description="Current year expense",
            currency="USD", entry_date=date(2026, 2, 15),
            lines=[
                {"account": self.accounts["5100"], "debit": "80.00"},
                {"account": self.accounts["1000"], "credit": "80.00"},
            ],
        )
        with patch("finance.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("finance:financial_reports"), {
                "currency": "USD", "start": "2026-01-01", "end": "2026-12-31",
            })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["net_profit"], Decimal("-80.00"))
        self.assertEqual(response.context["accumulated_results"], Decimal("220.00"))
        self.assertEqual(response.context["total_assets"], Decimal("220.00"))
        self.assertEqual(response.context["total_equity"], Decimal("220.00"))
        self.assertTrue(response.context["balance_sheet_balanced"])
        self.assertEqual(response.context["balance_difference"], Decimal("0.00"))

    def test_invalid_report_period_is_flagged(self):
        from unittest.mock import patch
        from django.urls import reverse

        with patch("finance.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("finance:financial_reports"), {
                "start": "2026-12-31", "end": "2026-01-01",
            })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["date_error"])



class AccountingPeriodControlTests(TestCase):
    def setUp(self):
        from .models import AccountingPeriod
        self.AccountingPeriod = AccountingPeriod
        self.school = School.objects.create(
            name="Period Control School", subdomain="period-control",
            email="period-control@example.test", status="active",
        )
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")

    def _post_income_and_expense(self, currency, income, expense):
        from datetime import date
        post_entry(
            school=self.school, journal=self.journal, description=f"{currency} income",
            currency=currency, entry_date=date(2026, 6, 10),
            lines=[
                {"account": self.accounts["1000"], "debit": income},
                {"account": self.accounts["4000"], "credit": income},
            ],
        )
        post_entry(
            school=self.school, journal=self.journal, description=f"{currency} expense",
            currency=currency, entry_date=date(2026, 7, 10),
            lines=[
                {"account": self.accounts["5000"], "debit": expense},
                {"account": self.accounts["1000"], "credit": expense},
            ],
        )

    def test_annual_close_transfers_each_currency_and_reopen_reverses_closings(self):
        from datetime import date
        from django.db.models import Sum
        from .models import AccountingPeriodClosing
        from .services import close_accounting_period, reopen_accounting_period

        self._post_income_and_expense("USD", "100.00", "30.00")
        self._post_income_and_expense("ZWG", "50.00", "70.00")
        period = self.AccountingPeriod.objects.create(
            school=self.school, name="FY 2026", period_type="annual",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )

        close_accounting_period(period=period)
        period.refresh_from_db()
        closings = list(AccountingPeriodClosing.objects.filter(period=period).select_related("entry"))
        self.assertEqual(period.status, "closed")
        self.assertEqual({item.currency for item in closings}, {"USD", "ZWG"})
        self.assertEqual({item.entry.currency for item in closings}, {"USD", "ZWG"})

        for currency in ("USD", "ZWG"):
            for code in ("4000", "5000"):
                account_lines = JournalLine.objects.filter(
                    account=self.accounts[code], entry__school=self.school,
                    entry__currency=currency, entry__status__in=("posted", "reversed"),
                    entry__entry_date__gte=date(2026, 1, 1), entry__entry_date__lte=date(2026, 12, 31),
                )
                debit = account_lines.aggregate(v=Sum("debit"))["v"] or Decimal("0.00")
                credit = account_lines.aggregate(v=Sum("credit"))["v"] or Decimal("0.00")
                self.assertEqual(debit, credit, f"{currency} P&L account {code} should close to zero")

        with self.assertRaises(ValidationError):
            post_entry(
                school=self.school, journal=self.journal, description="Blocked late posting",
                currency="USD", entry_date=date(2026, 8, 1),
                lines=[
                    {"account": self.accounts["1000"], "debit": "1.00"},
                    {"account": self.accounts["4100"], "credit": "1.00"},
                ],
            )

        reopen_accounting_period(period=period, reason="Approved correction")
        period.refresh_from_db()
        self.assertEqual(period.status, "open")
        for closing in closings:
            closing.entry.refresh_from_db()
            self.assertEqual(closing.entry.status, "reversed")
            self.assertTrue(closing.entry.reversal_entries.exists())

        corrected = post_entry(
            school=self.school, journal=self.journal, description="Correction after approved reopen",
            currency="USD", entry_date=date(2026, 8, 1),
            lines=[
                {"account": self.accounts["1000"], "debit": "1.00"},
                {"account": self.accounts["4100"], "credit": "1.00"},
            ],
        )
        self.assertEqual(corrected.status, "posted")

    def test_closed_month_blocks_posting_without_creating_year_end_entry(self):
        from datetime import date
        from .services import close_accounting_period

        period = self.AccountingPeriod.objects.create(
            school=self.school, name="June 2026", period_type="monthly",
            start_date=date(2026, 6, 1), end_date=date(2026, 6, 30),
        )
        close_accounting_period(period=period)
        self.assertFalse(period.closings.exists())
        with self.assertRaises(ValidationError):
            post_entry(
                school=self.school, journal=self.journal, description="Closed month posting",
                currency="USD", entry_date=date(2026, 6, 15),
                lines=[
                    {"account": self.accounts["1000"], "debit": "10.00"},
                    {"account": self.accounts["4100"], "credit": "10.00"},
                ],
            )

    def test_overlapping_periods_are_rejected(self):
        from datetime import date
        self.AccountingPeriod.objects.create(
            school=self.school, name="First half", period_type="custom",
            start_date=date(2026, 1, 1), end_date=date(2026, 6, 30),
        )
        with self.assertRaises(ValidationError):
            self.AccountingPeriod.objects.create(
                school=self.school, name="Overlapping second period", period_type="custom",
                start_date=date(2026, 6, 1), end_date=date(2026, 12, 31),
            )


    def test_annual_period_can_contain_monthly_period_and_close_after_month_lock(self):
        from datetime import date
        from .services import close_accounting_period

        annual = self.AccountingPeriod.objects.create(
            school=self.school, name="FY 2026 nested", period_type="annual",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        december = self.AccountingPeriod.objects.create(
            school=self.school, name="December 2026 nested", period_type="monthly",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
        )
        post_entry(
            school=self.school, journal=self.journal, description="December tuition",
            currency="USD", entry_date=date(2026, 12, 10),
            lines=[
                {"account": self.accounts["1000"], "debit": "20.00"},
                {"account": self.accounts["4000"], "credit": "20.00"},
            ],
        )
        close_accounting_period(period=december)
        close_accounting_period(period=annual)
        annual.refresh_from_db()
        self.assertEqual(annual.status, "closed")
        self.assertEqual(annual.closings.count(), 1)



class AccountingPeriodViewTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from core.services import install_module, activate_module
        self.school = School.objects.create(
            name="Period View School", subdomain="period-view",
            email="period-view@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="period-view-admin", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="headmaster")
        install_module(school=self.school, module_key="accounting")
        activate_module(school=self.school, module_key="accounting")
        self.client.force_login(self.user)

    def test_period_register_renders_and_creates_financial_year(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("finance:accounting_periods"))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Accounting periods")
            created = self.client.post(reverse("finance:accounting_periods"), {
                "name": "FY 2027", "period_type": "annual",
                "start_date": "2027-01-01", "end_date": "2027-12-31",
            })
        self.assertEqual(created.status_code, 302)
        period = self.school.accounting_periods.get(name="FY 2027")
        self.assertTrue(period.is_year_end)
        self.assertEqual(period.status, "open")

    def test_overlapping_period_error_is_shown_in_register(self):
        from datetime import date
        from unittest.mock import patch
        from django.urls import reverse
        from .models import AccountingPeriod
        AccountingPeriod.objects.create(
            school=self.school, name="FY 2027 existing", period_type="annual",
            start_date=date(2027, 1, 1), end_date=date(2027, 12, 31),
        )
        with patch("finance.views.get_default_school", return_value=self.school):
            response = self.client.post(reverse("finance:accounting_periods"), {
                "name": "FY 2027 overlap", "period_type": "annual",
                "start_date": "2027-06-01", "end_date": "2028-05-31",
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot overlap")


class OpeningBalanceAndTaxTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Opening Balance School", subdomain="opening-balances",
            email="opening-balances@example.test", status="active",
        )
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")

    def test_balanced_opening_batch_posts_once_and_is_auditable(self):
        from datetime import date
        from .models import OpeningBalanceBatch
        from .services import create_opening_balance_batch
        batch = create_opening_balance_batch(
            school=self.school, opening_date=date(2026, 1, 1), currency="USD",
            lines=[
                {"account": self.accounts["1000"], "debit": "500.00", "credit": "0"},
                {"account": self.accounts["1010"], "debit": "250.00", "credit": "0"},
                {"account": self.accounts["2000"], "debit": "0", "credit": "150.00"},
                {"account": self.accounts["3000"], "debit": "0", "credit": "600.00"},
            ],
            note="Migration from legacy ledger",
        )
        self.assertEqual(batch.journal_entry.status, "posted")
        self.assertEqual(batch.journal_entry.source, "opening_balance")
        self.assertEqual(batch.journal_entry.total_debit, Decimal("750.00"))
        self.assertEqual(batch.journal_entry.total_credit, Decimal("750.00"))
        self.assertEqual(OpeningBalanceBatch.objects.filter(school=self.school).count(), 1)
        with self.assertRaises(ValidationError):
            create_opening_balance_batch(
                school=self.school, opening_date=date(2026, 1, 1), currency="USD",
                lines=[
                    {"account": self.accounts["1000"], "debit": "10.00", "credit": "0"},
                    {"account": self.accounts["3000"], "debit": "0", "credit": "10.00"},
                ],
            )

    def test_unbalanced_or_profit_and_loss_opening_import_is_rejected(self):
        from datetime import date
        from .services import create_opening_balance_batch
        with self.assertRaisesMessage(ValidationError, "not balanced"):
            create_opening_balance_batch(
                school=self.school, opening_date=date(2026, 1, 1), currency="USD",
                lines=[
                    {"account": self.accounts["1000"], "debit": "100.00", "credit": "0"},
                    {"account": self.accounts["3000"], "debit": "0", "credit": "90.00"},
                ],
            )
        with self.assertRaisesMessage(ValidationError, "balance-sheet account"):
            create_opening_balance_batch(
                school=self.school, opening_date=date(2026, 1, 1), currency="USD",
                lines=[
                    {"account": self.accounts["1000"], "debit": "100.00", "credit": "0"},
                    {"account": self.accounts["4000"], "debit": "0", "credit": "100.00"},
                ],
            )

    def test_tax_rates_validate_tax_account_types_and_school_ownership(self):
        from .models import TaxRate, TaxConfiguration
        rate = TaxRate.objects.create(
            school=self.school, name="Test standard tax", code="TST",
            rate=Decimal("15.0000"), treatment="standard",
            output_tax_account=self.accounts["2200"], input_tax_account=self.accounts["1200"],
        )
        config = TaxConfiguration.objects.create(
            school=self.school, is_registered=True, tax_number="TEST-001",
            basis="accrual", default_sales_tax=rate, default_purchase_tax=rate,
        )
        self.assertEqual(config.default_sales_tax_id, rate.pk)
        with self.assertRaises(ValidationError):
            TaxRate.objects.create(
                school=self.school, name="Bad tax account", code="BAD",
                rate=Decimal("15.0000"), output_tax_account=self.accounts["1000"],
            )
        with self.assertRaises(ValidationError):
            TaxRate.objects.create(
                school=self.school, name="Invalid exempt rate", code="EXEMPT_BAD",
                rate=Decimal("5.0000"), treatment="exempt",
            )


class OpeningBalanceAndTaxViewTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from core.services import install_module, activate_module
        self.school = School.objects.create(
            name="Opening and Tax UI School", subdomain="opening-tax-ui",
            email="opening-tax-ui@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="opening-tax-admin", password="test-password"
        )
        SchoolUser.objects.create(user=self.user, school=self.school, role="headmaster")
        install_module(school=self.school, module_key="accounting")
        activate_module(school=self.school, module_key="accounting")
        self.accounts = ensure_finance_setup(self.school)
        self.client.force_login(self.user)

    def test_opening_balance_page_imports_a_balanced_trial_balance(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.views.get_default_school", return_value=self.school):
            page = self.client.get(reverse("finance:opening_balances"))
            self.assertEqual(page.status_code, 200)
            self.assertContains(page, "Import opening balances")
            response = self.client.post(reverse("finance:opening_balances"), {
                "opening_date": "2026-01-01", "currency": "USD",
                "account": [str(self.accounts["1000"].pk), str(self.accounts["3000"].pk)],
                "debit": ["100.00", ""], "credit": ["", "100.00"],
                "note": "Migration test",
            })
        self.assertEqual(response.status_code, 302)
        batch = self.school.opening_balance_batches.get(currency="USD")
        self.assertEqual(batch.journal_entry.status, "posted")
        self.assertEqual(batch.journal_entry.total_debit, Decimal("100.00"))

    def test_tax_settings_page_creates_rate_linked_to_vat_control_accounts(self):
        from unittest.mock import patch
        from django.urls import reverse
        with patch("finance.views.get_default_school", return_value=self.school):
            page = self.client.get(reverse("finance:tax_settings"))
            self.assertEqual(page.status_code, 200)
            response = self.client.post(reverse("finance:tax_settings"), {
                "action": "add_rate", "name": "Test VAT", "code": "TVAT",
                "rate": "15.0000", "treatment": "standard",
            })
        self.assertEqual(response.status_code, 302)
        rate = self.school.tax_rates.get(code="TVAT")
        self.assertEqual(rate.input_tax_account.code, "1200")
        self.assertEqual(rate.output_tax_account.code, "2200")


class TaxTransactionPostingTests(TestCase):
    def setUp(self):
        from .models import TaxRate
        self.school = School.objects.create(
            name="Tax Posting School", subdomain="tax-posting",
            email="tax-posting@example.test", status="active",
        )
        self.accounts = ensure_finance_setup(self.school)
        self.rate = TaxRate.objects.create(
            school=self.school, name="Standard VAT", code="VAT15",
            rate=Decimal("15.0000"), treatment="standard",
            output_tax_account=self.accounts["2200"],
            input_tax_account=self.accounts["1200"],
        )

    def _student(self):
        from django.contrib.auth import get_user_model
        from schools.models import SchoolUser
        from academics.models import Student
        user = get_user_model().objects.create_user(
            username="tax-student", password="test-password"
        )
        member = SchoolUser.objects.create(user=user, school=self.school, role="student")
        return Student.objects.create(
            user=user, school=self.school, school_user=member,
            admission_number="TAX-001", gender="M", address="Test address",
        )

    def test_tax_inclusive_fee_invoice_splits_output_tax_from_income(self):
        from fees.models import FeeInvoice
        invoice = FeeInvoice.objects.create(
            school=self.school, student=self._student(),
            invoice_number="TAX-FEE-001", amount=Decimal("115.00"),
            currency="USD", tax_rate=self.rate,
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.tax_amount, Decimal("15.00"))
        self.assertEqual(invoice.net_amount, Decimal("100.00"))
        entry = JournalEntry.objects.get(
            school=self.school, source="fee_invoice", source_object_id=str(invoice.pk)
        )
        self.assertEqual(entry.total_debit, Decimal("115.00"))
        self.assertEqual(entry.total_credit, Decimal("115.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["4000"]).credit, Decimal("100.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["2200"]).credit, Decimal("15.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["1100"]).debit, Decimal("115.00"))

    def test_tax_inclusive_supplier_bill_splits_input_tax_from_expense(self):
        from .models import Supplier, SupplierBill
        from .services import post_supplier_bill
        supplier = Supplier.objects.create(school=self.school, name="Tax Test Supplier")
        bill = SupplierBill(
            school=self.school, supplier=supplier, bill_number="TAX-SUP-001",
            description="Office supplies", expense_account=self.accounts["5000"],
            amount=Decimal("115.00"), currency="USD", tax_rate=self.rate,
        )
        bill.full_clean()
        bill.save()
        self.assertEqual(bill.tax_amount, Decimal("15.00"))
        self.assertEqual(bill.net_amount, Decimal("100.00"))
        post_supplier_bill(bill=bill)
        entry = bill.journal_entry
        entry.refresh_from_db()
        self.assertEqual(entry.total_debit, Decimal("115.00"))
        self.assertEqual(entry.total_credit, Decimal("115.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["5000"]).debit, Decimal("100.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["1200"]).debit, Decimal("15.00"))
        self.assertEqual(entry.lines.get(account=self.accounts["2000"]).credit, Decimal("115.00"))

    def test_default_sales_and_purchase_rates_are_applied_only_when_registered(self):
        from .models import TaxConfiguration, Supplier, SupplierBill
        from fees.models import FeeInvoice
        from .services import post_supplier_bill
        TaxConfiguration.objects.create(
            school=self.school, is_registered=True, basis="accrual",
            default_sales_tax=self.rate, default_purchase_tax=self.rate,
        )
        invoice = FeeInvoice.objects.create(
            school=self.school, student=self._student(),
            invoice_number="TAX-DEFAULT-001", amount=Decimal("230.00"), currency="USD",
        )
        self.assertEqual(invoice.tax_rate_id, self.rate.pk)
        self.assertEqual(invoice.tax_amount, Decimal("30.00"))
        supplier = Supplier.objects.create(school=self.school, name="Default Tax Supplier")
        bill = SupplierBill.objects.create(
            school=self.school, supplier=supplier, bill_number="TAX-DEFAULT-BILL",
            description="Equipment", expense_account=self.accounts["5000"],
            amount=Decimal("230.00"), currency="USD",
        )
        self.assertEqual(bill.tax_rate_id, self.rate.pk)
        self.assertEqual(bill.tax_amount, Decimal("30.00"))
        post_supplier_bill(bill=bill)
        self.assertEqual(bill.journal_entry.total_debit, Decimal("230.00"))

    def test_cash_basis_tax_configuration_rejects_accrual_ledger_posting(self):
        from .models import TaxConfiguration
        from fees.models import FeeInvoice
        TaxConfiguration.objects.create(
            school=self.school, is_registered=True, basis="cash",
            default_sales_tax=self.rate,
        )
        with self.assertRaisesMessage(ValidationError, "accrual tax basis"):
            FeeInvoice.objects.create(
                school=self.school, student=self._student(),
                invoice_number="TAX-CASH-001", amount=Decimal("115.00"),
                currency="USD", tax_rate=self.rate,
            )


    def test_tax_rate_cannot_be_changed_after_a_document_uses_it(self):
        from fees.models import FeeInvoice
        invoice = FeeInvoice.objects.create(
            school=self.school, student=self._student(),
            invoice_number="TAX-LOCK-001", amount=Decimal("115.00"),
            currency="USD", tax_rate=self.rate,
        )
        self.assertEqual(invoice.tax_amount, Decimal("15.00"))
        self.rate.rate = Decimal("16.0000")
        with self.assertRaisesMessage(ValidationError, "cannot be edited"):
            self.rate.save()
        self.rate.refresh_from_db()
        self.rate.is_active = False
        self.rate.save()
        self.assertFalse(self.rate.is_active)


class TaxReportViewTests(TestCase):
    def test_tax_report_shows_tax_totals_by_sales_and_purchase(self):
        from datetime import date
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from schools.models import SchoolUser
        from academics.models import Student
        from fees.models import FeeInvoice
        from .models import TaxRate, Supplier, SupplierBill
        from .services import post_supplier_bill
        school = School.objects.create(
            name="Tax Report School", subdomain="tax-report",
            email="tax-report@example.test", status="active",
        )
        user = get_user_model().objects.create_user(username="tax-report-admin", password="test")
        SchoolUser.objects.create(user=user, school=school, role="headmaster")
        from core.services import install_module, activate_module
        install_module(school=school, module_key="accounting")
        activate_module(school=school, module_key="accounting")
        accounts = ensure_finance_setup(school)
        rate = TaxRate.objects.create(
            school=school, name="Standard VAT", code="VAT15",
            rate=Decimal("15.0000"), treatment="standard",
            output_tax_account=accounts["2200"], input_tax_account=accounts["1200"],
        )
        student_user = get_user_model().objects.create_user(username="tax-report-student", password="test")
        student_member = SchoolUser.objects.create(user=student_user, school=school, role="student")
        student = Student.objects.create(
            user=student_user, school=school, school_user=student_member,
            admission_number="TR-001", gender="M", address="Test address",
        )
        today = date.today()
        FeeInvoice.objects.create(
            school=school, student=student, invoice_number="TR-FEE-001",
            amount=Decimal("115.00"), currency="USD", issued_date=today, tax_rate=rate,
        )
        supplier = Supplier.objects.create(school=school, name="Report Supplier")
        bill = SupplierBill.objects.create(
            school=school, supplier=supplier, bill_number="TR-BILL-001",
            description="Materials", issue_date=today, expense_account=accounts["5000"],
            amount=Decimal("230.00"), currency="USD", tax_rate=rate,
        )
        post_supplier_bill(bill=bill)
        client = self.client
        client.force_login(user)
        with patch("finance.views.get_default_school", return_value=school):
            response = client.get(reverse("finance:tax_report"), {
                "start": today.isoformat(), "end": today.isoformat(),
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sales · Output tax")
        self.assertContains(response, "Purchases · Input tax")
        self.assertContains(response, "Reconciled")
        self.assertContains(response, "15.00")
        self.assertContains(response, "30.00")
        bucket = response.context["totals"]["USD"]
        self.assertEqual(bucket["output_ledger"], Decimal("15.00"))
        self.assertEqual(bucket["input_ledger"], Decimal("30.00"))
        self.assertEqual(bucket["ledger_net_tax"], Decimal("-15.00"))
        self.assertTrue(bucket["reconciled"])

    def test_supplier_tax_requires_school_asset_control_account(self):
        from .models import Supplier, SupplierBill, TaxRate
        school = School.objects.create(name="Bad Tax Map School", subdomain="bad-tax-map", email="bad-tax-map@example.test", status="active")
        accounts = ensure_finance_setup(school)
        supplier = Supplier.objects.create(school=school, name="Invalid Mapping Supplier")
        bad_rate = TaxRate.objects.create(
            school=school, name="Inactive input mapping", code="BADINPUT",
            rate=Decimal("15.0000"), treatment="standard",
            output_tax_account=accounts["2200"],
            input_tax_account=accounts["1200"],
        )
        accounts["1200"].__class__.objects.filter(pk=accounts["1200"].pk).update(is_active=False)
        accounts["1200"].refresh_from_db()
        bad_rate.input_tax_account = accounts["1200"]
        bill = SupplierBill(
            school=school, supplier=supplier, bill_number="BAD-TAX-001",
            description="Invalid tax mapping", expense_account=accounts["5000"],
            amount=Decimal("115.00"), tax_rate=bad_rate,
        )
        with self.assertRaisesMessage(ValidationError, "active asset control account"):
            bill.full_clean()


class FinanceWorkflowTests(TestCase):
    """Drive the finance screens the way staff use them."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.core.cache import cache
        from django.utils import timezone
        from core.services import install_module, activate_module
        from schools.models import CampusUserAssignment, SchoolUser
        cache.clear()
        self.school = School.objects.create(
            name="Finance Workflow School", subdomain="finance-workflow",
            email="workflow@example.test", status="active",
        )
        for key in ("basic-finance", "accounting"):
            install_module(school=self.school, module_key=key)
            activate_module(school=self.school, module_key=key)
        self.accounts = ensure_finance_setup(self.school)
        self.journal = self.school.finance_journals.get(code="GEN")
        self.today = timezone.localdate()
        self.campus = self.school.campuses.get(is_default=True)
        User = get_user_model()
        self.members = {}
        for username, role in (("wf-admin", "admin"), ("wf-central", "central_bursar"), ("wf-campus", "teacher")):
            self.members[username] = SchoolUser.objects.create(
                user=User.objects.create_user(username=username, password="test"), school=self.school, role=role,
            )
        CampusUserAssignment.objects.create(
            school_user=self.members["wf-campus"], campus=self.campus, role="bursar", is_active=True,
        )
        self.as_user("wf-central")

    def as_user(self, username):
        self.client.force_login(self.members[username].user)

    def url(self, name, *args):
        from django.urls import reverse
        return reverse(f"finance:{name}", args=args)

    def message(self, response):
        from django.contrib.messages import get_messages
        return " ".join(str(item) for item in get_messages(response.wsgi_request))

    def simple(self, **changes):
        data = {
            "kind": "income", "date": self.today.isoformat(), "description": "Uniform sales", "amount": "100.00",
            "currency": "USD", "payment_account": self.accounts["1000"].pk,
            "category_account": self.accounts["4100"].pk, "reference": "",
        }
        data.update(changes)
        return self.client.post(self.url("simple_transaction"), data)

    def post_journal(self, source="manual", **extra):
        return post_entry(
            school=self.school, journal=self.journal, description="Entry", currency=extra.pop("currency", "USD"),
            source=source, lines=[
                {"account": self.accounts["1000"], "debit": "50"}, {"account": self.accounts["4100"], "credit": "50"},
            ], **extra,
        )

    def make_bill(self, **changes):
        from .models import Supplier
        supplier, _ = Supplier.objects.get_or_create(school=self.school, name="Paper Co")
        data = {
            "supplier": supplier.pk, "bill_number": "B1", "issue_date": self.today.isoformat(), "due_date": "",
            "currency": "USD", "description": "Paper", "expense_account": self.accounts["5100"].pk,
            "amount": "115.00", "tax_rate": "",
        }
        data.update(changes)
        return self.client.post(self.url("supplier_bill_create"), data)

    def test_campus_bursar_records_income_once(self):
        self.as_user("wf-campus")
        self.assertRedirects(self.simple(), self.url("basic_dashboard"))
        repeated = self.simple()
        self.assertContains(repeated, "identical transaction was recorded")
        entry = JournalEntry.objects.get(source="basic_income")
        self.assertEqual(entry.total_debit, Decimal("100.00"))
        self.assertEqual(entry.campus, self.campus)
        self.assertRedirects(self.simple(reference="second sale"), self.url("basic_dashboard"))

    def test_invalid_simple_transaction_is_explained(self):
        self.assertContains(self.simple(amount="0"), "greater than or equal to 0.01")
        self.assertContains(self.simple(kind="expense"), "category matching the transaction type")
        self.assertFalse(JournalEntry.objects.exists())

    def test_simple_transaction_can_be_reversed_by_a_manager_only(self):
        self.as_user("wf-campus")
        self.simple()
        self.as_user("wf-central")
        entry = JournalEntry.objects.get(source="basic_income")
        detail = self.url("basic_transaction_detail", entry.pk)
        reverse_url = self.url("basic_transaction_reverse", entry.pk)
        self.assertContains(self.client.get(detail), reverse_url)
        self.as_user("wf-campus")
        self.assertNotContains(self.client.get(detail), reverse_url)
        self.assertEqual(self.client.post(reverse_url, {"reason": "wrong amount"}).status_code, 403)
        self.as_user("wf-central")
        self.client.post(reverse_url, {"reason": "wrong amount"})
        entry.refresh_from_db()
        self.assertEqual(entry.status, "reversed")
        self.assertNotContains(self.client.get(detail), reverse_url)

    def test_entries_owned_by_another_screen_cannot_be_reversed_from_the_journal(self):
        entry = self.post_journal(source="fee_invoice", source_object_id="9")
        response = self.client.post(self.url("reverse", entry.pk), {"reason": "tidy up please"})
        entry.refresh_from_db()
        self.assertEqual(entry.status, "posted")
        self.assertIn("under Fees", self.message(response))
        self.assertNotContains(self.client.get(self.url("journals")), self.url("reverse", entry.pk))

    def test_journal_register_links_to_detail_and_pages(self):
        for _ in range(51):
            entry = self.post_journal()
        response = self.client.get(self.url("journals"))
        self.assertEqual(response.context["entries"].paginator.num_pages, 2)
        self.assertContains(response, self.url("journal_detail", entry.pk))
        self.assertContains(self.client.get(self.url("journal_detail", entry.pk)), "Accounting breakdown")
        self.as_user("wf-campus")
        self.assertEqual(self.client.get(self.url("journal_detail", entry.pk)).status_code, 403)

    def test_wrong_opening_balances_can_be_reversed_and_imported_again(self):
        from .models import OpeningBalanceBatch
        def load(debit, credit):
            return self.client.post(self.url("opening_balances"), {
                "opening_date": self.today.isoformat(), "currency": "USD", "note": "Migration",
                "account": [self.accounts["1010"].pk, self.accounts["3000"].pk],
                "debit": [debit, ""], "credit": ["", credit],
            })
        unbalanced = load("4321.50", "1")
        self.assertIn("not balanced", self.message(unbalanced))
        self.assertContains(unbalanced, 'value="4321.50"')
        for amount in ("400", "500", "600"):
            self.assertEqual(load(amount, amount).status_code, 302)
            self.assertIn("already exists", self.message(load("1", "1")))
            batch = OpeningBalanceBatch.objects.get()
            self.assertEqual(batch.journal_entry.total_debit, Decimal(amount))
            self.client.post(self.url("reverse", batch.journal_entry_id), {"reason": "wrong figures"})

    def test_closed_year_still_reports_its_income_and_expenses(self):
        from datetime import date
        from .models import AccountingPeriod
        from .services import close_accounting_period, reopen_accounting_period
        self.post_journal()
        period = AccountingPeriod.objects.create(
            school=self.school, name="FY", period_type="annual",
            start_date=date(self.today.year, 1, 1), end_date=date(self.today.year, 12, 31),
        )
        def check():
            report = self.client.get(self.url("financial_reports"), {"end": f"{self.today.year}-12-31"}).context
            self.assertEqual(report["total_income"], Decimal("50.00"))
            self.assertTrue(report["balance_sheet_balanced"])
            self.assertEqual(self.client.get(self.url("basic_dashboard")).context["income"], Decimal("50.00"))
            self.assertEqual(self.client.get(self.url("accounting_dashboard")).context["income"], Decimal("50.00"))
        close_accounting_period(period=period)
        check()
        self.assertContains(self.simple(), "accounting period is closed")
        reopen_accounting_period(period=period, reason="correction")
        check()

    def test_reports_accept_every_currency_fees_can_post(self):
        self.post_journal(currency="ZWG")
        for name in ("trial_balance", "financial_reports", "basic_dashboard"):
            self.assertEqual(self.client.get(self.url(name), {"currency": "ZWG"}).context["currency"], "ZWG")
        ledger = self.client.get(self.url("ledger", self.accounts["1000"].pk), {"currency": "ZWG"})
        self.assertEqual(len(ledger.context["rows"]), 1)

    def test_historical_zwl_entries_remain_reportable_but_new_forms_use_iso_currencies(self):
        self.post_journal(currency="ZWL")
        for name in ("trial_balance", "financial_reports", "basic_dashboard"):
            response = self.client.get(self.url(name), {"currency": "ZWL"})
            self.assertEqual(response.context["currency"], "ZWL")
        ledger = self.client.get(self.url("ledger", self.accounts["1000"].pk), {"currency": "ZWL"})
        self.assertEqual(len(ledger.context["rows"]), 1)
        from .forms import CURRENCY_CHOICES
        self.assertNotIn("ZWL", dict(CURRENCY_CHOICES))
        self.assertIn("ZWG", dict(CURRENCY_CHOICES))

    def test_accounts_can_be_edited_but_posting_accounts_are_protected(self):
        data = {"code": "5200", "name": "Transport", "account_type": "expense", "is_active": "on"}
        self.client.post(self.url("accounts"), data)
        account = Account.objects.get(school=self.school, code="5200")
        self.client.post(self.url("account_edit", account.pk), {**data, "name": "Transport costs", "is_active": ""})
        account.refresh_from_db()
        self.assertEqual((account.name, account.is_active), ("Transport costs", False))
        cash = {"code": "1000", "name": "Cash", "account_type": "asset", "is_cash_account": "on"}
        self.assertContains(self.client.post(self.url("account_edit", self.accounts["1000"].pk), cash), "cannot be archived")
        self.assertContains(
            self.client.post(self.url("account_edit", self.accounts["4100"].pk), {**data, "code": "4100"}),
            "used by postings",
        )

    def test_supplier_bill_payment_and_reversal(self):
        from .models import SupplierBill, SupplierPayment
        self.assertEqual(self.make_bill().status_code, 302)
        self.assertContains(self.make_bill(), "already recorded for this supplier")
        bill = SupplierBill.objects.get()
        def pay(amount):
            return self.client.post(self.url("supplier_payment_create", bill.pk), {
                "amount": amount, "payment_date": self.today.isoformat(),
                "payment_account": self.accounts["1010"].pk, "reference": "",
            })
        self.assertIn("recorded and posted", self.message(pay("50.00")))
        self.assertIn("identical", self.message(pay("50.00")))
        self.assertIn("cannot exceed", self.message(pay("70.00")))
        self.assertIn("Amount", self.message(pay("")))
        payment = SupplierPayment.objects.get()
        self.assertEqual(payment.journal_entry.campus, bill.journal_entry.campus)
        bill.refresh_from_db()
        self.assertEqual((bill.status, bill.balance), ("partial", Decimal("65.00")))
        self.client.post(self.url("supplier_payment_reverse", payment.pk), {"reason": "bounced"})
        self.client.post(self.url("supplier_bill_reverse", bill.pk), {"reason": "wrong supplier"})
        bill.refresh_from_db()
        self.assertEqual((bill.status, bill.paid_amount), ("reversed", Decimal("0.00")))

    def test_stale_bill_cannot_be_overpaid(self):
        from .models import SupplierBill
        from .services import pay_supplier_bill
        self.make_bill()
        first, stale = SupplierBill.objects.get(), SupplierBill.objects.get()
        args = {"amount": "100", "payment_account": self.accounts["1010"], "payment_date": self.today}
        pay_supplier_bill(bill=first, **args)
        with self.assertRaises(ValidationError):
            pay_supplier_bill(bill=stale, **args)

    def test_taxed_bill_can_be_entered_and_default_tax_can_be_declined(self):
        from .models import SupplierBill, TaxConfiguration, TaxRate
        rate = TaxRate.objects.create(
            school=self.school, name="VAT", code="VAT", rate=Decimal("15"),
            input_tax_account=self.accounts["1200"], output_tax_account=self.accounts["2200"],
        )
        TaxConfiguration.objects.create(school=self.school, is_registered=True, default_purchase_tax=rate)
        self.assertEqual(self.make_bill(tax_rate=rate.pk).status_code, 302)
        self.assertEqual(self.make_bill(bill_number="B2").status_code, 302)
        self.assertEqual(
            dict(SupplierBill.objects.values_list("bill_number", "tax_amount")),
            {"B1": Decimal("15.00"), "B2": Decimal("0.00")},
        )

    def test_tax_rates_can_be_archived_and_unusable_defaults_are_refused(self):
        from .models import TaxConfiguration, TaxRate
        rate = TaxRate.objects.create(school=self.school, name="Zero", code="Z", rate=0, treatment="zero")
        withholding = TaxRate.objects.create(school=self.school, name="WHT", code="W", rate=10, treatment="withholding")
        page = self.url("tax_settings")
        self.client.post(page, {"basis": "accrual", "is_registered": "on", "default_sales_tax": withholding.pk})
        self.assertIsNone(TaxConfiguration.objects.get(school=self.school).default_sales_tax)
        refused = self.client.post(page, {"basis": "cash", "is_registered": "on", "default_sales_tax": rate.pk})
        self.assertIn("not available yet", self.message(refused))
        self.client.post(page, {"action": "toggle_rate", "rate_id": rate.pk})
        rate.refresh_from_db()
        self.assertFalse(rate.is_active)

    def test_reversed_receipt_and_its_reversal_can_both_be_reconciled(self):
        entry = self.post_journal()
        reversal = reverse_entry(entry=entry, reason="Cheque returned unpaid")
        lines = [item.lines.get(account=self.accounts["1000"]).pk for item in (entry, reversal)]
        response = self.client.post(self.url("bank_reconciliation"), {
            "account": self.accounts["1000"].pk, "period_start": self.today.isoformat(),
            "period_end": self.today.isoformat(), "currency": "USD", "opening_balance": "10",
            "statement_balance": "10", "notes": "", "line_ids": lines,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(BankReconciliation.objects.get().items.count(), 2)
