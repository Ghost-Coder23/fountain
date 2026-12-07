# Generated for AcademiaLink's initial module registry.
import django.conf
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("schools", "0007_school_website"),
        migrations.swappable_dependency(django.conf.settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ModuleDefinition",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.SlugField(max_length=80, unique=True)),
                ("name", models.CharField(max_length=120)),
                ("description", models.TextField(blank=True)),
                ("app_label", models.CharField(max_length=100, unique=True)),
                ("category", models.CharField(choices=[("academic", "Academic"), ("finance", "Finance"), ("administration", "Administration"), ("engagement", "Engagement"), ("operations", "Operations"), ("platform", "Platform")], default="academic", max_length=24)),
                ("icon", models.CharField(default="grid", max_length=60)),
                ("version", models.CharField(default="1.0.0", max_length=30)),
                ("is_core", models.BooleanField(default=False)),
                ("is_listed", models.BooleanField(default=True)),
                ("is_paid", models.BooleanField(default=False)),
                ("requires_subscription", models.BooleanField(default=False)),
                ("sort_order", models.PositiveIntegerField(default=100)),
                ("navigation", models.JSONField(blank=True, default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ("sort_order", "name")},
        ),
        migrations.CreateModel(
            name="SchoolModule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_installed", models.BooleanField(default=False)),
                ("is_enabled", models.BooleanField(default=False)),
                ("entitlement_status", models.CharField(choices=[("not_required", "Not required"), ("pending", "Pending verification"), ("active", "Active"), ("grace", "Grace period"), ("expired", "Expired"), ("suspended", "Suspended")], default="not_required", max_length=20)),
                ("subscription_reference", models.CharField(blank=True, max_length=120)),
                ("subscription_expires_at", models.DateTimeField(blank=True, null=True)),
                ("grace_until", models.DateTimeField(blank=True, null=True)),
                ("last_verified_at", models.DateTimeField(blank=True, null=True)),
                ("entitlement_payload", models.JSONField(blank=True, default=dict)),
                ("installed_at", models.DateTimeField(blank=True, null=True)),
                ("enabled_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("enabled_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="enabled_school_modules", to=django.conf.settings.AUTH_USER_MODEL)),
                ("installed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="installed_school_modules", to=django.conf.settings.AUTH_USER_MODEL)),
                ("module", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="school_installations", to="core.moduledefinition")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="module_installations", to="schools.school")),
            ],
            options={"ordering": ("module__sort_order", "module__name")},
        ),
        migrations.CreateModel(
            name="ModuleDependency",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dependency", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="required_by", to="core.moduledefinition")),
                ("module", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="dependency_links", to="core.moduledefinition")),
            ],
        ),
        migrations.AddConstraint(
            model_name="schoolmodule",
            constraint=models.UniqueConstraint(fields=("school", "module"), name="unique_school_module_installation"),
        ),
        migrations.AddConstraint(
            model_name="moduledependency",
            constraint=models.UniqueConstraint(fields=("module", "dependency"), name="unique_module_dependency"),
        ),
        migrations.AddConstraint(
            model_name="moduledependency",
            constraint=models.CheckConstraint(condition=models.Q(("module", models.F("dependency")), _negated=True), name="module_cannot_depend_on_itself"),
        ),
    ]
