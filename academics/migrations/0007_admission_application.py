# Generated for AcademiaLink admissions workflow.
import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0006_academic_management_foundation"),
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AdmissionApplication",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("application_number", models.CharField(max_length=60, unique=True, blank=True)),
                ("first_name", models.CharField(max_length=100)),
                ("last_name", models.CharField(max_length=100)),
                ("date_of_birth", models.DateField(null=True, blank=True)),
                ("gender", models.CharField(max_length=1, choices=[("M", "Male"), ("F", "Female"), ("O", "Other")])),
                ("address", models.TextField()),
                ("phone", models.CharField(max_length=20, blank=True)),
                ("email", models.EmailField(blank=True)),
                ("guardian_name", models.CharField(max_length=200)),
                ("guardian_phone", models.CharField(max_length=20)),
                ("guardian_email", models.EmailField(blank=True)),
                ("previous_school", models.CharField(max_length=200, blank=True)),
                ("application_date", models.DateField(auto_now_add=True)),
                ("status", models.CharField(max_length=20, choices=[("submitted", "Submitted"), ("under_review", "Under review"), ("accepted", "Accepted"), ("rejected", "Rejected"), ("enrolled", "Enrolled")], default="submitted", db_index=True)),
                ("review_notes", models.TextField(blank=True)),
                ("academic_year", models.ForeignKey(to="academics.academicyear", on_delete=django.db.models.deletion.PROTECT, related_name="admission_applications")),
                ("campus", models.ForeignKey(to="schools.campus", on_delete=django.db.models.deletion.PROTECT, related_name="admission_applications")),
                ("class_level", models.ForeignKey(to="academics.classlevel", on_delete=django.db.models.deletion.PROTECT, null=True, blank=True, related_name="admission_applications")),
                ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="created_admission_applications")),
                ("reviewed_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="reviewed_admission_applications")),
                ("reviewed_at", models.DateTimeField(null=True, blank=True)),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="admission_applications")),
                ("student", models.ForeignKey(to="academics.student", on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="admission_applications")),
            ],
            options={"ordering": ["-application_date", "-created_at"]},
        ),
        migrations.AddIndex(
            model_name="admissionapplication",
            index=models.Index(fields=["school", "status"], name="admission_school_status_idx"),
        ),
        migrations.AddIndex(
            model_name="admissionapplication",
            index=models.Index(fields=["school", "application_date"], name="admission_school_date_idx"),
        ),
    ]
