from decimal import Decimal
from django.db import migrations
from django.utils import timezone


def backfill_fee_ledger(apps, schema_editor):
    Account = apps.get_model("finance", "Account")
    Journal = apps.get_model("finance", "Journal")
    JournalEntry = apps.get_model("finance", "JournalEntry")
    JournalLine = apps.get_model("finance", "JournalLine")
    FeeInvoice = apps.get_model("fees", "FeeInvoice")
    FeePayment = apps.get_model("fees", "FeePayment")

    defaults = [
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
    ]
    schools = set(FeeInvoice.objects.values_list("school_id", flat=True)) | set(
        FeePayment.objects.values_list("invoice__school_id", flat=True)
    )
    for school_id in schools:
        accounts = {}
        for code, name, kind, cash in defaults:
            account, _ = Account.objects.get_or_create(
                school_id=school_id, code=code,
                defaults={"name": name, "account_type": kind, "is_cash_account": cash,
                          "allow_reconciliation": cash, "is_active": True},
            )
            accounts[code] = account
        journals = {}
        for code, name, kind, debit_code, credit_code in [
            ("GEN", "General Journal", "general", None, None),
            ("CSH", "Cash Journal", "cash", "1000", "4100"),
            ("BNK", "Bank Journal", "bank", "1010", "4100"),
        ]:
            journal, _ = Journal.objects.get_or_create(
                school_id=school_id, code=code,
                defaults={"name": name, "journal_type": kind,
                          "default_debit_account_id": accounts[debit_code].pk if debit_code else None,
                          "default_credit_account_id": accounts[credit_code].pk if credit_code else None,
                          "is_active": True},
            )
            journals[code] = journal

        for invoice in FeeInvoice.objects.filter(school_id=school_id, is_void=False).iterator():
            if JournalEntry.objects.filter(school_id=school_id, source="fee_invoice", source_object_id=str(invoice.pk)).exists():
                continue
            entry = JournalEntry.objects.create(
                school_id=school_id, journal_id=journals["GEN"].pk,
                entry_date=invoice.issued_date, reference=invoice.invoice_number,
                description=f"Opening ledger sync: fee invoice {invoice.invoice_number}",
                currency=invoice.currency, source="fee_invoice", source_object_id=str(invoice.pk),
                status="posted", posted_at=timezone.now(), created_by_id=invoice.created_by_id,
            )
            JournalLine.objects.create(entry_id=entry.pk, account_id=accounts["1100"].pk, debit=invoice.amount, credit=Decimal("0.00"))
            JournalLine.objects.create(entry_id=entry.pk, account_id=accounts["4000"].pk, debit=Decimal("0.00"), credit=invoice.amount)

        payments = FeePayment.objects.filter(invoice__school_id=school_id, status="confirmed").select_related("invoice").iterator()
        for payment in payments:
            if JournalEntry.objects.filter(school_id=school_id, source="fee_payment", source_object_id=str(payment.pk)).exists():
                continue
            cash_code = "1000" if payment.method == "cash" else "1010" if payment.method == "bank_transfer" else "1020"
            journal_code = "CSH" if payment.method == "cash" else "BNK" if payment.method == "bank_transfer" else "GEN"
            applied = payment.applied_amount or Decimal("0.00")
            overpayment = max(payment.amount - applied, Decimal("0.00"))
            entry = JournalEntry.objects.create(
                school_id=school_id, journal_id=journals[journal_code].pk,
                entry_date=payment.payment_date.date(), reference=payment.reference or f"PAY-{payment.pk}",
                description=f"Opening ledger sync: fee payment for invoice {payment.invoice.invoice_number}",
                currency=payment.currency, source="fee_payment", source_object_id=str(payment.pk),
                status="posted", posted_at=timezone.now(), created_by_id=payment.received_by_id,
            )
            JournalLine.objects.create(entry_id=entry.pk, account_id=accounts[cash_code].pk, debit=payment.amount, credit=Decimal("0.00"))
            if applied:
                JournalLine.objects.create(entry_id=entry.pk, account_id=accounts["1100"].pk, debit=Decimal("0.00"), credit=applied)
            if overpayment:
                JournalLine.objects.create(entry_id=entry.pk, account_id=accounts["2100"].pk, debit=Decimal("0.00"), credit=overpayment)


def noop_reverse(apps, schema_editor):
    # Financial records are append-only; reversing this migration must not erase posted history.
    pass


class Migration(migrations.Migration):
    dependencies = [("finance", "0001_initial"), ("fees", "0006_feeinvoice_is_void_feeinvoice_replaced_invoice_and_more")]
    operations = [migrations.RunPython(backfill_fee_ledger, noop_reverse)]
