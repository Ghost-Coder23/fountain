from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from .models import Account, Journal, JournalEntry, JournalLine, AccountingPeriod, AccountingPeriodClosing


CURRENCIES = ("USD", "ZWG", "ZAR", "BWP")
# Legacy ZWL remains selectable in read-only reports; new transaction forms use CURRENCIES.
REPORT_CURRENCIES = CURRENCIES + ("ZWL",)

# Entries owned by another screen must be corrected there, otherwise the source
# document (invoice, receipt, bill, payroll run) and the ledger stop agreeing.
SOURCE_CORRECTIONS = {
    "fee_invoice": "amend or void the invoice under Fees",
    "fee_payment": "reverse the payment under Fees",
    "supplier_bill": "reverse the bill from its supplier bill page",
    "supplier_payment": "reverse the payment from its supplier bill page",
    "hr_payroll": "void the payroll run under HR and payroll",
    "year_end_close": "reopen the accounting period",
    "reversal": "post a new entry if the original transaction was correct after all",
}

DEFAULT_ACCOUNTS = [
    ("1000", "Cash on Hand", "asset", True),
    ("1010", "Bank Account", "asset", True),
    ("1020", "Mobile Money and Gateway Clearing", "asset", True),
    ("1100", "Accounts Receivable", "asset", False),
    ("1200", "Input VAT Recoverable", "asset", False),
    ("2000", "Accounts Payable", "liability", False),
    ("2200", "Output VAT Payable", "liability", False),
    ("2100", "Student Credits and Advances", "liability", False),
    ("3000", "Opening Balances and Equity", "equity", False),
    ("3100", "Retained Earnings", "equity", False),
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
            defaults={"name": name, "account_type": kind, "is_cash_account": cash, "allow_reconciliation": cash,
                      "is_control_account": code in {"1100", "2000", "2100"}},
        )
        if account.is_control_account != (code in {"1100", "2000", "2100"}):
            account.is_control_account = code in {"1100", "2000", "2100"}
            account.save(update_fields=["is_control_account"])
        accounts[code] = account
    for code, name, kind in [("GEN", "General Journal", "general"), ("CSH", "Cash Journal", "cash"), ("BNK", "Bank Journal", "bank")]:
        Journal.objects.get_or_create(
            school=school, code=code,
            defaults={"name": name, "journal_type": kind,
                      "default_debit_account": accounts["1000" if code == "CSH" else "1010"] if code != "GEN" else None,
                      "default_credit_account": accounts["4100"] if code != "GEN" else None},
        )
    return accounts


def exclude_year_end_closing(lines):
    """Drop year-end transfers so a closed year still reports its own income and expenses."""
    return lines.exclude(entry__source="year_end_close").exclude(entry__reversed_entry__source="year_end_close")


