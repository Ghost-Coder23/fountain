from django.db import migrations

def make_library_available(apps,schema_editor):
    ModuleDefinition=apps.get_model("core","ModuleDefinition")
    ModuleDefinition.objects.filter(key="library").update(
      availability_status="available",version="1.0.0",
      navigation=[{"label":"Overview","url":"/library/"},{"label":"Book catalogue","url":"/library/books/"},{"label":"Circulation","url":"/library/loans/"}],
      features=["School book catalogue","Campus-level copy tracking","Student issue and return register","Overdue loan tracking"],
    )

class Migration(migrations.Migration):
    dependencies=[("core","0014_hostel_available")]
    operations=[migrations.RunPython(make_library_available,migrations.RunPython.noop)]
