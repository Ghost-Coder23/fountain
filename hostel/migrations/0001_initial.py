import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("schools", "0011_school_roles_and_granular_permissions"),
        ("academics", "0007_admission_application"),
    ]
    operations = [
        migrations.CreateModel(
            name="HostelBuilding",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("code", models.CharField(max_length=24)),
                ("gender_policy", models.CharField(choices=[("boys", "Boys"), ("girls", "Girls"), ("mixed", "Mixed")], default="mixed", max_length=12)),
                ("description", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hostel_buildings", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hostel_buildings", to="schools.school")),
            ],
            options={"ordering": ("campus__name", "name")},
        ),
        migrations.CreateModel(
            name="HostelRoom",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80)),
                ("room_type", models.CharField(choices=[("dormitory", "Dormitory"), ("shared", "Shared room"), ("private", "Private room"), ("sickbay", "Sick bay")], default="dormitory", max_length=20)),
                ("floor", models.CharField(blank=True, max_length=40)),
                ("capacity", models.PositiveSmallIntegerField(default=1)),
                ("notes", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("building", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="rooms", to="hostel.hostelbuilding")),
            ],
            options={"ordering": ("building__name", "name")},
        ),
        migrations.CreateModel(
            name="HostelBed",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("bed_number", models.CharField(max_length=24)),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.CharField(blank=True, max_length=240)),
                ("room", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="beds", to="hostel.hostelroom")),
            ],
            options={"ordering": ("room__building__name", "room__name", "bed_number")},
        ),
        migrations.CreateModel(
            name="BoardingAllocation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("start_date", models.DateField()),
                ("end_date", models.DateField(blank=True, null=True)),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("bed", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="allocations", to="hostel.hostelbed")),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="boarding_allocations", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="boarding_allocations", to="schools.school")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="boarding_allocations", to="academics.student")),
            ],
            options={"ordering": ("-start_date", "student__admission_number")},
        ),
        migrations.AddConstraint(model_name="hostelbuilding", constraint=models.UniqueConstraint(fields=("school", "campus", "code"), name="unique_hostel_building_code")),
        migrations.AddConstraint(model_name="hostelroom", constraint=models.UniqueConstraint(fields=("building", "name"), name="unique_hostel_room_name")),
        migrations.AddConstraint(model_name="hostelbed", constraint=models.UniqueConstraint(fields=("room", "bed_number"), name="unique_hostel_bed_number")),
        migrations.AddConstraint(model_name="boardingallocation", constraint=models.UniqueConstraint(condition=models.Q(("is_active", True)), fields=("student",), name="one_active_boarding_allocation_per_student")),
        migrations.AddConstraint(model_name="boardingallocation", constraint=models.UniqueConstraint(condition=models.Q(("is_active", True)), fields=("bed",), name="one_active_student_per_hostel_bed")),
    ]