@transaction.atomic
def create_opening_balance_batch(*, school, opening_date, currency, lines, actor=None, note=""):
    """Post a one-time, balanced opening trial balance for a school and currency."""
    from .models import OpeningBalanceBatch
    currency = (currency or "").upper()
    if currency not in CURRENCIES:
        raise ValidationError("Choose a supported opening-balance currency.")
    if not lines or len(lines) < 2:
        raise ValidationError("Enter at least two opening-balance accounts.")
    batch = OpeningBalanceBatch.objects.select_for_update().filter(
        school=school, currency=currency, opening_date=opening_date
    ).first()
    if batch and batch.journal_entry.status != "reversed":
        raise ValidationError("An opening balance batch already exists for this school, currency and date. Reverse its journal entry first if it was wrong.")
    resolved, seen_accounts = [], set()
    debit_total = Decimal("0.00")
    credit_total = Decimal("0.00")
    for row in lines:
        account = row["account"]
        debit = Decimal(str(row.get("debit") or 0)).quantize(Decimal("0.01"))
        credit = Decimal(str(row.get("credit") or 0)).quantize(Decimal("0.01"))
        if account.school_id != school.pk:
            raise ValidationError("Every opening-balance account must belong to this school.")
        if account.account_type not in {"asset", "liability", "equity"}:
            raise ValidationError(f"{account.code} · {account.name} is not a balance-sheet account. Opening balances cannot be posted to income or expense accounts.")
        if not account.is_active:
            raise ValidationError(f"Account {account.code} is archived. Reactivate it before importing an opening balance.")
        if account.pk in seen_accounts:
            raise ValidationError(f"Account {account.code} appears more than once. Combine its opening balance into one line.")
        seen_accounts.add(account.pk)
        if debit < 0 or credit < 0 or (debit > 0 and credit > 0):
            raise ValidationError("Each opening-balance line must have one non-negative debit or credit amount.")
        if debit == 0 and credit == 0:
            continue
        resolved.append({"account": account, "debit": debit, "credit": credit, "description": "Imported opening balance"})
        debit_total += debit
        credit_total += credit
    if len(resolved) < 2:
        raise ValidationError("Enter at least two non-zero balance-sheet account balances.")
    if debit_total <= 0 or debit_total != credit_total:
        raise ValidationError(f"Opening balances are not balanced. Debits: {debit_total:.2f}; credits: {credit_total:.2f}. Correct the difference before importing.")
    ensure_finance_setup(school)
    journal = school.finance_journals.get(code="GEN")
    source_object_id = f"{currency}:{opening_date.isoformat()}"
    revisions = JournalEntry.objects.filter(
        school=school, source="opening_balance", source_object_id__startswith=source_object_id,
    ).count()
    if revisions:
        source_object_id = f"{source_object_id}:v{revisions + 1}"
    entry = post_entry(
        school=school, journal=journal, description="Opening balances import",
        currency=currency, lines=resolved, actor=actor, entry_date=opening_date,
        reference=f"OB-{opening_date:%Y%m%d}-{currency}", source="opening_balance",
        source_object_id=source_object_id,
    )
    batch = batch or OpeningBalanceBatch(school=school, currency=currency, opening_date=opening_date)
    batch.note = note[:240]
    batch.journal_entry = entry
    batch.created_by = actor
    batch.save()
    try:
        from audittrail.services import record_event
        record_event(school=school, actor=actor.user if actor else None, campus=None,
                     action="create", module="accounting", obj=batch,
                     summary=f"Imported {currency} opening balances dated {opening_date}",
                     changes={"journal_entry": entry.pk, "debits": str(debit_total), "credits": str(credit_total), "account_count": len(resolved)})
    except Exception:
        pass
    return batch


@transaction.atomic
def post_entry(*, school, journal, description, currency, lines, actor=None, campus=None, reference="", source="manual", source_object_id="", reverse_of=None, entry_date=None, allow_closed_period=False, allow_inactive_accounts=False):
    if journal.school_id != school.pk:
        raise ValidationError("Journal does not belong to this school.")
    posting_date = entry_date or timezone.localdate()
    if not allow_closed_period and AccountingPeriod.objects.filter(school=school, status="closed", start_date__lte=posting_date, end_date__gte=posting_date).exists():
        raise ValidationError("This accounting period is closed. Ask an authorised finance administrator to reopen it before posting.")
    if len(lines) < 2:
        raise ValidationError("A journal entry needs at least two lines.")
    debit_total = Decimal("0.00")
    credit_total = Decimal("0.00")
    for line in lines:
        account = line["account"]
        debit = Decimal(str(line.get("debit", 0))).quantize(Decimal("0.01"))
        credit = Decimal(str(line.get("credit", 0))).quantize(Decimal("0.01"))
        if account.school_id != school.pk or (not account.is_active and not allow_inactive_accounts):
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
        entry_date=posting_date,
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
def reverse_entry(*, entry, actor=None, reason="", allow_closed_period=False, allow_inactive_accounts=False, entry_date=None):
    JournalEntry.objects.select_for_update().get(pk=entry.pk)
    entry.refresh_from_db()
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
                          source="reversal", reverse_of=entry, entry_date=entry_date, allow_closed_period=allow_closed_period, allow_inactive_accounts=allow_inactive_accounts)
    JournalEntry.objects.filter(pk=entry.pk).update(status="reversed")
    return reversal


