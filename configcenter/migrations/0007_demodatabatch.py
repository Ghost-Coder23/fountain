import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("configcenter", "0006_seed_operations_settings"),
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="DemoDataBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("size", models.CharField(choices=[("small", "Small"), ("medium", "Medium"), ("full", "Full")], max_length=12)),
                ("status", models.CharField(choices=[("loaded", "Loaded"), ("cleared", "Cleared")], default="loaded", max_length=12)),
                ("records", models.JSONField(blank=True, default=list)),
                ("counts", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("cleared_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="demo_data_batches", to="schools.school")),
            ],
            options={"ordering": ("-created_at",)},
        ),
    ]
