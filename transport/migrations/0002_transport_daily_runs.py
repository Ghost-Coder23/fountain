import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("transport", "0001_initial"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TransportRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("service_date", models.DateField()),
                ("direction", models.CharField(choices=[("pickup", "Morning pickup"), ("dropoff", "Afternoon drop-off")], max_length=12)),
                ("status", models.CharField(choices=[("planned", "Planned"), ("in_progress", "In progress"), ("completed", "Completed"), ("cancelled", "Cancelled")], default="planned", max_length=16)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("odometer_start", models.PositiveIntegerField(blank=True, null=True)),
                ("odometer_end", models.PositiveIntegerField(blank=True, null=True)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transport_runs", to="schools.campus")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_transport_runs", to=settings.AUTH_USER_MODEL)),
                ("route", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="runs", to="transport.transportroute")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transport_runs", to="schools.school")),
            ],
            options={"ordering": ("-service_date", "direction", "route__name")},
        ),
        migrations.AddConstraint(
            model_name="transportrun",
            constraint=models.UniqueConstraint(fields=("route", "service_date", "direction"), name="unique_transport_run_per_route_day_direction"),
        ),
        migrations.CreateModel(
            name="TransportRunAttendance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("pending", "Not marked"), ("picked_up", "Picked up"), ("dropped_off", "Dropped off"), ("absent", "Absent")], default="pending", max_length=16)),
                ("notes", models.CharField(blank=True, max_length=240)),
                ("marked_at", models.DateTimeField(auto_now=True)),
                ("allocation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="run_attendance", to="transport.studenttransportallocation")),
                ("marked_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attendance", to="transport.transportrun")),
            ],
            options={"ordering": ("allocation__student__admission_number",)},
        ),
        migrations.AddConstraint(
            model_name="transportrunattendance",
            constraint=models.UniqueConstraint(fields=("run", "allocation"), name="unique_transport_run_student_attendance"),
        ),
    ]
