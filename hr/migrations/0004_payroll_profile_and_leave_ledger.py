import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0003_statutory_rule_currency_length"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="EmployeePayrollProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tax_identifier", models.CharField(blank=True, max_length=80)),
                ("nssa_number", models.CharField(blank=True, max_length=80)),
                ("apwcs_category", models.CharField(blank=True, max_length=80)),
                ("union_name", models.CharField(blank=True, max_length=120)),
                ("union_member", models.BooleanField(default=False)),
                ("union_stop_order_authorised", models.BooleanField(default=False)),
                ("bank_name", models.CharField(blank=True, max_length=120)),
                ("bank_branch", models.CharField(blank=True, max_length=120)),
                ("account_name", models.CharField(blank=True, max_length=160)),
                ("masked_account_reference", models.CharField(blank=True, help_text="Store only a masked account reference, never the full account number.", max_length=40)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("employee", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="payroll_profile", to="hr.employee")),
            ],
        ),
        migrations.CreateModel(
            name="LeaveType",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=24)),
                ("name", models.CharField(max_length=100)),
                ("paid", models.BooleanField(default=True)),
                ("requires_document", models.BooleanField(default=False)),
                ("annual_entitlement_days", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=7, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("active", models.BooleanField(default=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_leave_types", to="schools.school")),
            ],
            options={"ordering": ("name",)},
        ),
        migrations.CreateModel(
            name="LeaveRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("requested_days", models.DecimalField(decimal_places=2, max_digits=7, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("reason", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")], db_index=True, default="pending", max_length=12)),
                ("submitted_at", models.DateTimeField(auto_now_add=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_note", models.TextField(blank=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="leave_requests", to="hr.employee")),
                ("leave_type", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="requests", to="hr.leavetype")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reviewed_hr_leave_requests", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-submitted_at",)},
        ),
        migrations.CreateModel(
            name="LeaveBalanceEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("entry_date", models.DateField()),
                ("days", models.DecimalField(decimal_places=2, max_digits=8)),
                ("entry_type", models.CharField(choices=[("opening", "Opening balance"), ("accrual", "Accrual"), ("taken", "Leave taken"), ("adjustment", "Adjustment"), ("reversal", "Reversal")], max_length=16)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("note", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="created_hr_leave_entries", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="leave_ledger", to="hr.employee")),
                ("leave_type", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="ledger_entries", to="hr.leavetype")),
            ],
            options={"ordering": ("entry_date", "id")},
        ),
        migrations.AddConstraint(model_name="leavetype", constraint=models.UniqueConstraint(fields=("school", "code"), name="hr_unique_leave_type_code")),
        migrations.AddIndex(model_name="leavebalanceentry", index=models.Index(fields=["employee", "leave_type", "entry_date"], name="hr_leave_ledger_idx")),
    ]
