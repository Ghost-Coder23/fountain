import django.db.models.deletion
import django.utils.timezone
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finance", "0003_bank_reconciliation")]
    operations = [
        migrations.CreateModel(name="Supplier", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=180)), ("contact_person", models.CharField(blank=True, max_length=140)),
            ("email", models.EmailField(blank=True, max_length=254)), ("phone", models.CharField(blank=True, max_length=40)),
            ("tax_number", models.CharField(blank=True, max_length=60)), ("address", models.TextField(blank=True)),
            ("is_active", models.BooleanField(default=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="finance_suppliers", to="schools.school")),
        ], options={"ordering": ("name",)}),
        migrations.CreateModel(name="SupplierBill", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("bill_number", models.CharField(max_length=80)), ("issue_date", models.DateField(default=django.utils.timezone.localdate)),
            ("due_date", models.DateField(blank=True, null=True)), ("currency", models.CharField(default="USD", max_length=3)),
            ("description", models.CharField(max_length=240)), ("amount", models.DecimalField(decimal_places=2, max_digits=16)),
            ("paid_amount", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=16)),
            ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted"), ("partial", "Partially paid"), ("paid", "Paid"), ("reversed", "Reversed")], db_index=True, default="draft", max_length=12)),
            ("posted_at", models.DateTimeField(blank=True, null=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
            ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_supplier_bills", to="schools.schooluser")),
            ("expense_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_bills", to="finance.account")),
            ("journal_entry", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="supplier_bills", to="finance.journalentry")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="supplier_bills", to="schools.school")),
            ("supplier", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bills", to="finance.supplier")),
        ], options={"ordering": ("-issue_date", "-id")}),
        migrations.CreateModel(name="SupplierPayment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("amount", models.DecimalField(decimal_places=2, max_digits=16)), ("payment_date", models.DateField(default=django.utils.timezone.localdate)),
            ("reference", models.CharField(blank=True, max_length=100)),
            ("status", models.CharField(choices=[("confirmed", "Confirmed"), ("reversed", "Reversed")], default="confirmed", max_length=12)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("bill", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="finance.supplierbill")),
            ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="supplier_payments", to="schools.schooluser")),
            ("journal_entry", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payments", to="finance.journalentry")),
            ("payment_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payments", to="finance.account")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="supplier_payments", to="schools.school")),
        ], options={"ordering": ("-payment_date", "-id")}),
        migrations.AddConstraint(model_name="supplier", constraint=models.UniqueConstraint(fields=("school", "name"), name="finance_unique_supplier_name")),
        migrations.AddConstraint(model_name="supplierbill", constraint=models.UniqueConstraint(fields=("school", "supplier", "bill_number"), name="finance_unique_supplier_bill_number")),
    ]
