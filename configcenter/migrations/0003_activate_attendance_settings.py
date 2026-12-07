from django.db import migrations


def activate_attendance_settings(apps, schema_editor):
    SettingDefinition = apps.get_model("configcenter", "SettingDefinition")
    SettingDefinition.objects.filter(
        key__in=[
            "attendance.allow_backdated_entry",
            "attendance.lock_after_submission",
        ]
    ).update(is_active=True)


def deactivate_attendance_settings(apps, schema_editor):
    SettingDefinition = apps.get_model("configcenter", "SettingDefinition")
    SettingDefinition.objects.filter(
        key__in=[
            "attendance.allow_backdated_entry",
            "attendance.lock_after_submission",
        ]
    ).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [
        ("configcenter", "0002_seed_settings"),
    ]

    operations = [
        migrations.RunPython(
            activate_attendance_settings,
            deactivate_attendance_settings,
        ),
    ]