@transaction.atomic
def post_supplier_bill(*, bill, actor=None, campus=None):
    from .models import SupplierBill
    if bill.status != "draft":
        raise ValidationError("Only draft supplier bills can be posted.")
    if bill.expense_account.account_type != "expense":
        raise ValidationError("Choose an expense account for this supplier bill.")
    accounts = ensure_finance_setup(bill.school)
    journal = bill.school.finance_journals.get(code="GEN")
    if bill.tax_amount and bill.tax_amount > 0:
        tax_rate = bill.tax_rate
        if not tax_rate or tax_rate.school_id != bill.school_id:
            raise ValidationError("A valid school tax treatment is required for this taxed supplier bill.")
        if tax_rate.treatment == "withholding" or not tax_rate.input_tax_account_id:
            raise ValidationError("This supplier tax treatment has no supported input-tax control account.")
        if tax_rate.input_tax_account.school_id != bill.school_id or tax_rate.input_tax_account.account_type != "asset":
            raise ValidationError("The input-tax account must be an asset account belonging to this school.")
    lines = [{"account": bill.expense_account, "debit": bill.net_amount}]
    if bill.tax_amount and bill.tax_amount > 0:
        lines.append({"account": bill.tax_rate.input_tax_account, "debit": bill.tax_amount})
    lines.append({"account": accounts["2000"], "credit": bill.amount})
    entry = post_entry(
        school=bill.school, journal=journal,
        description=f"Supplier bill {bill.bill_number}: {bill.supplier.name}",
        currency=bill.currency, reference=bill.bill_number,
        source="supplier_bill", source_object_id=str(bill.pk),
        entry_date=bill.issue_date, actor=actor, campus=campus,
        lines=lines,
    )
    SupplierBill.objects.filter(pk=bill.pk).update(
        status="posted", journal_entry=entry, posted_at=timezone.now(),
    )
    bill.refresh_from_db()
    return bill


@transaction.atomic
def pay_supplier_bill(*, bill, amount, payment_account, payment_date, actor=None, reference=""):
    from .models import SupplierBill, SupplierPayment
    amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    SupplierBill.objects.select_for_update().get(pk=bill.pk)
    bill.refresh_from_db()
    if bill.status not in ("posted", "partial") or amount <= 0 or amount > bill.balance:
        raise ValidationError("Payment must be positive and cannot exceed the outstanding bill balance.")
    if payment_account.school_id != bill.school_id or not payment_account.is_cash_account or not payment_account.is_active:
        raise ValidationError("Choose an active cash, bank or mobile-money account belonging to this school.")
    accounts = ensure_finance_setup(bill.school)
    payment = SupplierPayment(
        school=bill.school, bill=bill, payment_account=payment_account,
        amount=amount, payment_date=payment_date, reference=reference,
        created_by=actor,
    )
    payment.full_clean()
    payment.save()
    journal_code = "CSH" if payment_account.code == "1000" else "BNK" if payment_account.code == "1010" else "GEN"
    journal = bill.school.finance_journals.get(code=journal_code)
    entry = post_entry(
        school=bill.school, journal=journal,
        description=f"Payment to {bill.supplier.name} for bill {bill.bill_number}",
        currency=bill.currency, reference=reference or f"SUP-PAY-{payment.pk}",
        source="supplier_payment", source_object_id=str(payment.pk),
        entry_date=payment_date, actor=actor,
        campus=bill.journal_entry.campus if bill.journal_entry_id else None,
        lines=[
            {"account": accounts["2000"], "debit": amount},
            {"account": payment_account, "credit": amount},
        ],
    )
    SupplierPayment.objects.filter(pk=payment.pk).update(journal_entry=entry)
    new_paid = bill.paid_amount + amount
    new_status = "paid" if new_paid >= bill.amount else "partial"
    SupplierBill.objects.filter(pk=bill.pk).update(paid_amount=new_paid, status=new_status)
    bill.refresh_from_db()
    return payment


@transaction.atomic
def reverse_supplier_payment(*, payment, actor=None, reason=""):
    from .models import SupplierBill, SupplierPayment
    bill = SupplierBill.objects.select_for_update().get(pk=payment.bill_id)
    payment.refresh_from_db()
    if payment.status != "confirmed" or payment.journal_entry_id is None:
        raise ValidationError("Only confirmed supplier payments can be reversed.")
    reversal = reverse_entry(entry=payment.journal_entry, actor=actor, reason=reason)
    SupplierPayment.objects.filter(pk=payment.pk).update(status="reversed")
    new_paid = max(bill.paid_amount - payment.amount, Decimal("0.00"))
    new_status = "posted" if new_paid == 0 else "partial"
    SupplierBill.objects.filter(pk=bill.pk).update(paid_amount=new_paid, status=new_status)
    return reversal


