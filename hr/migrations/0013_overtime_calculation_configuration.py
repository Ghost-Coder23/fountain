import django.core.validators
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0012_other_deduction_payable_mapping")]

    operations = [
        migrations.AddField(
            model_name="payrollperiod",
            name="standard_hours_per_day",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=5, null=True,
                validators=[django.core.validators.MinValueValidator(Decimal("0.01"))],
                help_text="Configured normal hours per working day, required when approved overtime is paid.",
            ),
        ),
        migrations.AddField(
            model_name="overtimerequest",
            name="overtime_type",
            field=models.CharField(
                choices=[("weekday", "Weekday"), ("weekend", "Weekend"), ("public_holiday", "Public holiday")],
                default="weekday", max_length=16,
            ),
        ),
    ]
