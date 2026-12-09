from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("reports", "0008_add_hostel_and_transport_reports")]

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
                    ("transport_runs", "Daily Transport Run Register"),
                    ("hostel_roll_calls", "Hostel Roll Call Register"),
                    ("hostel_leave_passes", "Hostel Leave Pass Register"),
                    ("hostel_visitors", "Hostel Visitor Register"),
                    ("library_copies", "Library Copy Register"),
                    ("library_loans", "Library Circulation Register"),
                ],
                max_length=30,
            ),
        ),
    ]
