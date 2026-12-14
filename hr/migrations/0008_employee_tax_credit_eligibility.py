from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0007_payroll_period_working_days")]

    operations = [
        migrations.AddField(
            model_name="employeepayrollprofile",
            name="tax_credit_codes",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="Approved tax-credit rule codes for which this employee is eligible.",
            ),
        ),
    ]
