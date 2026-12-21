import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("assets", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MaintenanceSchedule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=180)),
                ("description", models.TextField(blank=True)),
                ("frequency", models.CharField(choices=[("monthly", "Monthly"), ("quarterly", "Every 3 months"), ("semiannual", "Every 6 months"), ("annual", "Annually")], default="quarterly", max_length=16)),
                ("next_due_date", models.DateField()),
                ("last_generated_for", models.DateField(blank=True, null=True)),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("asset", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="maintenance_schedules", to="assets.asset")),
                ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assigned_maintenance_schedules", to=settings.AUTH_USER_MODEL)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="maintenance_schedules", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="maintenance_schedules", to="schools.school")),
            ],
            options={"ordering": ("next_due_date", "title")},
        ),
        migrations.AddIndex(
            model_name="maintenanceschedule",
            index=models.Index(fields=["school", "campus", "is_active", "next_due_date"], name="maint_sched_due_idx"),
        ),
    ]
