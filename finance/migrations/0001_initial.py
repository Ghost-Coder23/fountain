import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("fees", "0006_feeinvoice_is_void_feeinvoice_replaced_invoice_and_more"),
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(name="Account", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("code", models.CharField(max_length=20)), ("name", models.CharField(max_length=140)),
            ("account_type", models.CharField(choices=[("asset", "Asset"), ("liability", "Liability"), ("equity", "Equity"), ("income", "Income"), ("expense", "Expense")], max_length=16)),
            ("description", models.TextField(blank=True)), ("is_control_account", models.BooleanField(default=False)),
            ("is_cash_account", models.BooleanField(default=False)), ("allow_reconciliation", models.BooleanField(default=False)),
            ("is_active", models.BooleanField(default=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="finance_accounts", to="schools.school")),
        ], options={"ordering": ("code",)}),
        migrations.CreateModel(name="Journal", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=100)), ("code", models.CharField(max_length=12)),
            ("journal_type", models.CharField(choices=[("general", "General"), ("cash", "Cash"), ("bank", "Bank"), ("sales", "Sales"), ("purchases", "Purchases")], default="general", max_length=16)),
            ("is_active", models.BooleanField(default=True)),
            ("default_credit_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="default_credit_journals", to="finance.account")),
            ("default_debit_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="default_debit_journals", to="finance.account")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="finance_journals", to="schools.school")),
        ], options={"ordering": ("code",)}),
        migrations.CreateModel(name="JournalEntry", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("entry_date", models.DateField(db_index=True, default=django.utils.timezone.localdate)),
            ("reference", models.CharField(blank=True, db_index=True, max_length=80)),
            ("description", models.CharField(max_length=240)), ("currency", models.CharField(default="USD", max_length=3)),
            ("source", models.CharField(db_index=True, default="manual", max_length=40)),
            ("source_object_id", models.CharField(blank=True, db_index=True, max_length=80)),
            ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted"), ("reversed", "Reversed")], db_index=True, default="draft", max_length=12)),
            ("posted_at", models.DateTimeField(blank=True, null=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
            ("campus", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="finance_entries", to="schools.campus")),
            ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="finance_entries", to="schools.schooluser")),
            ("journal", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entries", to="finance.journal")),
            ("reversed_entry", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reversal_entries", to="finance.journalentry")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="finance_entries", to="schools.school")),
        ], options={"ordering": ("-entry_date", "-id")}),
        migrations.CreateModel(name="JournalLine", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("description", models.CharField(blank=True, max_length=240)),
            ("debit", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
            ("credit", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
            ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="journal_lines", to="finance.account")),
            ("entry", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="finance.journalentry")),
        ], options={"ordering": ("id",)}),
        migrations.AddConstraint(model_name="account", constraint=models.UniqueConstraint(fields=("school", "code"), name="finance_unique_account_code")),
        migrations.AddConstraint(model_name="journal", constraint=models.UniqueConstraint(fields=("school", "code"), name="finance_unique_journal_code")),
        migrations.AddConstraint(model_name="journalentry", constraint=models.UniqueConstraint(condition=~models.Q(source_object_id=""), fields=("school", "source", "source_object_id"), name="finance_unique_source_entry")),
        migrations.AddConstraint(model_name="journalline", constraint=models.CheckConstraint(condition=models.Q(("debit__gte", 0), ("credit__gte", 0)), name="finance_journal_line_nonnegative")),
    ]
