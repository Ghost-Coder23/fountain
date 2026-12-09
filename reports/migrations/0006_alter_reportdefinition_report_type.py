from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("reports", "0005_report_definition_layout"),
    ]

    operations = [
        migrations.AlterField(
            model_name="reportdefinition",
            name="report_type",
            field=models.CharField(
                choices=[
                    ("students", "Student Register"),
                    ("attendance", "Attendance Register"),
                    ("fee_invoices", "Fee Invoice Register"),
                    ("results", "Academic Results Register"),
                    ("fee_payments", "Fee Payments Register"),
                ],
                max_length=30,
            ),
        ),
    ]
