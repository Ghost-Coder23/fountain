from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from schools.models import School, Campus, SchoolUser


class Account(models.Model):
    TYPES = [("asset", "Asset"), ("liability", "Liability"), ("equity", "Equity"), ("income", "Income"), ("expense", "Expense")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="finance_accounts")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=140)
    account_type = models.CharField(max_length=16, choices=TYPES)
    description = models.TextField(blank=True)
    is_control_account = models.BooleanField(default=False)
    is_cash_account = models.BooleanField(default=False)
    allow_reconciliation = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="finance_unique_account_code")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Journal(models.Model):
    TYPES = [("general", "General"), ("cash", "Cash"), ("bank", "Bank"), ("sales", "Sales"), ("purchases", "Purchases")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="finance_journals")
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=12)
    journal_type = models.CharField(max_length=16, choices=TYPES, default="general")
    default_debit_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="default_debit_journals")
    default_credit_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="default_credit_journals")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("code",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="finance_unique_journal_code")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class JournalEntry(models.Model):
    STATUSES = [("draft", "Draft"), ("posted", "Posted"), ("reversed", "Reversed")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="finance_entries")
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name="finance_entries")
    journal = models.ForeignKey(Journal, on_delete=models.PROTECT, related_name="entries")
    entry_date = models.DateField(default=timezone.localdate, db_index=True)
    reference = models.CharField(max_length=80, blank=True, db_index=True)
    description = models.CharField(max_length=240)
    currency = models.CharField(max_length=3, default="USD")
    source = models.CharField(max_length=40, default="manual", db_index=True)
    source_object_id = models.CharField(max_length=80, blank=True, db_index=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="finance_entries")
    posted_at = models.DateTimeField(null=True, blank=True)
    reversed_entry = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal_entries")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-entry_date", "-id")
        constraints = [models.UniqueConstraint(fields=("school", "source", "source_object_id"), condition=~models.Q(source_object_id=""), name="finance_unique_source_entry")]

    def __str__(self):
        return self.reference or f"Entry #{self.pk}"

    def save(self, *args, **kwargs):
        if self.pk and JournalEntry.objects.filter(pk=self.pk, status__in=("posted", "reversed")).exists():
            raise ValidationError("Posted accounting entries are immutable. Create a reversal instead.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status in ("posted", "reversed"):
            raise ValidationError("Posted accounting entries cannot be deleted.")
        return super().delete(*args, **kwargs)

    @property
    def source_label(self):
        return self.source.replace("_", " ").capitalize()

    @property
    def correction_hint(self):
        """Where an entry created by another screen must be corrected; blank if it can be reversed here."""
        from .services import SOURCE_CORRECTIONS
        return SOURCE_CORRECTIONS.get(self.source, "")

    @property
    def total_debit(self):
        return self.lines.aggregate(total=models.Sum("debit"))["total"] or Decimal("0.00")

    @property
    def total_credit(self):
        return self.lines.aggregate(total=models.Sum("credit"))["total"] or Decimal("0.00")


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="journal_lines")
    description = models.CharField(max_length=240, blank=True)
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        ordering = ("id",)
        constraints = [models.CheckConstraint(condition=(models.Q(debit__gte=0) & models.Q(credit__gte=0)), name="finance_journal_line_nonnegative")]

    def clean(self):
        if (self.debit > 0 and self.credit > 0) or (self.debit == 0 and self.credit == 0):
            raise ValidationError("A journal line must contain either a debit or a credit, not both.")
        if self.entry_id and self.account_id and self.entry.school_id != self.account.school_id:
            raise ValidationError("The account must belong to the same school as the journal entry.")
        if self.entry_id and self.entry.status in ("posted", "reversed"):
            raise ValidationError("Lines on posted entries are immutable.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.entry.status in ("posted", "reversed"):
            raise ValidationError("Lines on posted entries cannot be deleted.")
        return super().delete(*args, **kwargs)


class AccountingPeriod(models.Model):
    PERIOD_TYPES = [
        ("monthly", "Monthly"),
        ("quarterly", "Quarterly"),
        ("annual", "Financial year"),
        ("custom", "Custom period"),
    ]
    STATUSES = [("open", "Open"), ("closed", "Closed")]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="accounting_periods")
    name = models.CharField(max_length=100)
    period_type = models.CharField(max_length=12, choices=PERIOD_TYPES, default="monthly")
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=8, choices=STATUSES, default="open", db_index=True)
    is_year_end = models.BooleanField(default=False)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        SchoolUser, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="closed_accounting_periods",
    )
    reopened_at = models.DateTimeField(null=True, blank=True)
    reopened_by = models.ForeignKey(
        SchoolUser, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reopened_accounting_periods",
    )
    closing_entry = models.ForeignKey(
        "JournalEntry", null=True, blank=True, on_delete=models.PROTECT,
        related_name="accounting_period_closures",
    )
    close_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "name")
        constraints = [
            models.UniqueConstraint(fields=("school", "name"), name="finance_unique_period_name"),
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="finance_period_valid_dates"),
        ]

    def clean(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValidationError("The period end date must be on or after its start date.")
        if self.period_type == "annual" and not self.is_year_end:
            self.is_year_end = True
        if self.is_year_end and self.period_type != "annual":
            raise ValidationError("Only a financial-year period can perform a retained-earnings closing.")
        if self.school_id and self.start_date and self.end_date:
            overlaps = AccountingPeriod.objects.filter(
                school_id=self.school_id,
                period_type=self.period_type,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            if self.pk:
                overlaps = overlaps.exclude(pk=self.pk)
            if overlaps.exists():
                raise ValidationError("Accounting periods for the same school cannot overlap.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.start_date} – {self.end_date})"


class AccountingPeriodClosing(models.Model):
    period = models.ForeignKey(AccountingPeriod, on_delete=models.CASCADE, related_name="closings")
    currency = models.CharField(max_length=3)
    revision = models.PositiveIntegerField(default=1)
    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="period_closing_records")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("currency", "revision")
        constraints = [
            models.UniqueConstraint(fields=("period", "currency", "revision"), name="finance_unique_period_closing_revision"),
        ]


class BankReconciliation(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="bank_reconciliations")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="reconciliations")
    period_start = models.DateField()
    period_end = models.DateField()
    currency = models.CharField(max_length=3, default="USD")
    opening_balance = models.DecimalField(max_digits=16, decimal_places=2)
    statement_balance = models.DecimalField(max_digits=16, decimal_places=2)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_bank_reconciliations")
    reconciled_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="completed_bank_reconciliations")
    reconciled_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-period_end", "-id")

    def clean(self):
        if self.account_id and self.school_id and self.account.school_id != self.school_id:
            raise ValidationError("The bank account must belong to this school.")
        if self.period_start and self.period_end and self.period_start > self.period_end:
            raise ValidationError("The reconciliation start date must be on or before the end date.")
        if self.account_id and not self.account.allow_reconciliation:
            raise ValidationError("This account is not configured for reconciliation.")
        if self.currency:
            self.currency = self.currency.upper()

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def matched_movement(self):
        return self.items.aggregate(v=models.Sum("journal_line__debit") - models.Sum("journal_line__credit"))["v"] or Decimal("0.00")

    @property
    def calculated_closing_balance(self):
        return self.opening_balance + self.matched_movement

    @property
    def difference(self):
        return self.statement_balance - self.calculated_closing_balance


