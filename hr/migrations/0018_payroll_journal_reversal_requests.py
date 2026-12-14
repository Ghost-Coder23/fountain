from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0009_supplier_bill_tax_fields"),
        ("hr", "0017_salary_adjustment_approval"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PayrollJournalReversalRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reason", models.TextField()),
                ("status", models.CharField(
                    choices=[("pending", "Pending approval"), ("approved", "Approved and reversed"), ("rejected", "Rejected")],
                    db_index=True, default="pending", max_length=12,
                )),
                ("requested_at", models.DateTimeField(auto_now_add=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decision_note", models.TextField(blank=True)),
                ("decided_by", models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="decided_payroll_journal_reversals", to=settings.AUTH_USER_MODEL,
                )),
                ("journal_entry", models.OneToOneField(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="payroll_reversal_request", to="finance.journalentry",
                )),
                ("payroll_run", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="journal_reversal_requests", to="hr.payrollrun",
                )),
                ("requested_by", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name="requested_payroll_journal_reversals", to=settings.AUTH_USER_MODEL,
                )),
                ("reversal_entry", models.OneToOneField(
                    blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                    related_name="payroll_reversal_origin", to="finance.journalentry",
                )),
            ],
            options={"ordering": ("-requested_at", "-id")},
        ),
    ]
