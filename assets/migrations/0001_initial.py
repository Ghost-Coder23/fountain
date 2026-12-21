import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="Asset",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("asset_tag", models.CharField(max_length=60)),
                ("name", models.CharField(max_length=180)),
                ("category", models.CharField(max_length=100)),
                ("description", models.TextField(blank=True)),
                ("serial_number", models.CharField(blank=True, max_length=120)),
                ("location", models.CharField(blank=True, max_length=180)),
                ("purchase_date", models.DateField(blank=True, null=True)),
                ("purchase_cost", models.DecimalField(decimal_places=2, default=0, max_digits=14, validators=[django.core.validators.MinValueValidator(0)])),
                ("currency", models.CharField(default="USD", max_length=8)),
                ("warranty_expires_on", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("active", "In service"), ("maintenance", "Under maintenance"), ("retired", "Retired"), ("disposed", "Disposed")], default="active", max_length=16)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assigned_school_assets", to=settings.AUTH_USER_MODEL)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="managed_assets", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="managed_assets", to="schools.school")),
            ],
            options={"ordering": ("campus__name", "category", "name")},
        ),
        migrations.AddConstraint(
            model_name="asset",
            constraint=models.UniqueConstraint(fields=("school", "asset_tag"), name="unique_school_asset_tag"),
        ),
        migrations.AddIndex(
            model_name="asset",
            index=models.Index(fields=["school", "campus", "status"], name="asset_school_campus_status_idx"),
        ),
        migrations.CreateModel(
            name="MaintenanceWorkOrder",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=180)),
                ("description", models.TextField()),
                ("priority", models.CharField(choices=[("low", "Low"), ("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")], default="normal", max_length=10)),
                ("status", models.CharField(choices=[("requested", "Requested"), ("approved", "Approved"), ("scheduled", "Scheduled"), ("in_progress", "In progress"), ("completed", "Completed"), ("cancelled", "Cancelled")], default="requested", max_length=16)),
                ("scheduled_for", models.DateField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("cost", models.DecimalField(decimal_places=2, default=0, max_digits=14, validators=[django.core.validators.MinValueValidator(0)])),
                ("currency", models.CharField(default="USD", max_length=8)),
                ("resolution_notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("asset", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="work_orders", to="assets.asset")),
                ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assigned_maintenance_orders", to=settings.AUTH_USER_MODEL)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="maintenance_work_orders", to="schools.campus")),
                ("requested_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="maintenance_requests", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="maintenance_work_orders", to="schools.school")),
            ],
            options={"ordering": ("-created_at",)},
        ),
        migrations.AddIndex(
            model_name="maintenanceworkorder",
            index=models.Index(fields=["school", "campus", "status"], name="maint_school_campus_status_idx"),
        ),
    ]
