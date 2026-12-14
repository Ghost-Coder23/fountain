import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0015_payroll_work_calendar")]

    operations = [
        migrations.AddField(
            model_name="statutoryruleset",
            name="remittance_frequency",
            field=models.CharField(
                choices=[("monthly", "Monthly"), ("quarterly", "Quarterly"), ("annual", "Annual"), ("manual", "Manual / ad hoc")],
                default="monthly", max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="statutoryruleset",
            name="remittance_due_day",
            field=models.PositiveSmallIntegerField(
                blank=True, null=True,
                validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(31)],
            ),
        ),
        migrations.AddField(
            model_name="statutoryruleset",
            name="remittance_month_offset",
            field=models.PositiveSmallIntegerField(default=1, validators=[django.core.validators.MaxValueValidator(12)]),
        ),
    ]