class BankReconciliationItem(models.Model):
    reconciliation = models.ForeignKey(BankReconciliation, on_delete=models.CASCADE, related_name="items")
    journal_line = models.OneToOneField(JournalLine, on_delete=models.PROTECT, related_name="bank_reconciliation")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("journal_line__entry__entry_date", "id")

    def clean(self):
        if not self.reconciliation_id or not self.journal_line_id:
            return
        reconciliation = self.reconciliation
        line = self.journal_line
        entry = line.entry
        if entry.school_id != reconciliation.school_id:
            raise ValidationError("The transaction must belong to the same school as the reconciliation.")
        if line.account_id != reconciliation.account_id:
            raise ValidationError("The transaction must use the bank or cash account being reconciled.")
        if entry.currency != reconciliation.currency:
            raise ValidationError("The transaction currency must match the reconciliation currency.")
        if not (reconciliation.period_start <= entry.entry_date <= reconciliation.period_end):
            raise ValidationError("The transaction date must fall within the reconciliation period.")
        if entry.status not in ("posted", "reversed"):
            raise ValidationError("Only posted transactions can be reconciled.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Supplier(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="finance_suppliers")
    name = models.CharField(max_length=180)
    contact_person = models.CharField(max_length=140, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    tax_number = models.CharField(max_length=60, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "name"), name="finance_unique_supplier_name")]

    def __str__(self):
        return self.name


