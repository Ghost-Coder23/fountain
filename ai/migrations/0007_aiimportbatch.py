# Generated for school-scoped AI-assisted data import drafts.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0006_ai_provider_choices"),
        ("schools", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AIImportBatch",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("file_name", models.CharField(max_length=255)),
                ("target_module", models.CharField(choices=[("subjects", "Academic subjects"), ("class_levels", "Class / grade levels")], max_length=30)),
                ("records", models.JSONField(default=list)),
                ("status", models.CharField(choices=[("draft", "Awaiting approval"), ("imported", "Imported")], default="draft", max_length=20)),
                ("imported_count", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("imported_at", models.DateTimeField(blank=True, null=True)),
                ("conversation", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="import_batches", to="ai.aiconversation")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_import_batches", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_import_batches", to="schools.school")),
            ],
            options={"ordering": ("-created_at",)},
        ),
    ]
