from django.db.models import Q
from django.db.models.signals import pre_save, post_save, pre_delete
from django.dispatch import receiver
from fees.models import FeeInvoice, FeePayment, Expense
from .models import JournalEntry
from .services import ensure_finance_setup, post_entry, reverse_entry


@receiver(pre_save, sender=FeePayment)
def remember_payment_state(sender, instance, **kwargs):
    instance._finance_previous_values = None
    if instance.pk:
        old = FeePayment.objects.filter(pk=instance.pk).values(
            "status", "amount", "currency", "method", "reference",
            "payment_date", "invoice_id", "applied_amount",
        ).first()
        instance._finance_previous_values = old
        if old and old["status"] == "confirmed" and instance.status not in ("confirmed", "reversed"):
            from django.core.exceptions import ValidationError
            raise ValidationError("A confirmed payment cannot be downgraded. Reverse it instead.")


@receiver(pre_save, sender=FeeInvoice)
def remember_fee_invoice_state(sender, instance, **kwargs):
    instance._finance_previous_values = None
    if instance.pk:
        instance._finance_previous_values = FeeInvoice.objects.filter(pk=instance.pk).values(
            "amount", "tax_amount", "currency", "tax_rate_id", "issued_date",
            "invoice_number", "school_id", "is_void",
        ).first()


@receiver(post_save, sender=FeeInvoice)
def sync_fee_invoice(sender, instance, created, **kwargs):
    invoice_entries = JournalEntry.objects.filter(
        school=instance.school, source="fee_invoice",
        source_object_id__in=[str(instance.pk)],
    )
    # Include versioned postings created after a prior amendment.
    invoice_entries = JournalEntry.objects.filter(
        school=instance.school, source="fee_invoice",
    ).filter(
        Q(source_object_id=str(instance.pk))
        | Q(source_object_id__startswith=f"{instance.pk}:v")
    ).order_by("-id")
    existing = invoice_entries.filter(status="posted").first()
    previous = getattr(instance, "_finance_previous_values", None)
    changed = bool(previous and any(
        str(previous.get(field)) != str(getattr(instance, field))
        for field in (
            "amount", "tax_amount", "currency", "tax_rate_id",
            "issued_date", "invoice_number", "school_id",
        )
    ))

    if instance.is_void:
        if existing is not None:
            reverse_entry(
                entry=existing, actor=instance.voided_by,
                reason=instance.void_reason or "Invoice voided",
            )
        return

    if changed and existing is not None:
        reverse_entry(
            entry=existing, actor=instance.created_by,
            reason="Fee invoice details amended; corrected posting follows.",
        )
        existing = None

    if existing is not None:
        return

    # Do not recreate a posting on unrelated invoice saves (e.g. balance refresh).
    # Only first creation or a financial amendment may create a new version.
    if not created and not changed and invoice_entries.exists():
        return

    accounts = ensure_finance_setup(instance.school)
    journal = instance.school.finance_journals.get(code="GEN")
    version_count = invoice_entries.count()
    source_object_id = (
        str(instance.pk) if version_count == 0
        else f"{instance.pk}:v{version_count}"
    )
    post_entry(
        school=instance.school, journal=journal,
        description=f"Fee invoice {instance.invoice_number}",
        currency=instance.currency, reference=instance.invoice_number,
        source="fee_invoice", source_object_id=source_object_id,
        entry_date=instance.issued_date, actor=instance.created_by,
        lines=[
            {"account": accounts["1100"], "debit": instance.amount},
            *([{"account": instance.tax_rate.output_tax_account, "credit": instance.tax_amount}]
              if instance.tax_amount and instance.tax_amount > 0 else []),
            {"account": accounts["4000"], "credit": instance.net_amount},
        ],
    )


