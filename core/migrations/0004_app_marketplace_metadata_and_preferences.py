from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_schoolmodule_allowed_roles"),
        ("schools", "0009_schooluser_central_bursar"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="moduledefinition", name="tagline",
            field=models.CharField(blank=True, max_length=180),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="publisher",
            field=models.CharField(default="BC Labs", max_length=120),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="publisher_url",
            field=models.URLField(blank=True),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="documentation_url",
            field=models.URLField(blank=True),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="support_url",
            field=models.URLField(blank=True),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="features",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="moduledefinition", name="is_featured",
            field=models.BooleanField(default=False),
        ),
        migrations.CreateModel(
            name="SchoolAppPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sort_order", models.PositiveIntegerField(default=100)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("module", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="user_preferences", to="core.moduledefinition")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="app_preferences", to="schools.school")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="school_app_preferences", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("sort_order", "module__name")},
        ),
        migrations.AddConstraint(
            model_name="schoolapppreference",
            constraint=models.UniqueConstraint(fields=("school", "user", "module"), name="unique_user_school_app_preference"),
        ),
    ]
