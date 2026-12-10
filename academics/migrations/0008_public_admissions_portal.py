# Generated for the public AcademiaLink admissions portal.
import uuid
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0007_admission_application"),
    ]

    operations = [
        migrations.AddField(
            model_name="admissionapplication",
            name="tracking_token",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
        migrations.CreateModel(
            name="AdmissionDocument",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, serialize=False, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_deleted", models.BooleanField(default=False)),
                ("file", models.FileField(upload_to="admissions/%Y/%m/")),
                ("original_name", models.CharField(max_length=255)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("application", models.ForeignKey(to="academics.admissionapplication", on_delete=django.db.models.deletion.CASCADE, related_name="documents")),
            ],
            options={"ordering": ["uploaded_at", "pk"]},
        ),
    ]
