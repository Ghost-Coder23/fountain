from django.db import migrations

def make_lms_available(apps,schema_editor):
    ModuleDefinition=apps.get_model("core","ModuleDefinition")
    ModuleDefinition.objects.filter(key="lms").update(
        availability_status="available",version="1.0.0",
        navigation=[
            {"label":"Overview","url":"/lms/"},
        ],
        features=[
            "Class and subject-linked courses",
            "Sequenced lessons and learning resources",
            "Published assignments and due dates",
            "Student submissions and teacher grading",
        ],
    )

class Migration(migrations.Migration):
    dependencies=[("core","0015_library_available")]
    operations=[migrations.RunPython(make_lms_available,migrations.RunPython.noop)]
