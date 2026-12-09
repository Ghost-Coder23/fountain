from django.db import migrations, models


def assign_setting_modules(apps, schema_editor):
    Definition = apps.get_model("configcenter", "SettingDefinition")
    prefixes = {
        "attendance.": "attendance",
        "results.": "examinations",
        "academics.": "academics",
        "fees.": "fees",
        "notifications.": "communication",
    }
    for definition in Definition.objects.all():
        module_key = next(
            (module for prefix, module in prefixes.items() if definition.key.startswith(prefix)),
            "",
        )
        if module_key:
            definition.module_key = module_key
            definition.save(update_fields=["module_key"])


class Migration(migrations.Migration):
    dependencies = [("configcenter", "0003_activate_attendance_settings")]
    operations = [
        migrations.AddField(
            model_name="settingdefinition",
            name="module_key",
            field=models.SlugField(
                blank=True, db_index=True, default="", help_text="Owning application. Empty means platform-wide.", max_length=80
            ),
        ),
        migrations.RunPython(assign_setting_modules, migrations.RunPython.noop),
    ]
