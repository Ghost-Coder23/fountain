"""
Fees models - Fee structures, invoices, payments
"""
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from schools.models import School, SchoolUser
from academics.models import Student, AcademicYear, ClassLevel
from results.models import Term
from core.models import TenantManager
from decimal import Decimal
from django.db import transaction
import uuid


class FeeStructure(models.Model):
    """Define what fees are charged for a class level in a term or month"""
    CURRENCY_CHOICES = [('USD', 'USD'), ('ZWL', 'ZWL')]
    BILLING_CYCLE_CHOICES = [
        ('termly', 'Termly'),
        ('monthly', 'Monthly'),
    ]
    MONTH_CHOICES = [
        (1, 'January'), (2, 'February'), (3, 'March'),
        (4, 'April'), (5, 'May'), (6, 'June'),
        (7, 'July'), (8, 'August'), (9, 'September'),
        (10, 'October'), (11, 'November'), (12, 'December'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='fee_structures')
    name = models.CharField(max_length=100)  # e.g. "Tuition Fee", "Dev Levy"
    class_level = models.ForeignKey(ClassLevel, on_delete=models.SET_NULL, null=True, blank=True)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='fee_structures')
    billing_cycle = models.CharField(max_length=10, choices=BILLING_CYCLE_CHOICES, default='termly')
    term = models.ForeignKey(Term, on_delete=models.SET_NULL, null=True, blank=True)
    month = models.IntegerField(choices=MONTH_CHOICES, null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='USD')
    is_mandatory = models.BooleanField(default=True)
    due_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['academic_year', 'name']

    def __str__(self):
        return f"{self.name} - {self.school.name} ({self.currency} {self.amount})"


