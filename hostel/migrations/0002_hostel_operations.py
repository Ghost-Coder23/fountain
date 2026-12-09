import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hostel", "0001_initial"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="HostelRollCall",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField()),
                ("session", models.CharField(choices=[("morning", "Morning roll call"), ("evening", "Evening roll call")], max_length=12)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hostel_roll_calls", to="schools.campus")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hostel_roll_calls", to="schools.school")),
            ],
            options={"ordering": ("-date", "session")},
        ),
        migrations.AddConstraint(model_name="hostelrollcall", constraint=models.UniqueConstraint(fields=("school", "campus", "date", "session"), name="unique_hostel_roll_call_session")),
        migrations.CreateModel(
            name="HostelRollCallEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("unmarked", "Not marked"), ("present", "Present"), ("absent", "Absent"), ("late", "Late"), ("excused", "Excused")], default="unmarked", max_length=12)),
                ("notes", models.CharField(blank=True, max_length=240)),
                ("marked_at", models.DateTimeField(auto_now=True)),
                ("allocation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="roll_call_entries", to="hostel.boardingallocation")),
                ("marked_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("roll_call", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="entries", to="hostel.hostelrollcall")),
            ],
            options={"ordering": ("allocation__student__admission_number",)},
        ),
        migrations.AddConstraint(model_name="hostelrollcallentry", constraint=models.UniqueConstraint(fields=("roll_call", "allocation"), name="unique_hostel_roll_call_entry")),
        migrations.CreateModel(
            name="HostelLeavePass",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("requested_at", models.DateTimeField(auto_now_add=True)),
                ("expected_return_at", models.DateTimeField()),
                ("actual_return_at", models.DateTimeField(blank=True, null=True)),
                ("destination", models.CharField(max_length=160)),
                ("reason", models.CharField(max_length=240)),
                ("status", models.CharField(choices=[("pending", "Pending approval"), ("approved", "Approved"), ("rejected", "Rejected"), ("out", "Checked out"), ("returned", "Returned")], default="pending", max_length=12)),
                ("notes", models.TextField(blank=True)),
                ("allocation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="leave_passes", to="hostel.boardingallocation")),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="approved_hostel_passes", to=settings.AUTH_USER_MODEL)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hostel_leave_passes", to="schools.campus")),
                ("processed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="processed_hostel_passes", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hostel_leave_passes", to="schools.school")),
            ],
            options={"ordering": ("-requested_at",)},
        ),
        migrations.CreateModel(
            name="HostelVisitorLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("visitor_name", models.CharField(max_length=160)),
                ("phone", models.CharField(blank=True, max_length=30)),
                ("identity_reference", models.CharField(blank=True, max_length=80)),
                ("purpose", models.CharField(max_length=240)),
                ("checked_in_at", models.DateTimeField()),
                ("checked_out_at", models.DateTimeField(blank=True, null=True)),
                ("notes", models.TextField(blank=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hostel_visitors", to="schools.campus")),
                ("recorded_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hostel_visitors", to="schools.school")),
                ("visiting_student", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="hostel_visits", to="academics.student")),
            ],
            options={"ordering": ("-checked_in_at",)},
        ),
    ]
