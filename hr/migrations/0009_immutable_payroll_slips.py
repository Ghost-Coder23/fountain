import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0008_employee_tax_credit_eligibility")]

    operations = [
        migrations.CreateModel(
            name="PayrollSlip",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("lines_snapshot", models.JSONField(default=list)),
                ("totals_snapshot", models.JSONField(default=dict)),
                ("generated_at", models.DateTimeField(auto_now_add=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payslips", to="hr.employee")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payslips", to="hr.payrollrun")),
            ],
            options={"ordering": ("employee__last_name", "employee__first_name")},
        ),
        migrations.AddConstraint(
            model_name="payrollslip",
            constraint=models.UniqueConstraint(fields=("run", "employee"), name="hr_unique_payslip_run_employee"),
        ),
    ]
