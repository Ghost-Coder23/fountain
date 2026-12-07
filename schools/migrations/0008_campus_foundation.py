from django.db import migrations, models
import django.db.models.deletion


def create_default_campuses(apps, schema_editor):
    School = apps.get_model("schools", "School")
    Campus = apps.get_model("schools", "Campus")
    for school in School.objects.all().iterator():
        Campus.objects.get_or_create(
            school_id=school.pk,
            code="MAIN",
            defaults={"name": "Main Campus", "is_active": True, "is_default": True},
        )


def remove_default_campuses(apps, schema_editor):
    Campus = apps.get_model("schools", "Campus")
    Campus.objects.filter(code="MAIN", is_default=True, name="Main Campus").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("schools", "0007_school_website"),
    ]

    operations = [
        migrations.CreateModel(
            name="Campus",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=160)),
                ("code", models.CharField(max_length=24)),
                ("address", models.TextField(blank=True)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("is_active", models.BooleanField(default=True)),
                ("is_default", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="campuses", to="schools.school")),
            ],
            options={"ordering": ("school__name", "name")},
        ),
        migrations.CreateModel(
            name="CampusUserAssignment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("campus_head", "Campus Headteacher"), ("bursar", "Campus Bursar"), ("teacher", "Teacher"), ("secretary", "Secretary"), ("student", "Student"), ("parent", "Parent")], max_length=24)),
                ("is_active", models.BooleanField(default=True)),
                ("is_primary", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="user_assignments", to="schools.campus")),
                ("school_user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="campus_assignments", to="schools.schooluser")),
            ],
            options={"ordering": ("campus__name", "school_user__user__username")},
        ),
        migrations.AddConstraint(
            model_name="campus",
            constraint=models.UniqueConstraint(fields=("school", "code"), name="unique_campus_code_per_school"),
        ),
        migrations.AddConstraint(
            model_name="campus",
            constraint=models.UniqueConstraint(condition=models.Q(is_default=True), fields=("school",), name="unique_default_campus_per_school"),
        ),
        migrations.AddConstraint(
            model_name="campususerassignment",
            constraint=models.UniqueConstraint(fields=("school_user", "campus"), name="unique_user_assignment_per_campus"),
        ),
        migrations.RunPython(create_default_campuses, remove_default_campuses),
    ]