class FeeInvoice(models.Model):
    """Invoice issued to a student for fees"""
    STATUS_CHOICES = [
        ('unpaid', 'Unpaid'),
        ('partial', 'Partially Paid'),
        ('paid', 'Paid'),
        ('overdue', 'Overdue'),
        ('waived', 'Waived'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='fee_invoices')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='fee_invoices')
    fee_structure = models.ForeignKey(FeeStructure, on_delete=models.SET_NULL, null=True)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.SET_NULL, null=True, blank=True, related_name='fee_invoices')
    term = models.ForeignKey(Term, on_delete=models.SET_NULL, null=True, blank=True, related_name='fee_invoices', db_index=True)
    billing_month = models.IntegerField(choices=FeeStructure.MONTH_CHOICES, null=True, blank=True, db_index=True)
    billing_year = models.IntegerField(null=True, blank=True, db_index=True)
    billing_period_start = models.DateField(null=True, blank=True, db_index=True)
    invoice_number = models.CharField(max_length=50, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    tax_rate = models.ForeignKey('finance.TaxRate', null=True, blank=True, on_delete=models.PROTECT, related_name='fee_invoices')
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    currency = models.CharField(max_length=3, default='USD')
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='unpaid')
    due_date = models.DateField(null=True, blank=True)
    issued_date = models.DateField(default=timezone.now)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(SchoolUser, on_delete=models.SET_NULL, null=True, related_name='created_invoices')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    replaced_invoice = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='replacements')
    is_void = models.BooleanField(default=False, db_index=True)
    void_reason = models.TextField(blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(SchoolUser, on_delete=models.SET_NULL, null=True, blank=True, related_name='voided_invoices')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-issued_date']

    def __str__(self):
        return f"INV-{self.invoice_number} - {self.student}"

    @property
    def billing_period_label(self):
        if self.billing_month and self.billing_year:
            from datetime import date
            return date(self.billing_year, self.billing_month, 1).strftime('%B %Y')
        if self.term:
            return self.term.name
        return self.issued_date.strftime('%B %Y') if self.issued_date else 'Unassigned'

    def set_default_billing_period(self):
        from calendar import monthrange
        from datetime import date

        if not self.billing_month:
            self.billing_month = self.issued_date.month if self.issued_date else timezone.now().date().month
        if not self.billing_year:
            self.billing_year = self.issued_date.year if self.issued_date else timezone.now().date().year

        if self.billing_month and self.billing_year:
            self.billing_period_start = date(self.billing_year, self.billing_month, 1)
            last_day = monthrange(self.billing_year, self.billing_month)[1]
            self.billing_period_end = date(self.billing_year, self.billing_month, last_day)

        if self.fee_structure_id:
            if not self.academic_year_id:
                self.academic_year = self.fee_structure.academic_year
            if not self.term_id and self.fee_structure.term_id:
                self.term = self.fee_structure.term

        if not self.academic_year_id and self.school_id and self.billing_period_start:
            self.academic_year = AcademicYear.objects.filter(
                school=self.school,
                start_date__lte=self.billing_period_start,
                end_date__gte=self.billing_period_start,
            ).first()

        if not self.term_id and self.academic_year_id and self.billing_period_start:
            self.term = Term.objects.filter(
                academic_year=self.academic_year,
                start_date__lte=self.billing_period_start,
                end_date__gte=self.billing_period_start,
            ).first()

    @property
    def net_amount(self):
        return max(self.amount - (self.tax_amount or Decimal("0.00")), Decimal("0.00"))

    def _apply_tax(self):
        if not self.tax_rate_id and self.school_id and self._state.adding and not getattr(self, "tax_declined", False):
            config = getattr(self.school, "tax_configuration", None)
            if config and config.is_registered and config.default_sales_tax_id and config.default_sales_tax.is_active:
                self.tax_rate = config.default_sales_tax
        if not self.tax_rate_id:
            self.tax_amount = Decimal("0.00")
            return
        config = getattr(self.school, "tax_configuration", None)
        if config and config.basis != "accrual":
            raise ValidationError("Automated fee tax posting currently requires the accrual tax basis.")
        if self.tax_rate.school_id != self.school_id:
            raise ValidationError("The selected tax treatment must belong to this school.")
        if self._state.adding and not self.tax_rate.is_active:
            raise ValidationError("Choose an active sales tax treatment.")
        if self.tax_rate.treatment == "withholding":
            raise ValidationError("Withholding tax is not supported on fee invoices. Select a standard, zero-rated or exempt sales treatment.")
        rate = self.tax_rate.rate or Decimal("0")
        if rate > 0 and (not self.tax_rate.output_tax_account_id or self.tax_rate.output_tax_account.school_id != self.school_id or self.tax_rate.output_tax_account.account_type != "liability"):
            raise ValidationError("The selected sales tax treatment needs a liability control account from this school.")
        if rate < 0 or rate > 100:
            raise ValidationError("The selected tax rate is invalid.")
        denominator = Decimal("100") + rate
        self.tax_amount = (
            (self.amount * rate / denominator).quantize(Decimal("0.01"))
            if rate and denominator else Decimal("0.00")
        )

    def update_balance(self):
        """Recalculate amount_paid and balance from payments (use applied_amount)."""
        total_paid = self.payments.filter(status='confirmed').aggregate(
            t=models.Sum('applied_amount')
        )['t'] or Decimal('0')
        self.amount_paid = total_paid
        self.balance = max(self.amount - self.amount_paid, Decimal('0'))
        if self.is_void:
            self.status = 'waived'
        elif self.amount_paid >= self.amount:
            self.status = 'paid'
        elif self.amount_paid > 0:
            self.status = 'partial'
        elif self.due_date and self.due_date < timezone.now().date():
            self.status = 'overdue'
        else:
            self.status = 'unpaid'
        self.save(update_fields=['amount_paid', 'balance', 'status'])

    def save(self, *args, **kwargs):
        adding = self._state.adding
        previous = None
        if self.pk and not adding:
            previous = FeeInvoice.objects.filter(pk=self.pk).values(
                "amount", "tax_amount", "tax_rate_id", "currency", "is_void"
            ).first()
        self.set_default_billing_period()
        self._apply_tax()
        self.balance = self.amount - self.amount_paid
        if self.is_void:
            self.status = 'waived'
        elif self.amount_paid >= self.amount:
            self.status = 'paid'
        elif self.amount_paid > 0:
            self.status = 'partial'
        elif self.due_date and self.due_date < timezone.now().date():
            self.status = 'overdue'
        else:
            self.status = 'unpaid'
        with transaction.atomic():
            super().save(*args, **kwargs)
            from finance.services import sync_fee_invoice_to_ledger
            if adding:
                if not self.is_void:
                    sync_fee_invoice_to_ledger(invoice=self, actor=self.created_by)
            elif previous and not previous["is_void"] and self.is_void:
                sync_fee_invoice_to_ledger(invoice=self, actor=self.voided_by, reverse_only=True, reason=self.void_reason or "Invoice voided")
            elif previous and not self.is_void and any(
                previous[field] != getattr(self, field)
                for field in ("amount", "tax_amount", "tax_rate_id", "currency")
            ):
                sync_fee_invoice_to_ledger(invoice=self, actor=self.created_by, replace=True)

    def apply_student_credit(self):
        """Apply available student credit to this invoice (creates fee payment entries if needed)."""
        try:
            sc = StudentCredit.objects.filter(student=self.student, school=self.school).first()
            if self.is_void or not sc or sc.balance <= Decimal('0'):
                return
            # Credit comes from overpayments and carries no currency of its own,
            # so never settle an invoice with credit earned in another currency.
            if FeePayment.objects.filter(
                invoice__student=self.student, invoice__school=self.school, status='confirmed',
                amount__gt=models.F('applied_amount'),
            ).exclude(currency=self.currency).exists():
                return
            to_apply = min(sc.balance, self.balance)
            if to_apply <= Decimal('0'):
                return
            # Create a payment using credit
            with transaction.atomic():
                FeePayment.objects.create(
                    invoice=self,
                    amount=to_apply,
                    currency=self.currency,
                    method='other',
                    status='confirmed',
                    reference=FeePayment.CREDIT_REFERENCE,
                    received_by=None,
                )
                # reduce credit balance
                sc.balance = sc.balance - to_apply
                sc.save(update_fields=['balance'])
                # FeePayment.save() updated the stored totals; show them here too.
                self.refresh_from_db(fields=['amount_paid', 'balance', 'status'])
        except Exception:
            return

    def generate_invoice_number(self):
        import random, string
        return ''.join(random.choices(string.digits, k=8))

    def void_and_replace(self, user, reason='', *, replace=True, amount=None, due_date=None):
        """Mark this invoice as void and create a replacement invoice linked to it.

        ``amount`` and ``due_date`` correct the replacement. With ``replace=False``
        the invoice is only voided. Returns the new invoice, or None.
        """
        from django.utils import timezone as dj_tz
        # create activity record after operation
        from notifications.models import Activity
        if len((reason or "").strip()) < 5:
            raise ValidationError("Enter a reason of at least 5 characters before voiding an invoice.")
        if replace and amount is not None and Decimal(amount) <= 0:
            raise ValidationError("The corrected amount must be greater than zero.")
        with transaction.atomic():
            invoice = FeeInvoice.objects.select_for_update().get(pk=self.pk)
            if invoice.is_void:
                raise ValidationError("This invoice has already been voided.")
            if invoice.payments.filter(status__in=("confirmed", "pending")).exists():
                raise ValidationError(
                    "This invoice has recorded or pending payments. Reverse or resolve those payments before voiding it."
                )
            self = invoice
            # mark original as void
            self.is_void = True
            self.void_reason = reason or ''
            self.voided_at = dj_tz.now()
            self.voided_by = user
            # preserve status but mark as waived for clarity
            self.status = 'waived'
            self.save(update_fields=['is_void', 'void_reason', 'voided_at', 'voided_by', 'status'])

            if not replace:
                return None

            # create replacement invoice with the corrected details, a new number and unpaid state
            new_invoice = FeeInvoice.objects.create(
                school=self.school,
                student=self.student,
                fee_structure=self.fee_structure,
                academic_year=self.academic_year,
                term=self.term,
                billing_month=self.billing_month,
                billing_year=self.billing_year,
                billing_period_start=self.billing_period_start,
                invoice_number=str(uuid.uuid4().int)[:8],
                amount=Decimal(amount) if amount is not None else self.amount,
                tax_rate=self.tax_rate,
                currency=self.currency,
                amount_paid=Decimal('0'),
                status='unpaid',
                due_date=due_date or self.due_date,
                issued_date=timezone.now().date(),
                notes=f"Replacement for voided invoice {self.invoice_number}. Reason: {reason}\nOriginal notes: {self.notes}",
                created_by=user,
            )
            new_invoice.replaced_invoice = self
            new_invoice.save(update_fields=["replaced_invoice"])
            # Apply any available student credit to the replacement invoice
            try:
                new_invoice.apply_student_credit()
            except Exception:
                pass
            # create activity feed entry
            try:
                Activity.objects.create(
                    school=self.school,
                    actor=user,
                    verb='voided invoice',
                    target_type='invoice',
                    target_id=str(self.pk),
                    description=f"Voided invoice {self.invoice_number} by {user.user.get_full_name() if user and getattr(user,'user',None) else user}. Reason: {reason}",
                )
                Activity.objects.create(
                    school=self.school,
                    actor=user,
                    verb='created replacement invoice',
                    target_type='invoice',
                    target_id=str(new_invoice.pk),
                    description=f"Replacement invoice {new_invoice.invoice_number} created for voided {self.invoice_number}",
                )
            except Exception:
                pass
            return new_invoice


class StudentCredit(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='student_credits')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='credits')
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ('school', 'student')

    def __str__(self):
        return f"Credit {self.balance} for {self.student}"


