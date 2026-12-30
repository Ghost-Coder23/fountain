from django.db import migrations


def make_assets_maintenance_available(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="assets-maintenance").update(
        availability_status="available"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0028_make_family_portal_installable"),
    ]

    operations = [
        migrations.RunPython(
            make_assets_maintenance_available,
            migrations.RunPython.noop,
        ),
    ]