@transaction.atomic
def reverse_supplier_bill(*, bill, actor=None, reason=""):
    from .models import SupplierBill
    SupplierBill.objects.select_for_update().get(pk=bill.pk)
    bill.refresh_from_db()
    if bill.status not in ("posted",) or bill.payments.filter(status="confirmed").exists():
        raise ValidationError("Only unpaid posted bills can be reversed. Reverse supplier payments first.")
    if bill.journal_entry_id is None:
        raise ValidationError("This bill has no accounting posting to reverse.")
    reversal = reverse_entry(entry=bill.journal_entry, actor=actor, reason=reason)
    SupplierBill.objects.filter(pk=bill.pk).update(status="reversed")
    return reversal


@transaction.atomic
def close_accounting_period(*, period, actor=None):
    """Close a period and, for annual periods, close P&L accounts per currency."""
    period = AccountingPeriod.objects.select_for_update().select_related("school").get(pk=period.pk)
    if period.status != "open":
        raise ValidationError("This accounting period is already closed.")
    closing_entries = []
    if period.is_year_end:
        accounts = ensure_finance_setup(period.school)
        retained_earnings = accounts["3100"]
        journal = period.school.finance_journals.get(code="GEN")
        currencies = JournalEntry.objects.filter(
            school=period.school, status__in=("posted", "reversed"),
            entry_date__gte=period.start_date, entry_date__lte=period.end_date,
        ).values_list("currency", flat=True).distinct()
        period.close_count += 1
        for currency in currencies:
            totals = JournalLine.objects.filter(
                entry__school=period.school, entry__currency=currency,
                entry__status__in=("posted", "reversed"),
                entry__entry_date__gte=period.start_date, entry__entry_date__lte=period.end_date,
                account__account_type__in=("income", "expense"),
            ).values("account_id", "account__account_type").annotate(
                debit_total=Sum("debit"), credit_total=Sum("credit"),
            )
            lines = []
            net_profit = Decimal("0.00")
            for row in totals:
                debit = row["debit_total"] or Decimal("0.00")
                credit = row["credit_total"] or Decimal("0.00")
                if row["account__account_type"] == "income":
                    balance = credit - debit
                    net_profit += balance
                else:
                    balance = debit - credit
                    net_profit -= balance
                if balance > 0:
                    if row["account__account_type"] == "income":
                        lines.append({"account_id": row["account_id"], "debit": balance, "credit": Decimal("0.00")})
                    else:
                        lines.append({"account_id": row["account_id"], "debit": Decimal("0.00"), "credit": balance})
                elif balance < 0:
                    reverse_balance = -balance
                    if row["account__account_type"] == "income":
                        lines.append({"account_id": row["account_id"], "debit": Decimal("0.00"), "credit": reverse_balance})
                    else:
                        lines.append({"account_id": row["account_id"], "debit": reverse_balance, "credit": Decimal("0.00")})
            if net_profit > 0:
                lines.append({"account": retained_earnings, "debit": Decimal("0.00"), "credit": net_profit})
            elif net_profit < 0:
                lines.append({"account": retained_earnings, "debit": -net_profit, "credit": Decimal("0.00")})
            if not lines:
                continue
            resolved = []
            for line in lines:
                account = line["account"] if "account" in line else Account.objects.get(pk=line["account_id"], school=period.school)
                resolved.append({
                    "account": account, "debit": line["debit"], "credit": line["credit"],
                    "description": "Year-end transfer to retained earnings" if account.pk == retained_earnings.pk else "Year-end P&L closing",
                })
            entry = post_entry(
                school=period.school, journal=journal, description=f"Year-end closing: {period.name}",
                currency=currency, lines=resolved, actor=actor,
                reference=f"YE-{period.pk}-{period.close_count}-{currency}",
                source="year_end_close", source_object_id=f"{period.pk}:{period.close_count}:{currency}",
                entry_date=period.end_date, allow_closed_period=True, allow_inactive_accounts=True,
            )
            AccountingPeriodClosing.objects.create(
                period=period, currency=currency, revision=period.close_count, entry=entry,
            )
            closing_entries.append(entry)
    period.status = "closed"
    period.closed_at = timezone.now()
    period.closed_by = actor
    if closing_entries:
        period.closing_entry = closing_entries[0]
    period.save(update_fields=["status", "closed_at", "closed_by", "closing_entry", "close_count"])
    try:
        from audittrail.services import record_event
        record_event(
            school=period.school, actor=actor.user if actor else None,
            action="update", module="accounting", obj=period,
            summary=f"Closed accounting period {period.name}",
            changes={"status": "closed", "year_end": period.is_year_end,
                     "closing_entries": [entry.pk for entry in closing_entries]},
        )
    except Exception:
        pass
    return period


