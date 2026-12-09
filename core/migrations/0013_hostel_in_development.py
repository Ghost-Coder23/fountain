from django.db import migrations


def mark_hostel_in_development(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="hostel").update(availability_status="in_development")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0012_transport_in_development"),
        ("hostel", "0001_initial"),
    ]
    operations = [
        migrations.RunPython(mark_hostel_in_development, migrations.RunPython.noop),
    ]
