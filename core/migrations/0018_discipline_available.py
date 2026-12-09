from django.db import migrations

def make_discipline_available(apps,schema_editor):
    ModuleDefinition=apps.get_model("core","ModuleDefinition")
    ModuleDefinition.objects.filter(key="discipline").update(
        availability_status="available",version="1.0.0",
        navigation=[{"label":"Overview","url":"/discipline/"}],
        features=["Restricted discipline case register","Student and campus validation","Intervention and follow-up tracking","Case resolution workflow"],
    )

class Migration(migrations.Migration):
    dependencies=[("core","0017_canteen_available")]
    operations=[migrations.RunPython(make_discipline_available,migrations.RunPython.noop)]
