from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("reports", "0006_alter_reportdefinition_report_type"),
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
                    ("transport_allocations", "Transport Allocation Register"),
                    ("hostel_residents", "Hostel Resident Register"),
                    ("inventory_assets", "Inventory & Assets Register"),
                ],
                max_length=30,
            ),
        ),
    ]
