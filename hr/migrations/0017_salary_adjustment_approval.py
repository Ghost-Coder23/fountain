from django.conf import settings
from django.db import migrations, models
import django.core.validators
import django.db.models.deletion
from decimal import Decimal


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0016_statutory_remittance_schedule"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SalaryAdjustmentRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("is_recurring", models.BooleanField(default=True)),
                ("reason", models.TextField()),
                ("status", models.CharField(choices=[("pending", "Pending approval"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")], db_index=True, default="pending", max_length=12)),
                ("requested_at", models.DateTimeField(auto_now_add=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decision_note", models.TextField(blank=True)),
                ("component", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="adjustment_requests", to="hr.salarycomponent")),
                ("decided_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="decided_salary_adjustments", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="salary_adjustment_requests", to="hr.employee")),
                ("pay_item", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="adjustment_request", to="hr.employeepayitem")),
                ("requested_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="requested_salary_adjustments", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-requested_at", "-id")},
        ),
        migrations.AddIndex(
            model_name="salaryadjustmentrequest",
            index=models.Index(fields=["employee", "status", "effective_from"], name="hr_salary_adj_employee_idx"),
        ),
    ]
