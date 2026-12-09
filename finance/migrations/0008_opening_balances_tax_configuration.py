# Opening balance batches and school tax configuration.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0007_period_closing_currency"),
        ("schools", "0009_schooluser_central_bursar"),
    ]

    operations = [
        migrations.CreateModel(
            name="OpeningBalanceBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("currency", models.CharField(max_length=3)),
                ("opening_date", models.DateField()),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="opening_balance_batches", to="schools.schooluser")),
                ("journal_entry", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="opening_balance_batch", to="finance.journalentry")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="opening_balance_batches", to="schools.school")),
            ],
            options={"ordering": ("-opening_date", "-id")},
        ),
        migrations.AddConstraint(
            model_name="openingbalancebatch",
            constraint=models.UniqueConstraint(fields=("school", "currency", "opening_date"), name="finance_unique_opening_batch"),
        ),
        migrations.CreateModel(
            name="TaxRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100)),
                ("code", models.CharField(max_length=20)),
                ("rate", models.DecimalField(decimal_places=4, max_digits=7)),
                ("treatment", models.CharField(choices=[("standard", "Standard"), ("zero", "Zero-rated"), ("exempt", "Exempt"), ("withholding", "Withholding")], default="standard", max_length=16)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("output_tax_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="output_tax_rates", to="finance.account")),
                ("input_tax_account", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="input_tax_rates", to="finance.account")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="tax_rates", to="schools.school")),
            ],
            options={"ordering": ("name",)},
        ),
        migrations.AddConstraint(
            model_name="taxrate",
            constraint=models.UniqueConstraint(fields=("school", "code"), name="finance_unique_tax_rate_code"),
        ),
        migrations.CreateModel(
            name="TaxConfiguration",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_registered", models.BooleanField(default=False)),
                ("tax_number", models.CharField(blank=True, max_length=60)),
                ("basis", models.CharField(choices=[("accrual", "Accrual"), ("cash", "Cash")], default="accrual", max_length=12)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("default_sales_tax", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="default_for_sales_schools", to="finance.taxrate")),
                ("default_purchase_tax", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="default_for_purchase_schools", to="finance.taxrate")),
                ("school", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="tax_configuration", to="schools.school")),
            ],
        ),
    ]