class FeePayment(models.Model):
    """Record of a payment made against an invoice"""
    CREDIT_REFERENCE = 'Applied student credit'

    METHOD_CHOICES = [
        ('cash', 'Cash'),
        ('paynow', 'Paynow'),
        ('ecocash', 'EcoCash'),
        ('onemoney', 'OneMoney'),
        ('bank_transfer', 'Bank Transfer'),
        ('zimswitch', 'Zimswitch'),
        ('other', 'Other'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('failed', 'Failed'),
        ('reversed', 'Reversed'),
    ]

    invoice = models.ForeignKey(FeeInvoice, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # amount that was applied to the invoice (remaining portion is treated as student credit)
    applied_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default='USD')
    method = models.CharField(max_length=20, choices=METHOD_CHOICES, default='cash')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='confirmed')
    reference = models.CharField(max_length=100, blank=True)
    paynow_poll_url = models.URLField(blank=True)
    payment_date = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)
    received_by = models.ForeignKey(SchoolUser, on_delete=models.SET_NULL, null=True, related_name='received_payments')
    reversed_by = models.ForeignKey(
        SchoolUser, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="reversed_fee_payments",
    )
    reversal_reason = models.TextField(blank=True)
    reversed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-payment_date']

    def __str__(self):
        return f"Payment {self.amount} for {self.invoice.invoice_number}"

    @property
    def is_credit_application(self):
        """True when this settles an invoice from stored credit rather than new money."""
        return (self.reference or '').strip().lower() == self.CREDIT_REFERENCE.lower()

    def save(self, *args, **kwargs):
        """Save payment and reconcile pooled student credit without allowing negative balances."""
        with transaction.atomic():
            # Serialize payment allocation on this invoice and credit movements for this student.
            invoice = FeeInvoice.objects.select_for_update().get(pk=self.invoice_id)
            self.invoice = invoice
            Student.objects.select_for_update().get(pk=invoice.student_id)

            old = None
            if self.pk:
                old = FeePayment.objects.select_for_update().filter(pk=self.pk).first()

            if invoice.is_void:
                raise ValidationError("Payments cannot be recorded or changed against a voided invoice.")
            if self.amount is None or Decimal(self.amount) <= 0:
                raise ValidationError("Payment amount must be greater than zero.")
            if (self.currency or "").upper() != (invoice.currency or "").upper():
                raise ValidationError("Payment currency must match the invoice currency.")
            self.currency = (invoice.currency or "").upper()
            if old and old.invoice_id != invoice.pk:
                raise ValidationError("A recorded payment cannot be moved to another invoice. Reverse it and record a new payment instead.")
            if old and old.status == "reversed":
                raise ValidationError("Reversed fee payments are immutable and cannot be changed.")
            if not old and self.status == "reversed":
                raise ValidationError("A payment cannot be created directly in the reversed state. Record and then reverse it.")

            previous_applied = old.applied_amount or Decimal('0') if old else Decimal('0')
            previous_amount = old.amount or Decimal('0') if old else Decimal('0')
            previous_status = old.status if old else None
            previous_ledger_state = {
                "amount": old.amount,
                "method": old.method,
                "status": old.status,
                "payment_date": old.payment_date,
                "applied_amount": old.applied_amount,
                "reference": old.reference,
            } if old else None

            if self.status == 'confirmed':
                others_sum = invoice.payments.filter(status='confirmed').exclude(pk=self.pk).aggregate(
                    t=models.Sum('applied_amount')
                )['t'] or Decimal('0')
                available = max(invoice.amount - others_sum, Decimal('0'))
                self.applied_amount = min(Decimal(self.amount), available)
            else:
                self.applied_amount = Decimal('0')

            prev_over = (
                max(previous_amount - previous_applied, Decimal('0'))
                if previous_status == 'confirmed' else Decimal('0')
            )
            new_over = (
                max(Decimal(self.amount) - self.applied_amount, Decimal('0'))
                if self.status == 'confirmed' else Decimal('0')
            )
            delta_over = new_over - prev_over
            if previous_status == 'confirmed' and old.is_credit_application:
                if self.status == 'confirmed' and (
                    Decimal(self.amount) != previous_amount or not self.is_credit_application
                ):
                    raise ValidationError("Applied student credit cannot be edited. Reverse it instead.")
                if self.status != 'confirmed':
                    # The credit was spent on this invoice, so give it back.
                    delta_over += previous_amount

            # Check the credit movement before persisting the payment. If credit was
            # already spent on another invoice, reversal/reduction must be rejected.
            credit = None
            if delta_over:
                credit, _ = StudentCredit.objects.select_for_update().get_or_create(
                    school=invoice.school,
                    student=invoice.student,
                    defaults={'balance': Decimal('0')},
                )
                if delta_over < 0 and credit.balance < -delta_over:
                    raise ValidationError(
                        "This payment's overpayment credit has already been used. "
                        "Reconcile or refund the applied credit before reversing or reducing this payment."
                    )

            super().save(*args, **kwargs)

            from finance.services import sync_fee_payment_to_ledger
            sync_fee_payment_to_ledger(
                payment=self,
                actor=self.reversed_by if self.status == "reversed" else self.received_by,
                previous=previous_ledger_state,
                reason=self.reversal_reason or self.notes,
            )

            if delta_over:
                credit.balance += delta_over
                credit.save(update_fields=['balance'])

            invoice.update_balance()

    def delete(self, *args, **kwargs):
        """Prevent deletion of posted financial records; use reversal for confirmed payments."""
        with transaction.atomic():
            invoice = FeeInvoice.objects.select_for_update().get(pk=self.invoice_id)
            Student.objects.select_for_update().get(pk=invoice.student_id)
            payment = FeePayment.objects.select_for_update().get(pk=self.pk)
            if payment.status in ("confirmed", "reversed"):
                raise ValidationError("Confirmed or reversed fee payments cannot be deleted. Use the audited reversal workflow.")
            over = (
                max(payment.amount - (payment.applied_amount or Decimal('0')), Decimal('0'))
                if payment.status == 'confirmed' else Decimal('0')
            )
            if over:
                credit = StudentCredit.objects.select_for_update().filter(
                    school=invoice.school, student=invoice.student
                ).first()
                if not credit or credit.balance < over:
                    raise ValidationError(
                        "This payment's overpayment credit has already been used. "
                        "Reconcile or refund the applied credit before deleting this payment."
                    )
                credit.balance -= over
                credit.save(update_fields=['balance'])

            super().delete(*args, **kwargs)
            invoice.update_balance()


