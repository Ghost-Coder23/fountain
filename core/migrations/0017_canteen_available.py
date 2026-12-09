from django.db import migrations

def make_canteen_available(apps,schema_editor):
    ModuleDefinition=apps.get_model("core","ModuleDefinition")
    ModuleDefinition.objects.filter(key="canteen").update(
        availability_status="available",version="1.0.0",
        navigation=[{"label":"Overview","url":"/canteen/"},{"label":"Menu & prices","url":"/canteen/menu/"},{"label":"Sales register","url":"/canteen/sales/"}],
        features=["Campus-scoped menu and pricing","Student and walk-in meal sales","Payment method register","Daily sales totals"],
    )

class Migration(migrations.Migration):
    dependencies=[("core","0016_lms_available")]
    operations=[migrations.RunPython(make_canteen_available,migrations.RunPython.noop)]
