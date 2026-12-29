from django.db import migrations


def make_portal_available(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="portals").update(
        availability_status="available"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0027_open_ai_assistant_to_school_roles"),
    ]

    operations = [
        migrations.RunPython(make_portal_available, migrations.RunPython.noop),
    ]
