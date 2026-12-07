import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def assign_existing_classes_to_default_campuses(apps, schema_editor):
    School = apps.get_model("schools", "School")
    Campus = apps.get_model("schools", "Campus")
    ClassSection = apps.get_model("academics", "ClassSection")
    for school in School.objects.all().iterator():
        campus = Campus.objects.filter(school_id=school.pk, is_default=True).first()
        if campus is None:
            campus = Campus.objects.filter(school_id=school.pk, code="MAIN").first()
        if campus is None:
            campus = Campus.objects.create(
                school_id=school.pk, name="Main Campus", code="MAIN",
                is_default=True, is_active=True,
            )
        ClassSection.objects.filter(school_id=school.pk, campus__isnull=True).update(campus_id=campus.pk)


def create_initial_student_enrollments(apps, schema_editor):
    Student = apps.get_model("academics", "Student")
    Campus = apps.get_model("schools", "Campus")
    ClassSection = apps.get_model("academics", "ClassSection")
    Enrollment = apps.get_model("academics", "StudentCampusEnrollment")
    for student in Student.objects.all().iterator():
        class_section = ClassSection.objects.filter(pk=student.current_class_id).first() if student.current_class_id else None
        campus = class_section.campus if class_section else Campus.objects.filter(
            school_id=student.school_id, is_default=True
        ).first()
        if campus is None:
            campus = Campus.objects.filter(school_id=student.school_id).first()
        if campus is None:
            continue
        Enrollment.objects.get_or_create(
            student_id=student.pk,
            is_current=True,
            defaults={
                "school_id": student.school_id,
                "campus_id": campus.pk,
                "start_date": student.date_joined or django.utils.timezone.now().date(),
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0003_alter_student_date_of_birth"),
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="classsection",
            name="campus",
            field=models.ForeignKey(
                to="schools.campus",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="class_sections",
                null=True,
            ),
        ),
        migrations.CreateModel(
            name="StudentCampusEnrollment",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("start_date", models.DateField(default=django.utils.timezone.localdate)),
                ("end_date", models.DateField(null=True, blank=True)),
                ("is_current", models.BooleanField(default=True)),
                ("transfer_reason", models.TextField(blank=True)),
                ("campus", models.ForeignKey(to="schools.campus", on_delete=django.db.models.deletion.PROTECT, related_name="student_enrollments")),
                ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, blank=True, related_name="created_student_campus_enrollments")),
                ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="student_campus_enrollments")),
                ("student", models.ForeignKey(to="academics.student", on_delete=django.db.models.deletion.CASCADE, related_name="campus_enrollments")),
            ],
            options={"ordering": ["-start_date", "-created_at"]},
        ),
        migrations.RunPython(assign_existing_classes_to_default_campuses, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="classsection",
            name="campus",
            field=models.ForeignKey(
                to="schools.campus",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="class_sections",
            ),
        ),
        migrations.AlterUniqueTogether(
            name="classsection",
            unique_together={("class_level", "section_name", "academic_year", "campus")},
        ),
        migrations.AddConstraint(
            model_name="studentcampusenrollment",
            constraint=models.UniqueConstraint(
                fields=("student",), condition=models.Q(("is_current", True)),
                name="one_current_campus_per_student",
            ),
        ),
        migrations.RunPython(create_initial_student_enrollments, migrations.RunPython.noop),
    ]