class ExpenseCategory(models.Model):
    """Categories for school expenses"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='expense_categories')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name_plural = "Expense Categories"

    def __str__(self):
        return f"{self.name} - {self.school.name}"


class Expense(models.Model):
    """Record of school spending"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='expenses')
    category = models.ForeignKey(ExpenseCategory, on_delete=models.SET_NULL, null=True, related_name='expenses')
    title = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='USD')
    date = models.DateField(default=timezone.now)
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(SchoolUser, on_delete=models.SET_NULL, null=True, related_name='recorded_expenses')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-date']

    def __str__(self):
        return f"{self.title} ({self.currency} {self.amount})"


class PaymentConfig(models.Model):
    """School payment gateway configuration"""
    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name='payment_config')
    # Paynow
    paynow_integration_id = models.CharField(max_length=100, blank=True)
    paynow_integration_key = models.CharField(max_length=200, blank=True)
    paynow_result_url = models.URLField(blank=True)
    paynow_return_url = models.URLField(blank=True)
    # EcoCash
    ecocash_merchant_code = models.CharField(max_length=100, blank=True)
    # General
    accept_cash = models.BooleanField(default=True)
    accept_paynow = models.BooleanField(default=False)
    accept_ecocash = models.BooleanField(default=False)
    accept_bank_transfer = models.BooleanField(default=False)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account_number = models.CharField(max_length=50, blank=True)
    bank_branch = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Automatic invoice generation settings
    auto_generate_invoices = models.BooleanField(default=False, help_text='If enabled, the system will auto-generate monthly invoices on the configured day')
    invoice_generation_day = models.IntegerField(default=1, help_text='Day of month to generate invoices (1-28 recommended)')

    objects = TenantManager()
    all_objects = models.Manager()

    def __str__(self):
        return f"Payment config for {self.school.name}"