class SupplierBill(models.Model):
    STATUSES = [("draft", "Draft"), ("posted", "Posted"), ("partial", "Partially paid"), ("paid", "Paid"), ("reversed", "Reversed")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="supplier_bills")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bills")
    bill_number = models.CharField(max_length=80)
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="USD")
    description = models.CharField(max_length=240)
    expense_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="supplier_bills")
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    tax_rate = models.ForeignKey("TaxRate", null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_bills")
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    journal_entry = models.ForeignKey(JournalEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_bills")
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_supplier_bills")
    posted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-issue_date", "-id")
        constraints = [models.UniqueConstraint(fields=("school", "supplier", "bill_number"), name="finance_unique_supplier_bill_number")]

    @property
    def net_amount(self):
        return max(self.amount - (self.tax_amount or Decimal("0.00")), Decimal("0.00"))

    def _apply_tax(self):
        if not self.tax_rate_id and self.school_id and self._state.adding and not getattr(self, "tax_declined", False):
            config = getattr(self.school, "tax_configuration", None)
            if config and config.is_registered and config.default_purchase_tax_id and config.default_purchase_tax.is_active:
                self.tax_rate = config.default_purchase_tax
        if not self.tax_rate_id:
            self.tax_amount = Decimal("0.00")
            return
        config = getattr(self.school, "tax_configuration", None)
        if config and config.basis != "accrual":
            raise ValidationError("Automated supplier tax posting currently requires the accrual tax basis.")
        if self.tax_rate.school_id != self.school_id:
            raise ValidationError("The selected tax treatment must belong to this school.")
        if self._state.adding and not self.tax_rate.is_active:
            raise ValidationError("Choose an active purchase tax treatment.")
        if self.tax_rate.treatment == "withholding":
            raise ValidationError("Withholding tax is not supported on supplier bills. Select a standard, zero-rated or exempt purchase treatment.")
        rate = self.tax_rate.rate or Decimal("0")
        if rate > 0 and (not self.tax_rate.input_tax_account_id or self.tax_rate.input_tax_account.school_id != self.school_id or self.tax_rate.input_tax_account.account_type != "asset" or not self.tax_rate.input_tax_account.is_active):
            raise ValidationError("The selected purchase tax treatment needs an asset control account from this school.")
        denominator = Decimal("100") + rate
        self.tax_amount = ((self.amount * rate / denominator).quantize(Decimal("0.01")) if rate and denominator else Decimal("0.00"))

    def clean(self):
        if self.supplier_id and self.school_id and self.supplier.school_id != self.school_id:
            raise ValidationError("The supplier must belong to this school.")
        if self.expense_account_id and self.school_id and self.expense_account.school_id != self.school_id:
            raise ValidationError("The expense account must belong to this school.")
        if self.tax_rate_id:
            if self.tax_rate.school_id != self.school_id:
                raise ValidationError("The selected tax treatment must belong to this school.")
            if self.tax_rate.treatment == "withholding":
                raise ValidationError("Withholding tax is not supported on supplier bills.")
            if self.tax_rate.rate > 0 and (
                not self.tax_rate.input_tax_account_id
                or self.tax_rate.input_tax_account.school_id != self.school_id
                or self.tax_rate.input_tax_account.account_type != "asset"
                or not self.tax_rate.input_tax_account.is_active
            ):
                raise ValidationError("The selected purchase tax treatment needs an active asset control account from this school.")
        if self.amount is not None and self.amount <= 0:
            raise ValidationError("Bill amount must be greater than zero.")

    def save(self, *args, **kwargs):
        self._apply_tax()
        if self.pk and SupplierBill.objects.filter(pk=self.pk, status__in=("posted", "partial", "paid", "reversed")).exists():
            raise ValidationError("Posted supplier bills are locked. Use a reversal or adjustment.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status != "draft":
            raise ValidationError("Posted supplier bills cannot be deleted.")
        return super().delete(*args, **kwargs)

    @property
    def balance(self):
        return max(self.amount - self.paid_amount, Decimal("0.00"))


class SupplierPayment(models.Model):
    STATUSES = [("confirmed", "Confirmed"), ("reversed", "Reversed")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="supplier_payments")
    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="payments")
    payment_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="supplier_payments")
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    payment_date = models.DateField(default=timezone.localdate)
    reference = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="confirmed")
    journal_entry = models.ForeignKey(JournalEntry, null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_payments")
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="supplier_payments")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-payment_date", "-id")

    def clean(self):
        if self.bill_id and self.school_id and self.bill.school_id != self.school_id:
            raise ValidationError("The bill must belong to this school.")
        if self.payment_account_id and self.school_id and self.payment_account.school_id != self.school_id:
            raise ValidationError("The payment account must belong to this school.")
        if self.payment_account_id and not self.payment_account.is_cash_account:
            raise ValidationError("Choose a cash, bank or mobile-money account.")
        if self.amount is not None and self.amount <= 0:
            raise ValidationError("Payment amount must be greater than zero.")

    def save(self, *args, **kwargs):
        if self.pk and SupplierPayment.objects.filter(pk=self.pk).exists():
            raise ValidationError("Supplier payments are immutable. Reverse the payment and record a corrected one.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Supplier payments cannot be deleted. Reverse the payment instead.")

