from django.db import migrations, models


CURRENCY_CHOICES = [
    ("USD", "US Dollar"),
    ("ZWG", "Zimbabwe Gold (ZWG)"),
]


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0018_payroll_journal_reversal_requests"),
    ]

    operations = [
        migrations.AlterField(
            model_name="employeeloan",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="employeeloanrepayment",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="employeepayitem",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="employmentcontract",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, default="USD", max_length=3),
        ),
        migrations.AlterField(
            model_name="payrollexchangerate",
            name="base_currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="payrollexchangerate",
            name="quote_currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="payrollline",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="payrollpayment",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="payrollpaymentbatch",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="salaryadjustmentrequest",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, max_length=3),
        ),
        migrations.AlterField(
            model_name="salarystructureline",
            name="currency",
            field=models.CharField(choices=CURRENCY_CHOICES, default="USD", max_length=3),
        ),
        migrations.AlterField(
            model_name="statutoryruleitem",
            name="currency",
            field=models.CharField(
                choices=[("USD", "USD"), ("ZWG", "ZWG"), ("BOTH", "Both")],
                default="USD",
                max_length=8,
            ),
        ),
        migrations.AlterField(
            model_name="statutoryruleset",
            name="currency_scope",
            field=models.CharField(
                choices=[
                    ("USD", "USD"),
                    ("ZWG", "ZWG"),
                    ("BOTH", "Both"),
                    ("ANY", "Not currency-specific"),
                ],
                default="ANY",
                max_length=8,
            ),
        ),
    ]
