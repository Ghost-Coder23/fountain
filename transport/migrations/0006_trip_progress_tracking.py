from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("transport", "0005_route_stop_coordinates"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name="transportdriver", name="user",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="transport_driver_profiles", to=settings.AUTH_USER_MODEL)),
        migrations.CreateModel(name="TransportTrackingDevice", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("name", models.CharField(max_length=120)),
            ("token_digest", models.CharField(editable=False, max_length=64, unique=True)),
            ("is_active", models.BooleanField(default=True)),
            ("last_seen_at", models.DateTimeField(blank=True, null=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transport_tracking_devices", to="schools.campus")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transport_tracking_devices", to="schools.school")),
            ("vehicle", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="tracking_devices", to="transport.transportvehicle")),
        ], options={"ordering": ("vehicle__registration_number", "name")}),
        migrations.CreateModel(name="TransportLocationPing", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("source", models.CharField(choices=[("driver_phone", "Driver smartphone"), ("vehicle_device", "Vehicle GPS device")], max_length=20)),
            ("latitude", models.DecimalField(decimal_places=6, max_digits=9)),
            ("longitude", models.DecimalField(decimal_places=6, max_digits=9)),
            ("accuracy_metres", models.DecimalField(blank=True, decimal_places=2, max_digits=8, null=True)),
            ("speed_kph", models.DecimalField(blank=True, decimal_places=2, max_digits=7, null=True)),
            ("heading_degrees", models.DecimalField(blank=True, decimal_places=2, max_digits=6, null=True)),
            ("recorded_at", models.DateTimeField()), ("received_at", models.DateTimeField(auto_now_add=True)),
            ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transport_location_pings", to="schools.campus")),
            ("device", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="location_pings", to="transport.transporttrackingdevice")),
            ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="location_pings", to="transport.transportrun")),
            ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transport_location_pings", to="schools.school")),
            ("vehicle", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="location_pings", to="transport.transportvehicle")),
        ], options={"ordering": ("-recorded_at",)}),
        migrations.AddIndex(model_name="transportlocationping", index=models.Index(fields=["run", "-recorded_at"], name="transport_ping_run_time_idx")),
        migrations.AddIndex(model_name="transportlocationping", index=models.Index(fields=["school", "campus", "-recorded_at"], name="transport_ping_scope_time_idx")),
    ]
