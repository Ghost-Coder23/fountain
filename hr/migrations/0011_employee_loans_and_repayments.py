import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0010_payroll_accounting_mapping"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EmployeeLoan",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reference", models.CharField(max_length=48)),
                ("description", models.CharField(max_length=180)),
                ("principal_amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("installment_amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("approved", "Approved"), ("settled", "Settled"), ("cancelled", "Cancelled")], db_index=True, default="draft", max_length=12)),
                ("approved_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="approved_hr_loans", to=settings.AUTH_USER_MODEL)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="created_hr_loans", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="loans", to="hr.employee")),
            ],
            options={"ordering": ("-created_at",)},
        ),
        migrations.CreateModel(
            name="EmployeeLoanRepayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("loan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="repayments", to="hr.employeeloan")),
                ("payroll_run", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="loan_repayments", to="hr.payrollrun")),
            ],
            options={"ordering": ("created_at",)},
        ),
        migrations.AddConstraint(
            model_name="employeeloan",
            constraint=models.UniqueConstraint(fields=("employee", "reference"), name="hr_unique_employee_loan_reference"),
        ),
        migrations.AddConstraint(
            model_name="employeeloan",
            constraint=models.CheckConstraint(condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")), name="hr_loan_valid_dates"),
        ),
        migrations.AddConstraint(
            model_name="employeeloanrepayment",
            constraint=models.UniqueConstraint(fields=("loan", "payroll_run"), name="hr_unique_loan_payroll_repayment"),
        ),
    ]