@transaction.atomic
def reopen_accounting_period(*, period, actor=None, reason=""):
    """Reopen a period and reverse every posted currency-specific year-end closing entry."""
    period = AccountingPeriod.objects.select_for_update().select_related("school").get(pk=period.pk)
    if period.status != "closed":
        raise ValidationError("Only a closed accounting period can be reopened.")
    reversals = []
    if period.is_year_end:
        closings = period.closings.select_related("entry").filter(entry__status="posted")
        for closing in closings:
            reversals.append(reverse_entry(
                entry=closing.entry, actor=actor, reason=reason or f"Reopening {period.name}",
                allow_closed_period=True, allow_inactive_accounts=True, entry_date=period.end_date,
            ))
    period.status = "open"
    period.reopened_at = timezone.now()
    period.reopened_by = actor
    period.save(update_fields=["status", "reopened_at", "reopened_by"])
    try:
        from audittrail.services import record_event
        record_event(
            school=period.school, actor=actor.user if actor else None,
            action="update", module="accounting", obj=period,
            summary=f"Reopened accounting period {period.name}",
            changes={"status": "open", "reason": reason,
                     "reversal_entries": [entry.pk for entry in reversals]},
        )
    except Exception:
        pass
    return period



def _fee_campus(invoice):
    """Campus of the student billed, so campus bursars see their own fee entries."""
    section = invoice.student.current_class
    if section is not None:
        return section.campus
    return invoice.academic_year.campus if invoice.academic_year_id else None


@transaction.atomic
def sync_fee_invoice_to_ledger(*, invoice, actor=None, reverse_only=False, replace=False, reason=""):
    """Recognise an issued fee invoice and keep amendments/voids auditable."""
    from .models import JournalEntry
    from django.core.exceptions import ValidationError

    if invoice.is_void and not reverse_only:
        return None
    existing = JournalEntry.objects.filter(
        school=invoice.school, source="fee_invoice",
        status="posted",
        source_object_id__in=[str(invoice.pk)] + list(
            JournalEntry.objects.filter(
                school=invoice.school, source="fee_invoice",
                source_object_id__startswith=f"{invoice.pk}:v",
            ).values_list("source_object_id", flat=True)
        ),
    ).order_by("-id").first()
    if existing:
        reverse_entry(entry=existing, actor=actor, reason=reason or ("Invoice amended" if replace else "Invoice voided"))
    if reverse_only:
        return None
    if existing and not replace:
        return existing

    accounts = ensure_finance_setup(invoice.school)
    lines = [{"account": accounts["1100"], "debit": invoice.amount, "description": f"Receivable for invoice {invoice.invoice_number}"}]
    net_amount = max(invoice.amount - (invoice.tax_amount or Decimal("0.00")), Decimal("0.00"))
    if net_amount > 0:
        lines.append({"account": accounts["4000"], "credit": net_amount, "description": "School fees income"})
    if invoice.tax_amount and invoice.tax_amount > 0:
        tax_account = invoice.tax_rate.output_tax_account if invoice.tax_rate_id else accounts["2200"]
        if tax_account.school_id != invoice.school_id or tax_account.account_type != "liability":
            raise ValidationError("The fee invoice output-tax account must be a liability account belonging to this school.")
        lines.append({"account": tax_account, "credit": invoice.tax_amount, "description": "Output tax on school fees"})
    journal = invoice.school.finance_journals.get(code="GEN")
    source_id = str(invoice.pk)
    if JournalEntry.objects.filter(school=invoice.school, source="fee_invoice", source_object_id=source_id).exists():
        version = 2
        while JournalEntry.objects.filter(school=invoice.school, source="fee_invoice", source_object_id=f"{invoice.pk}:v{version}").exists():
            version += 1
        source_id = f"{invoice.pk}:v{version}"
    return post_entry(
        school=invoice.school, journal=journal,
        description=f"Fee invoice {invoice.invoice_number}: {invoice.student}",
        currency=invoice.currency, lines=lines, actor=actor,
        campus=_fee_campus(invoice), reference=invoice.invoice_number, source="fee_invoice",
        source_object_id=source_id, entry_date=invoice.issued_date,
    )


