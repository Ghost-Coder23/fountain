import django.db.models.deletion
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
            name="SettingDefinition",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.SlugField(max_length=120, unique=True)),
                ("category", models.CharField(db_index=True, max_length=60)),
                ("label", models.CharField(max_length=160)),
                ("description", models.TextField(blank=True)),
                ("value_type", models.CharField(choices=[("text", "Text"), ("integer", "Whole number"), ("decimal", "Decimal"), ("boolean", "On / Off"), ("choice", "Selection")], default="text", max_length=12)),
                ("default_value", models.JSONField(blank=True, default=dict)),
                ("choices", models.JSONField(blank=True, default=list)),
                ("allowed_scopes", models.JSONField(default=list)),
                ("allowed_roles", models.JSONField(blank=True, default=list)),
                ("is_sensitive", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True)),
                ("sort_order", models.PositiveIntegerField(default=100)),
            ],
            options={"ordering": ("category", "sort_order", "label")},
        ),
        migrations.CreateModel(
            name="SettingValue",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("value", models.JSONField()),
                ("reason", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("campus", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="configuration_values", to="schools.campus")),
                ("definition", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="values", to="configcenter.settingdefinition")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="configuration_values", to="schools.school")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="updated_configuration_values", to=settings.AUTH_USER_MODEL)),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="configuration_preferences", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("definition__category", "definition__sort_order")},
        ),
        migrations.AddConstraint(
            model_name="settingvalue",
            constraint=models.CheckConstraint(condition=~(models.Q(("campus__isnull", False), ("user__isnull", False))), name="setting_value_single_scope"),
        ),
        migrations.AddConstraint(
            model_name="settingvalue",
            constraint=models.UniqueConstraint(condition=models.Q(("campus__isnull", True), ("user__isnull", True)), fields=("school", "definition"), name="unique_school_setting_value"),
        ),
        migrations.AddConstraint(
            model_name="settingvalue",
            constraint=models.UniqueConstraint(condition=models.Q(("campus__isnull", False), ("user__isnull", True)), fields=("school", "definition", "campus"), name="unique_campus_setting_value"),
        ),
        migrations.AddConstraint(
            model_name="settingvalue",
            constraint=models.UniqueConstraint(condition=models.Q(("campus__isnull", True), ("user__isnull", False)), fields=("school", "definition", "user"), name="unique_user_setting_value"),
        ),
    ]
