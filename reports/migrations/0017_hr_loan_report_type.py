from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("reports", "0016_hr_payroll_report_types")]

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
                    ("inventory_stocktakes", "Physical Stocktake Variance Register"),
                    ("library_copies", "Library Copy Register"),
                    ("library_loans", "Library Circulation Register"),
                    ("library_reservations", "Library Reservations Register"),
                    ("transport_runs", "Daily Transport Run Register"),
                    ("transport_maintenance", "Vehicle Maintenance Register"),
                    ("canteen_sales", "Canteen Sales Register"),
                    ("hostel_roll_calls", "Hostel Roll Call Register"),
                    ("hostel_leave_passes", "Hostel Leave Pass Register"),
                    ("hostel_visitors", "Hostel Visitor Register"),
                    ("hostel_inspections", "Hostel Inspection Register"),
                    ("lms_submissions", "LMS Assignment Submissions"),
                    ("lms_quiz_attempts", "LMS Quiz Attempts"),
                    ("discipline_cases", "Restricted Discipline Case Register"),
                    ("hr_employees", "Restricted HR Employee Register"),
                    ("hr_contracts", "Restricted HR Contract Register"),
                    ("hr_attendance", "Restricted Staff Attendance Register"),
                    ("hr_leave", "Restricted Staff Leave Register"),
                    ("hr_overtime", "Restricted Staff Overtime Register"),
                    ("hr_payroll", "Restricted Payroll Component Register"),
                    ("hr_loans", "Restricted Employee Loan & Advance Register"),
                ],
                max_length=30,
            ),
        ),
    ]
