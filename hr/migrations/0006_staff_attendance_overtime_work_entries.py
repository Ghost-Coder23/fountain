import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0005_payroll_processing_and_payment"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("schools", "0011_school_roles_and_granular_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="StaffAttendance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("attendance_date", models.DateField()),
                ("status", models.CharField(choices=[("present", "Present"), ("absent", "Absent"), ("late", "Late"), ("excused", "Excused"), ("remote", "Remote")], default="present", max_length=12)),
                ("check_in", models.TimeField(blank=True, null=True)),
                ("check_out", models.TimeField(blank=True, null=True)),
                ("hours_worked", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("notes", models.CharField(blank=True, max_length=240)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("campus", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="staff_attendance", to="schools.campus")),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="attendance_entries", to="hr.employee")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="recorded_hr_attendance", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-attendance_date", "employee__last_name")},
        ),
        migrations.CreateModel(
            name="OvertimeRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("work_date", models.DateField()),
                ("hours", models.DecimalField(decimal_places=2, max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("reason", models.TextField()),
                ("status", models.CharField(choices=[("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")], default="pending", max_length=12)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_note", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="overtime_requests", to="hr.employee")),
                ("requested_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="requested_hr_overtime", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="reviewed_hr_overtime", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("-work_date",)},
        ),
        migrations.CreateModel(
            name="WorkEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("work_date", models.DateField()),
                ("source", models.CharField(choices=[("attendance", "Staff attendance"), ("overtime", "Approved overtime"), ("manual", "Approved manual entry"), ("leave", "Approved leave")], max_length=16)),
                ("regular_hours", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("overtime_hours", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("paid_days", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=6, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("approved", models.BooleanField(default=False)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="created_hr_work_entries", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="work_entries", to="hr.employee")),
            ],
            options={"ordering": ("work_date", "employee__employee_number")},
        ),
        migrations.AddConstraint(model_name="staffattendance", constraint=models.UniqueConstraint(fields=("employee", "attendance_date"), name="hr_unique_staff_attendance_day")),
        migrations.AddConstraint(model_name="workentry", constraint=models.UniqueConstraint(fields=("employee", "work_date", "source", "reference"), name="hr_unique_work_entry_source_ref")),
    ]
