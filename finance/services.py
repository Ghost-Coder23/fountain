from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import Account, Journal, JournalEntry, JournalLine


DEFAULT_ACCOUNTS = [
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


@transaction.atomic
def ensure_finance_setup(school):
    accounts = {}
    for code, name, kind, cash in DEFAULT_ACCOUNTS:
        account, _ = Account.objects.get_or_create(
            school=school, code=code,
            defaults={"name": name, "account_type": kind, "is_cash_account": cash, "allow_reconciliation": cash},
        )
        accounts[code] = account
    for code, name, kind in [("GEN", "General Journal", "general"), ("CSH", "Cash Journal", "cash"), ("BNK", "Bank Journal", "bank")]:
        Journal.objects.get_or_create(
            school=school, code=code,
            defaults={"name": name, "journal_type": kind,
                      "default_debit_account": accounts["1000" if code == "CSH" else "1010"] if code != "GEN" else None,
                      "default_credit_account": accounts["4100"] if code != "GEN" else None},
        )
    return accounts


@transaction.atomic
def post_entry(*, school, journal, description, currency, lines, actor=None, campus=None, reference="", source="manual", source_object_id="", reverse_of=None, entry_date=None):
    if journal.school_id != school.pk:
        raise ValidationError("Journal does not belong to this school.")
    if len(lines) < 2:
        raise ValidationError("A journal entry needs at least two lines.")
    debit_total = Decimal("0.00")
    credit_total = Decimal("0.00")
    for line in lines:
        account = line["account"]
        debit = Decimal(str(line.get("debit", 0))).quantize(Decimal("0.01"))
        credit = Decimal(str(line.get("credit", 0))).quantize(Decimal("0.01"))
        if account.school_id != school.pk or not account.is_active:
            raise ValidationError("Every account must be active and belong to this school.")
        if debit < 0 or credit < 0 or (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
            raise ValidationError("Each line must contain one positive debit or credit amount.")
        debit_total += debit
        credit_total += credit
    if debit_total <= 0 or debit_total != credit_total:
        raise ValidationError("The journal entry is not balanced. Total debits must equal total credits.")
    entry = JournalEntry.objects.create(
        school=school, campus=campus, journal=journal, description=description[:240],
        currency=currency.upper(), reference=reference[:80], source=source,
        created_by=actor, reversed_entry=reverse_of, source_object_id=source_object_id,
        entry_date=entry_date or timezone.localdate(),
    )
    for line in lines:
        JournalLine.objects.create(
            entry=entry, account=line["account"], description=line.get("description", "")[:240],
            debit=Decimal(str(line.get("debit", 0))).quantize(Decimal("0.01")),
            credit=Decimal(str(line.get("credit", 0))).quantize(Decimal("0.01")),
        )
    JournalEntry.objects.filter(pk=entry.pk).update(status="posted", posted_at=timezone.now())
    entry.refresh_from_db()
    try:
        from audittrail.services import record_event
        record_event(school=school, actor=actor.user if actor else None, campus=campus,
                     action="create", module="accounting", obj=entry,
                     summary=f"Posted {currency.upper()} {debit_total} journal entry: {description}",
                     changes={"reference": reference, "debit": str(debit_total), "credit": str(credit_total), "currency": currency.upper()})
    except Exception:
        pass
    return entry


@transaction.atomic
def reverse_entry(*, entry, actor=None, reason=""):
    if entry.status != "posted":
        raise ValidationError("Only posted entries can be reversed.")
    if entry.reversal_entries.exists():
        raise ValidationError("This entry has already been reversed.")
    lines = [{"account": line.account, "debit": line.credit, "credit": line.debit,
              "description": f"Reversal: {line.description}"} for line in entry.lines.select_related("account")]
    reversal = post_entry(school=entry.school, journal=entry.journal,
                          description=f"Reversal of {entry.reference or entry.pk}: {reason}"[:240],
                          currency=entry.currency, lines=lines, actor=actor,
                          campus=entry.campus, reference=f"REV-{entry.reference or entry.pk}",
                          source="reversal", reverse_of=entry)
    JournalEntry.objects.filter(pk=entry.pk).update(status="reversed")
    return reversal