@transaction.atomic
def sync_fee_payment_to_ledger(*, payment, actor=None, previous=None, reason=""):
    """Post confirmed receipts and reverse prior postings on amendments/reversals."""
    from .models import JournalEntry
    from django.core.exceptions import ValidationError

    source_base = str(payment.pk)
    active_entries = JournalEntry.objects.filter(
        school=payment.invoice.school, source="fee_payment",
        status="posted",
        source_object_id__in=[source_base] + list(
            JournalEntry.objects.filter(
                school=payment.invoice.school, source="fee_payment",
                source_object_id__startswith=f"{source_base}:v",
            ).values_list("source_object_id", flat=True)
        ),
    ).order_by("-id")
    existing = active_entries.first()
    changed = previous is None or any(
        previous.get(field) != getattr(payment, field)
        for field in ("amount", "method", "status", "payment_date", "applied_amount", "reference")
    )
    if existing and (payment.status != "confirmed" or changed):
        reverse_entry(
            entry=existing, actor=actor,
            reason=reason or payment.reversal_reason or payment.notes or "Fee payment amended or reversed",
        )
    if payment.status != "confirmed" or not changed:
        return None
    if existing:
        source_id = f"{source_base}:v2"
        version = 2
        while JournalEntry.objects.filter(school=payment.invoice.school, source="fee_payment", source_object_id=source_id).exists():
            version += 1
            source_id = f"{source_base}:v{version}"
    else:
        source_id = source_base

    accounts = ensure_finance_setup(payment.invoice.school)
    applied = Decimal(payment.applied_amount or 0).quantize(Decimal("0.01"))
    overpayment = max(Decimal(payment.amount) - applied, Decimal("0.00"))
    if (payment.reference or "").strip().lower() == "applied student credit":
        lines = [
            {"account": accounts["2100"], "debit": Decimal(payment.amount), "description": "Apply student credit to fees"},
            {"account": accounts["1100"], "credit": Decimal(payment.amount), "description": f"Settle invoice {payment.invoice.invoice_number}"},
        ]
    else:
        cash_codes = {
            "cash": "1000", "bank_transfer": "1010",
            "paynow": "1020", "ecocash": "1020", "onemoney": "1020",
            "zimswitch": "1020", "other": "1020",
        }
        cash_account = accounts[cash_codes.get(payment.method, "1020")]
        lines = [{"account": cash_account, "debit": payment.amount, "description": f"{payment.get_method_display()} receipt"}]
        if applied > 0:
            lines.append({"account": accounts["1100"], "credit": applied, "description": f"Receipt against invoice {payment.invoice.invoice_number}"})
        if overpayment > 0:
            lines.append({"account": accounts["2100"], "credit": overpayment, "description": "Unallocated student credit"})
    journal_code = "CSH" if payment.method == "cash" else "BNK" if payment.method == "bank_transfer" else "GEN"
    journal = payment.invoice.school.finance_journals.get(code=journal_code)
    return post_entry(
        school=payment.invoice.school, journal=journal,
        description=f"Fee payment for invoice {payment.invoice.invoice_number}",
        currency=payment.currency, lines=lines, actor=actor, campus=_fee_campus(payment.invoice),
        reference=payment.reference or f"FEE-PAY-{payment.pk}",
        source="fee_payment", source_object_id=source_id,
        entry_date=payment.payment_date.date(),
    )
