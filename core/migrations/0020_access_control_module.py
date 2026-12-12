from django.db import migrations


def add_access_control_module(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.update_or_create(
        key="access-control",
        defaults={
            "name": "Access Control",
            "description": "Manage school users, roles, application visibility, action permissions and campus access.",
            "app_label": "schools",
            "category": "platform",
            "icon": "shield-lock",
            "version": "1.0.0",
            "availability_status": "available",
            "is_core": True,
            "is_listed": True,
            "is_paid": False,
            "requires_subscription": False,
            "sort_order": 4,
            "navigation": [],
            "tagline": "Decide who can see and do what across your school.",
            "publisher": "BC Labs",
            "features": [
                "School user and role management",
                "Application visibility by role",
                "Independent open-app and read permissions",
                "Create, edit, delete, approve and export permissions",
                "Campus assignment management",
                "Auditable access changes",
            ],
            "is_featured": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0019_add_ai_assistant")]
    operations = [migrations.RunPython(add_access_control_module, migrations.RunPython.noop)]
