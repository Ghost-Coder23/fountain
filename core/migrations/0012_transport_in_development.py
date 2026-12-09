from django.db import migrations


def mark_transport_in_development(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="transport").update(availability_status="in_development")


class Migration(migrations.Migration):
    dependencies = [("core", "0011_application_roadmap_catalogue"), ("transport", "0001_initial")]
    operations = [migrations.RunPython(mark_transport_in_development, migrations.RunPython.noop)]
