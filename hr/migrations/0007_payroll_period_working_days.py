import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0006_staff_attendance_overtime_work_entries")]

    operations = [
        migrations.AddField(
            model_name="payrollperiod",
            name="scheduled_working_days",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Configured working-day divisor for this payroll period; set from the school's approved calendar.",
                max_digits=6,
                null=True,
                validators=[django.core.validators.MinValueValidator(Decimal("0.01"))],
            ),
        ),
    ]
