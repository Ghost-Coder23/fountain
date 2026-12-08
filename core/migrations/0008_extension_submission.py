import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_update_finance_module_catalogue"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExtensionSubmission",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("repository_url", models.URLField(max_length=300)),
                ("repository_owner", models.CharField(max_length=100)),
                ("repository_name", models.CharField(max_length=100)),
                ("branch", models.CharField(max_length=120)),
                ("commit_sha", models.CharField(max_length=40)),
                ("manifest", models.JSONField(default=dict)),
                ("validation_results", models.JSONField(blank=True, default=dict)),
                ("ci_status", models.CharField(default="unknown", max_length=30)),
                ("ci_conclusion", models.CharField(blank=True, max_length=30)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("submitted", "Submitted for review"), ("approved", "Approved"), ("rejected", "Changes requested")], default="draft", max_length=20)),
                ("submitted_at", models.DateTimeField(blank=True, null=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_extensions", to=settings.AUTH_USER_MODEL)),
                ("submitted_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="submitted_extensions", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="extension_submissions", to="schools.school")),
            ],
            options={"ordering": ("-updated_at",)},
        ),
        migrations.AddConstraint(
            model_name="extensionsubmission",
            constraint=models.UniqueConstraint(fields=("school", "repository_owner", "repository_name", "branch"), name="unique_school_extension_repository_branch"),
        ),
    ]
