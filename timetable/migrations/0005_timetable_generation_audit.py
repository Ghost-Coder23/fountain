# Generated for auditable whole-school timetable review.
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("timetable", "0004_school_subject_catalogue"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TimetableGenerationRun",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("academic_year", models.CharField(max_length=20)),
                ("term", models.CharField(choices=[("term1", "Term 1"), ("term2", "Term 2"), ("term3", "Term 3"), ("semester1", "Semester 1"), ("semester2", "Semester 2"), ("full_year", "Full Year")], max_length=20)),
                ("solver_backend", models.CharField(blank=True, max_length=40)),
                ("solver_status", models.CharField(blank=True, max_length=40)),
                ("solver_wall_time_seconds", models.FloatField(default=0)),
                ("lessons_requested", models.PositiveIntegerField(default=0)),
                ("entries_created", models.PositiveIntegerField(default=0)),
                ("classes_scheduled", models.PositiveIntegerField(default=0)),
                ("candidate_variables", models.PositiveIntegerField(default=0)),
                ("validation_passed", models.BooleanField(default=False)),
                ("validation_report", models.JSONField(blank=True, default=list)),
                ("review_mode", models.CharField(blank=True, choices=[("manual", "Manual review"), ("ai", "AI-assisted review"), ("skip", "Skip review")], max_length=12)),
                ("review_status", models.CharField(choices=[("awaiting_choice", "Awaiting review choice"), ("manual_pending", "Manual review in progress"), ("completed", "Review completed"), ("skipped", "Review skipped"), ("failed", "Review failed")], default="awaiting_choice", max_length=20)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("campus", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timetable_generation_runs", to="schools.campus")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timetable_generation_runs", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timetable_generation_reviews", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="timetable_generation_runs", to="schools.school")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="TimetableGenerationReview",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("mode", models.CharField(choices=[("manual", "Manual review"), ("ai", "AI-assisted review"), ("skip", "Skip review")], max_length=12)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("completed", "Completed"), ("skipped", "Skipped"), ("failed", "Failed")], max_length=12)),
                ("summary", models.TextField(blank=True)),
                ("findings", models.JSONField(blank=True, default=list)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("generation_run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="review_history", to="timetable.timetablegenerationrun")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="timetable_review_history", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["created_at", "pk"]},
        ),
    ]
