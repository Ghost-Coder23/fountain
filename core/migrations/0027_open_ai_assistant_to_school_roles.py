from django.db import migrations


def allow_school_roles_to_use_ai(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    SchoolModule = apps.get_model("core", "SchoolModule")
    ai_module = ModuleDefinition.objects.filter(key="ai").first()
    if ai_module:
        SchoolModule.objects.filter(module=ai_module).update(allowed_roles=[])


def restore_admin_only_ai(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    SchoolModule = apps.get_model("core", "SchoolModule")
    ai_module = ModuleDefinition.objects.filter(key="ai").first()
    if ai_module:
        SchoolModule.objects.filter(module=ai_module).update(
            allowed_roles=["admin", "headmaster"]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0026_release_hr_payroll_for_schools"),
    ]

    operations = [
        migrations.RunPython(
            allow_school_roles_to_use_ai,
            reverse_code=restore_admin_only_ai,
        ),
    ]
