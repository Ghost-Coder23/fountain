import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0004_payroll_profile_and_leave_ledger"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PayrollPeriod",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("payment_date", models.DateField()),
                ("status", models.CharField(choices=[("open", "Open"), ("processing", "Processing"), ("closed", "Closed")], db_index=True, default="open", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_payroll_periods", to="schools.school")),
            ],
            options={"ordering": ("-start_date",)},
        ),
        migrations.CreateModel(
            name="PayrollRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("run_number", models.CharField(max_length=48)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("calculated", "Calculated"), ("reviewed", "Reviewed"), ("approved", "Approved"), ("posted", "Posted"), ("paid", "Paid"), ("void", "Void")], db_index=True, default="draft", max_length=12)),
                ("calculation_version", models.CharField(default="academialink-prestatutory-v1", max_length=40)),
                ("calculated_at", models.DateTimeField(blank=True, null=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("approved_at", models.DateTimeField(blank=True, null=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("journal_reference", models.CharField(blank=True, max_length=80)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="approved_hr_payroll_runs", to=settings.AUTH_USER_MODEL)),
                ("calculated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="calculated_hr_payroll_runs", to=settings.AUTH_USER_MODEL)),
                ("period", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="runs", to="hr.payrollperiod")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reviewed_hr_payroll_runs", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_payroll_runs", to="schools.school")),
            ],
            options={"ordering": ("-created_at",)},
        ),
        migrations.CreateModel(
            name="PayrollLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("component_code", models.CharField(max_length=48)),
                ("component_label", models.CharField(max_length=160)),
                ("category", models.CharField(choices=[("earning", "Earning"), ("deduction", "Employee deduction"), ("employer", "Employer contribution")], max_length=12)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16)),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("taxable", models.BooleanField(default=True)),
                ("pensionable", models.BooleanField(default=False)),
                ("source", models.CharField(max_length=32)),
                ("source_reference", models.CharField(blank=True, max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payroll_lines", to="hr.employee")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="hr.payrollrun")),
            ],
            options={"ordering": ("employee__last_name", "employee__first_name", "category", "component_code")},
        ),
        migrations.CreateModel(
            name="PayrollPaymentBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("payment_method", models.CharField(choices=[("bank", "Bank transfer"), ("cash", "Cash"), ("mobile", "Mobile money"), ("other", "Other")], default="bank", max_length=20)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("ready", "Ready for payment"), ("exported", "Exported"), ("paid", "Paid"), ("cancelled", "Cancelled")], default="draft", max_length=12)),
                ("reference", models.CharField(blank=True, max_length=80)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="created_hr_payment_batches", to=settings.AUTH_USER_MODEL)),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payment_batches", to="hr.payrollrun")),
            ],
        ),
        migrations.CreateModel(
            name="PayrollPayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("paid", "Paid"), ("failed", "Failed"), ("reversed", "Reversed")], default="pending", max_length=12)),
                ("payment_reference", models.CharField(blank=True, max_length=100)),
                ("paid_at", models.DateTimeField(blank=True, null=True)),
                ("batch", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payments", to="hr.payrollpaymentbatch")),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payroll_payments", to="hr.employee")),
            ],
        ),
        migrations.AddConstraint(model_name="payrollperiod", constraint=models.UniqueConstraint(fields=("school", "name"), name="hr_unique_payroll_period_name")),
        migrations.AddConstraint(model_name="payrollperiod", constraint=models.CheckConstraint(condition=models.Q(("end_date__gte", models.F("start_date"))), name="hr_payroll_period_valid_dates")),
        migrations.AddConstraint(model_name="payrollperiod", constraint=models.CheckConstraint(condition=models.Q(("payment_date__gte", models.F("start_date"))), name="hr_payroll_payment_not_before_period")),
        migrations.AddConstraint(model_name="payrollrun", constraint=models.UniqueConstraint(fields=("school", "run_number"), name="hr_unique_payroll_run_number")),
        migrations.AddIndex(model_name="payrollline", index=models.Index(fields=["run", "employee", "currency"], name="hr_payroll_line_lookup_idx")),
        migrations.AddConstraint(model_name="payrollpaymentbatch", constraint=models.UniqueConstraint(fields=("run", "currency", "payment_method"), name="hr_unique_payroll_payment_batch")),
        migrations.AddConstraint(model_name="payrollpayment", constraint=models.UniqueConstraint(fields=("batch", "employee"), name="hr_unique_employee_payroll_payment")),
    ]
