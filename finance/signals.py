from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver
from django.core.exceptions import ValidationError
from fees.models import FeeInvoice, FeePayment
from .models import JournalEntry
from .services import ensure_finance_setup, post_entry, reverse_entry


@receiver(pre_save, sender=FeePayment)
def remember_payment_status(sender, instance, **kwargs):
    instance._finance_previous_status = None
    if instance.pk:
        instance._finance_previous_status = FeePayment.objects.filter(pk=instance.pk).values_list("status", flat=True).first()


@receiver(post_save, sender=FeeInvoice)
def sync_fee_invoice(sender, instance, created, **kwargs):
    existing = JournalEntry.objects.filter(school=instance.school, source="fee_invoice", source_object_id=str(instance.pk), status="posted").first()
    if created and not instance.is_void and existing is None:
        accounts = ensure_finance_setup(instance.school)
        journal = instance.school.finance_journals.get(code="GEN")
        post_entry(
            school=instance.school, journal=journal, description=f"Fee invoice {instance.invoice_number}",
            currency=instance.currency, reference=instance.invoice_number, source="fee_invoice",
            source_object_id=str(instance.pk), entry_date=instance.issued_date,
            lines=[{"account": accounts["1100"], "debit": instance.amount},
                   {"account": accounts["4000"], "credit": instance.amount}],
        )
    elif instance.is_void and existing is not None:
        reverse_entry(entry=existing, actor=instance.voided_by, reason=instance.void_reason or "Invoice voided")


@receiver(post_save, sender=FeePayment)
def sync_fee_payment(sender, instance, created, **kwargs):
    previous = getattr(instance, "_finance_previous_status", None)
    existing = JournalEntry.objects.filter(school=instance.invoice.school, source="fee_payment", source_object_id=str(instance.pk), status="posted").first()
    if instance.status == "confirmed" and existing is None:
        accounts = ensure_finance_setup(instance.invoice.school)
        journal_code = "CSH" if instance.method == "cash" else "BNK" if instance.method == "bank_transfer" else "GEN"
        journal = instance.invoice.school.finance_journals.get(code=journal_code)
        cash_code = "1000" if instance.method == "cash" else "1010" if instance.method == "bank_transfer" else "1020"
        applied = instance.applied_amount or 0
        overpayment = max(instance.amount - applied, 0)
        lines = [{"account": accounts[cash_code], "debit": instance.amount}]
        if applied:
            lines.append({"account": accounts["1100"], "credit": applied})
        if overpayment:
            lines.append({"account": accounts["2100"], "credit": overpayment})
        post_entry(
            school=instance.invoice.school, journal=journal,
            description=f"Fee payment for invoice {instance.invoice.invoice_number}",
            currency=instance.currency, reference=instance.reference or f"PAY-{instance.pk}",
            source="fee_payment", source_object_id=str(instance.pk),
            entry_date=instance.payment_date.date(), actor=instance.received_by,
            lines=lines,
        )
    elif instance.status == "reversed" and existing is not None:
        reverse_entry(entry=existing, actor=instance.received_by, reason=instance.notes or "Fee payment reversed")
