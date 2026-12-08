# Generated for AcademiaLink academic planning extensions.
import uuid
import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0005_campus_academic_years"),
        ("schools", "0009_schooluser_central_bursar"),
        ("core", "0007_update_finance_module_catalogue"),
    ]

    operations = [
        migrations.AddField(
            model_name="academicyear",
            name="education_stage",
            field=models.CharField(choices=[("early_years", "Early Years"), ("primary", "Primary"), ("secondary", "Secondary"), ("other", "Other")], default="other", max_length=20),
        ),
        migrations.RemoveConstraint(
            model_name="academicyear",
            name="one_current_academic_year_per_campus",
        ),
        migrations.AddField(
            model_name="classlevel",
            name="education_stage",
            field=models.CharField(
                choices=[("early_years", "Early Years"), ("primary", "Primary"), ("secondary", "Secondary"), ("other", "Other")],
                default="other",
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="SubjectCombination",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("name", models.CharField(max_length=120)),
                ("code", models.CharField(max_length=30, blank=True)),
                ("education_stage", models.CharField(choices=[("primary", "Primary"), ("secondary", "Secondary"), ("both", "Primary and Secondary"), ("other", "Other")], default="secondary", max_length=20)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="subject_combinations")),
            ],
            options={"ordering": ["education_stage", "name"]},
        ),
        migrations.CreateModel(
            name="SubjectCombinationSubject",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("is_compulsory", models.BooleanField(default=True)),
                ("combination", models.ForeignKey(to="academics.subjectcombination", on_delete=django.db.models.deletion.CASCADE, related_name="subject_links")),
                ("subject", models.ForeignKey(to="academics.subject", on_delete=django.db.models.deletion.CASCADE, related_name="combination_links")),
            ],
        ),
        migrations.CreateModel(
            name="ClassSubjectOffering",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("is_compulsory", models.BooleanField(default=True)),
                ("is_active", models.BooleanField(default=True)),
                ("academic_year", models.ForeignKey(to="academics.academicyear", on_delete=django.db.models.deletion.PROTECT, related_name="subject_offerings")),
                ("class_section", models.ForeignKey(to="academics.classsection", on_delete=django.db.models.deletion.CASCADE, related_name="subject_offerings")),
                ("combination", models.ForeignKey(to="academics.subjectcombination", on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="class_offerings")),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="class_subject_offerings")),
                ("subject", models.ForeignKey(to="academics.subject", on_delete=django.db.models.deletion.PROTECT, related_name="class_offerings")),
            ],
            options={"ordering": ["class_section__class_level__order", "subject__name"]},
        ),
        migrations.CreateModel(
            name="StudentAcademicHistory",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("outcome", models.CharField(choices=[("promoted", "Promoted"), ("repeated", "Repeated"), ("completed", "Completed"), ("transferred", "Transferred"), ("withdrawn", "Withdrawn")], max_length=20)),
                ("effective_date", models.DateField(default=django.utils.timezone.localdate)),
                ("notes", models.TextField(blank=True)),
                ("academic_year", models.ForeignKey(to="academics.academicyear", on_delete=django.db.models.deletion.PROTECT, related_name="student_history")),
                ("class_section", models.ForeignKey(to="academics.classsection", on_delete=django.db.models.deletion.PROTECT, related_name="student_history")),
                ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="recorded_student_progressions")),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="student_academic_history")),
                ("student", models.ForeignKey(to="academics.student", on_delete=django.db.models.deletion.CASCADE, related_name="academic_history")),
            ],
            options={"ordering": ["-effective_date", "-created_at"]},
        ),
        migrations.CreateModel(
            name="AcademicCalendarEvent",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("title", models.CharField(max_length=160)),
                ("event_type", models.CharField(choices=[("holiday", "Holiday"), ("exam", "Examination"), ("meeting", "Meeting"), ("school_event", "School event"), ("deadline", "Deadline"), ("other", "Other")], default="school_event", max_length=20)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("description", models.TextField(blank=True)),
                ("all_day", models.BooleanField(default=True)),
                ("academic_year", models.ForeignKey(to="academics.academicyear", on_delete=django.db.models.deletion.CASCADE, related_name="calendar_events")),
                ("campus", models.ForeignKey(to="schools.campus", on_delete=django.db.models.deletion.CASCADE, null=True, blank=True, related_name="academic_calendar_events")),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="academic_calendar_events")),
            ],
            options={"ordering": ["start_date", "title"]},
        ),
        migrations.AddField(
            model_name="subjectcombination",
            name="subjects",
            field=models.ManyToManyField(related_name="combinations", through="academics.SubjectCombinationSubject", to="academics.subject"),
        ),
        migrations.AddConstraint(
            model_name="subjectcombination",
            constraint=models.UniqueConstraint(fields=("school", "name"), name="unique_subject_combination_name"),
        ),
        migrations.AddConstraint(
            model_name="subjectcombinationsubject",
            constraint=models.UniqueConstraint(fields=("combination", "subject"), name="unique_subject_in_combination"),
        ),
        migrations.AddConstraint(
            model_name="classsubjectoffering",
            constraint=models.UniqueConstraint(fields=("class_section", "subject", "academic_year"), name="unique_class_subject_offering"),
        ),
        migrations.AddConstraint(
            model_name="studentacademichistory",
            constraint=models.UniqueConstraint(fields=("student", "academic_year"), name="unique_student_academic_year_history"),
        ),
        migrations.AddConstraint(
            model_name="academicyear",
            constraint=models.UniqueConstraint(fields=("campus", "education_stage"), condition=models.Q(("is_current", True)), name="one_current_academic_year_per_campus_stage"),
        ),
    ]
