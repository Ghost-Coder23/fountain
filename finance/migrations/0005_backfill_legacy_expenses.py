from decimal import Decimal
from django.db import migrations
from django.utils import timezone


def backfill_legacy_expenses(apps, schema_editor):
    Expense = apps.get_model("fees", "Expense")
    Account = apps.get_model("finance", "Account")
    Journal = apps.get_model("finance", "Journal")
    JournalEntry = apps.get_model("finance", "JournalEntry")
    JournalLine = apps.get_model("finance", "JournalLine")

    for school_id in Expense.objects.values_list("school_id", flat=True).distinct().iterator():
        accounts = {}
        for code, name, kind, is_cash in [
            ("1000", "Cash on Hand", "asset", True),
            ("1010", "Bank Account", "asset", True),
            ("1020", "Mobile Money and Gateway Clearing", "asset", True),
            ("1100", "Accounts Receivable", "asset", False),
            ("2000", "Accounts Payable", "liability", False),
            ("2100", "Student Credits and Advances", "liability", False),
            ("3000", "Opening Balances and Equity", "equity", False),
            ("4000", "School Fees and Tuition Income", "income", False),
            ("4100", "Other Income", "income", False),
            ("5000", "Staff and Operating Expenses", "expense", False),
            ("5100", "Utilities and Maintenance", "expense", False),
        ]:
            account, _ = Account.objects.get_or_create(
                school_id=school_id, code=code,
                defaults={"name": name, "account_type": kind,
                          "is_cash_account": is_cash,
                          "allow_reconciliation": is_cash, "is_active": True},
            )
            accounts[code] = account

        journal, _ = Journal.objects.get_or_create(
            school_id=school_id, code="CSH",
            defaults={"name": "Cash Journal", "journal_type": "cash",
                      "default_debit_account_id": accounts["1000"].pk,
                      "default_credit_account_id": accounts["4100"].pk,
                      "is_active": True},
        )
        for expense in Expense.objects.filter(school_id=school_id).iterator():
            if not expense.amount or expense.amount <= Decimal("0.00"):
                continue
            source_id = str(expense.pk)
            if JournalEntry.objects.filter(
                school_id=school_id, source="legacy_expense",
                source_object_id=source_id,
            ).exists():
                continue
            entry = JournalEntry.objects.create(
                school_id=school_id, journal_id=journal.pk,
                entry_date=expense.date, reference=expense.reference or f"EXP-{expense.pk}",
                description=f"Opening ledger sync: expense {expense.title}"[:240],
                currency=expense.currency, source="legacy_expense",
                source_object_id=source_id, status="posted",
                posted_at=timezone.now(), created_by_id=expense.recorded_by_id,
            )
            JournalLine.objects.create(
                entry_id=entry.pk, account_id=accounts["5000"].pk,
                debit=expense.amount, credit=Decimal("0.00"),
            )
            JournalLine.objects.create(
                entry_id=entry.pk, account_id=accounts["1000"].pk,
                debit=Decimal("0.00"), credit=expense.amount,
            )


def noop_reverse(apps, schema_editor):
    # Posted financial history is retained if this migration is reversed.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0004_supplier_payables"),
        ("fees", "0006_feeinvoice_is_void_feeinvoice_replaced_invoice_and_more"),
    ]
    operations = [migrations.RunPython(backfill_legacy_expenses, noop_reverse)]
