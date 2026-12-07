import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="AuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("action", models.CharField(choices=[("create", "Created"), ("update", "Updated"), ("delete", "Deleted"), ("install", "Installed"), ("activate", "Activated"), ("deactivate", "Deactivated"), ("login", "Signed in"), ("access", "Access change"), ("export", "Exported"), ("other", "Other")], default="other", max_length=16)),
                ("module", models.CharField(db_index=True, max_length=80)),
                ("object_type", models.CharField(blank=True, max_length=120)),
                ("object_id", models.CharField(blank=True, max_length=120)),
                ("summary", models.CharField(max_length=500)),
                ("changes", models.JSONField(blank=True, default=dict)),
                ("reason", models.CharField(blank=True, max_length=500)),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("user_agent", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="audit_events", to=settings.AUTH_USER_MODEL)),
                ("campus", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="audit_events", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="audit_events", to="schools.school")),
            ],
            options={"ordering": ("-created_at", "-id")},
        ),
        migrations.AddIndex(model_name="auditevent", index=models.Index(fields=["school", "-created_at"], name="audit_school_date_idx")),
        migrations.AddIndex(model_name="auditevent", index=models.Index(fields=["school", "module", "-created_at"], name="audit_school_mod_idx")),
        migrations.AddIndex(model_name="auditevent", index=models.Index(fields=["school", "action", "-created_at"], name="audit_school_act_idx")),
    ]
