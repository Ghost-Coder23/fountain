from django.db import migrations


def mark_hostel_available(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="hostel").update(
        availability_status="available"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0013_hostel_in_development"),
        ("hostel", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(mark_hostel_available, migrations.RunPython.noop),
    ]