@receiver(post_save, sender=FeePayment)
def sync_fee_payment(sender, instance, created, **kwargs):
    school = instance.invoice.school
    previous = getattr(instance, "_finance_previous_values", None)
    source_entries = JournalEntry.objects.filter(
        school=school, source="fee_payment",
    ).filter(
        Q(source_object_id=str(instance.pk))
        | Q(source_object_id__startswith=f"{instance.pk}:v")
    ).order_by("-id")
    existing = source_entries.filter(status="posted").first()

    changed = bool(previous and any(
        str(previous.get(field)) != str(getattr(instance, field))
        for field in ("amount", "currency", "method", "reference", "payment_date", "invoice_id", "applied_amount")
    ))

    if instance.status == "reversed":
        if existing is not None:
            reverse_entry(
                entry=existing, actor=instance.received_by,
                reason=instance.notes or "Fee payment reversed",
            )
        return

    if previous and previous.get("status") == "confirmed" and changed and existing:
        reverse_entry(
            entry=existing, actor=instance.received_by,
            reason="Confirmed payment details were amended; a corrected posting follows.",
        )
        existing = None

    if instance.status != "confirmed" or existing is not None:
        return

    accounts = ensure_finance_setup(school)
    journal_code = "CSH" if instance.method == "cash" else "BNK" if instance.method == "bank_transfer" else "GEN"
    journal = school.finance_journals.get(code=journal_code)
    cash_code = "1000" if instance.method == "cash" else "1010" if instance.method == "bank_transfer" else "1020"
    applied = instance.applied_amount or 0
    overpayment = max(instance.amount - applied, 0)
    lines = [{"account": accounts[cash_code], "debit": instance.amount}]
    if applied:
        lines.append({"account": accounts["1100"], "credit": applied})
    if overpayment:
        lines.append({"account": accounts["2100"], "credit": overpayment})

    version_count = source_entries.count()
    source_object_id = str(instance.pk) if version_count == 0 else f"{instance.pk}:v{version_count}"
    post_entry(
        school=school, journal=journal,
        description=f"Fee payment for invoice {instance.invoice.invoice_number}",
        currency=instance.currency, reference=instance.reference or f"PAY-{instance.pk}",
        source="fee_payment", source_object_id=source_object_id,
        entry_date=instance.payment_date.date(), actor=instance.received_by,
        lines=lines,
    )


@receiver(pre_delete, sender=FeePayment)
def protect_posted_fee_payment(sender, instance, **kwargs):
    if JournalEntry.objects.filter(school=instance.invoice.school, source="fee_payment").filter(
        Q(source_object_id=str(instance.pk)) | Q(source_object_id__startswith=f"{instance.pk}:v"),
        status__in=("posted", "reversed"),
    ).exists():
        from django.core.exceptions import ValidationError
        raise ValidationError("A payment represented in the accounting ledger cannot be deleted. Reverse it instead.")


@receiver(pre_delete, sender=FeeInvoice)
def protect_posted_fee_invoice(sender, instance, **kwargs):
    if JournalEntry.objects.filter(school=instance.school, source="fee_invoice", source_object_id=str(instance.pk)).exists():
        from django.core.exceptions import ValidationError
        raise ValidationError("An invoice represented in the accounting ledger cannot be deleted. Void it with a reason instead.")


@receiver(pre_save, sender=Expense)
def remember_expense_state(sender, instance, **kwargs):
    instance._finance_previous_values = None
    if instance.pk:
        instance._finance_previous_values = Expense.objects.filter(pk=instance.pk).values(
            "title", "amount", "currency", "date", "reference", "category_id", "school_id"
        ).first()


@receiver(post_save, sender=Expense)
def sync_legacy_expense(sender, instance, created, **kwargs):
    school = instance.school
    previous = getattr(instance, "_finance_previous_values", None)
    source_entries = JournalEntry.objects.filter(
        school=school, source="legacy_expense"
    ).filter(
        Q(source_object_id=str(instance.pk))
        | Q(source_object_id__startswith=f"{instance.pk}:v")
    ).order_by("-id")
    existing = source_entries.filter(status="posted").first()
    changed = bool(previous and any(
        str(previous.get(field)) != str(getattr(instance, field))
        for field in ("title", "amount", "currency", "date", "reference", "category_id", "school_id")
    ))

    if previous and changed and existing:
        reverse_entry(
            entry=existing, actor=instance.recorded_by,
            reason="Legacy expense details amended; corrected posting follows.",
        )
        existing = None

    if existing is not None:
        return
    amount = instance.amount or 0
    if amount <= 0:
        return

    accounts = ensure_finance_setup(school)
    journal = school.finance_journals.get(code="CSH")
    version_count = source_entries.count()
    source_object_id = str(instance.pk) if version_count == 0 else f"{instance.pk}:v{version_count}"
    post_entry(
        school=school, journal=journal,
        description=f"Expense: {instance.title}"[:240],
        currency=instance.currency, reference=instance.reference or f"EXP-{instance.pk}",
        source="legacy_expense", source_object_id=source_object_id,
        entry_date=instance.date, actor=instance.recorded_by,
        lines=[
            {"account": accounts["5000"], "debit": amount},
            {"account": accounts["1000"], "credit": amount},
        ],
    )


@receiver(pre_delete, sender=Expense)
def protect_posted_legacy_expense(sender, instance, **kwargs):
    if JournalEntry.objects.filter(school=instance.school, source="legacy_expense").filter(
        Q(source_object_id=str(instance.pk))
        | Q(source_object_id__startswith=f"{instance.pk}:v"),
        status__in=("posted", "reversed"),
    ).exists():
        from django.core.exceptions import ValidationError
        raise ValidationError(
            "An expense represented in the accounting ledger cannot be deleted. Reverse or adjust it instead."
        )