class OpeningBalanceBatch(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="opening_balance_batches")
    currency = models.CharField(max_length=3)
    opening_date = models.DateField()
    note = models.CharField(max_length=240, blank=True)
    journal_entry = models.OneToOneField(JournalEntry, on_delete=models.PROTECT, related_name="opening_balance_batch")
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="opening_balance_batches")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-opening_date", "-id")
        constraints = [models.UniqueConstraint(fields=("school", "currency", "opening_date"), name="finance_unique_opening_batch")]

    def clean(self):
        if self.journal_entry_id and self.school_id and self.journal_entry.school_id != self.school_id:
            raise ValidationError("The opening journal must belong to the same school.")
        if self.journal_entry_id and self.currency and self.journal_entry.currency != self.currency:
            raise ValidationError("The opening journal currency must match the batch currency.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class TaxRate(models.Model):
    TREATMENTS = [("standard", "Standard"), ("zero", "Zero-rated"), ("exempt", "Exempt"), ("withholding", "Withholding")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="tax_rates")
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)
    rate = models.DecimalField(max_digits=7, decimal_places=4)
    treatment = models.CharField(max_length=16, choices=TREATMENTS, default="standard")
    output_tax_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="output_tax_rates")
    input_tax_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="input_tax_rates")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="finance_unique_tax_rate_code")]

    def clean(self):
        if self.rate is not None and (self.rate < 0 or self.rate > 100):
            raise ValidationError("Tax rate must be between 0 and 100.")
        if self.output_tax_account_id and (self.output_tax_account.school_id != self.school_id or self.output_tax_account.account_type != "liability"):
            raise ValidationError("Output tax must use a liability account from this school.")
        if self.input_tax_account_id and (self.input_tax_account.school_id != self.school_id or self.input_tax_account.account_type != "asset"):
            raise ValidationError("Input tax must use an asset account from this school.")
        if self.treatment in {"zero", "exempt"} and self.rate != 0:
            raise ValidationError("Zero-rated and exempt tax treatments must have a zero rate.")

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.pk:
            previous = TaxRate.objects.filter(pk=self.pk).values(
                "name", "code", "rate", "treatment",
                "output_tax_account_id", "input_tax_account_id",
            ).first()
            if previous:
                immutable_fields = ("name", "code", "rate", "treatment", "output_tax_account_id", "input_tax_account_id")
                changed = any(previous[field] != getattr(self, field) for field in immutable_fields)
                if changed and (self.fee_invoices.exists() or self.supplier_bills.exists()):
                    raise ValidationError("A tax treatment already used on invoices or bills cannot be edited. Create a new rate and archive the old one.")
        return super().save(*args, **kwargs)


class TaxConfiguration(models.Model):
    BASIS = [("accrual", "Accrual"), ("cash", "Cash")]
    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="tax_configuration")
    is_registered = models.BooleanField(default=False)
    tax_number = models.CharField(max_length=60, blank=True)
    basis = models.CharField(max_length=12, choices=BASIS, default="accrual")
    default_sales_tax = models.ForeignKey(TaxRate, null=True, blank=True, on_delete=models.SET_NULL, related_name="default_for_sales_schools")
    default_purchase_tax = models.ForeignKey(TaxRate, null=True, blank=True, on_delete=models.SET_NULL, related_name="default_for_purchase_schools")
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        for field in ("default_sales_tax", "default_purchase_tax"):
            rate = getattr(self, field)
            if rate and rate.school_id != self.school_id:
                raise ValidationError("Default tax rates must belong to this school.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
