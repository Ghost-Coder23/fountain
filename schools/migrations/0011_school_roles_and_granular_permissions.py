import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL), ("schools", "0010_school_education_types") ]
    operations = [
        migrations.CreateModel(name="SchoolRole", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("name", models.CharField(max_length=80)),
            ("description", models.CharField(max_length=240, blank=True)),
            ("permissions", models.JSONField(default=dict, blank=True)),
            ("is_active", models.BooleanField(default=True)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_school_roles")),
            ("school", models.ForeignKey(to="schools.school", on_delete=django.db.models.deletion.CASCADE, related_name="custom_roles")),
        ], options={"ordering": ("name",)}),
        migrations.AddConstraint(model_name="schoolrole", constraint=models.UniqueConstraint(fields=("school", "name"), name="unique_school_role_name")),
        migrations.AddField(model_name="schooluser", name="custom_role", field=models.ForeignKey(to="schools.schoolrole", null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="members")),
    ]