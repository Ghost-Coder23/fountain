import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finance", "0002_backfill_legacy_fee_records")]
    operations = [
        migrations.CreateModel(name="BankReconciliation", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("period_start", models.DateField()), ("period_end", models.DateField()),
            ("currency", models.CharField(default="USD", max_length=3)),
            ("opening_balance", models.DecimalField(decimal_places=2, max_digits=16)),
            ("statement_balance", models.DecimalField(decimal_places=2, max_digits=16)),
            ("notes", models.TextField(blank=True)),
            ("reconciled_at", models.DateTimeField(default=django.utils.timezone.now)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="reconciliations", to="finance.account")),
            ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_bank_reconciliations", to="schools.schooluser")),
            ("reconciled_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="completed_bank_reconciliations", to="schools.schooluser")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="bank_reconciliations", to="schools.school")),
        ], options={"ordering": ("-period_end", "-id")}),
        migrations.CreateModel(name="BankReconciliationItem", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("journal_line", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="bank_reconciliation", to="finance.journalline")),
            ("reconciliation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="finance.bankreconciliation")),
        ], options={"ordering": ("journal_line__entry__entry_date", "id")}),
    ]
