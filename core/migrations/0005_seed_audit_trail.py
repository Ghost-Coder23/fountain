from django.db import migrations


def seed_audit_module(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.update_or_create(
        key="audit",
        defaults={
            "name": "Audit Trail",
            "description": "A secure, searchable history of important school activity, access changes and operational actions.",
            "app_label": "audittrail",
            "category": "platform",
            "icon": "shield-check",
            "version": "1.0.0",
            "is_core": True,
            "is_listed": True,
            "is_paid": False,
            "requires_subscription": False,
            "sort_order": 5,
            "tagline": "Know what changed, who changed it and when.",
            "publisher": "BC Labs",
            "features": [
                "Append-only activity history",
                "User, campus and module attribution",
                "Search and date/action filters",
                "Sensitive value redaction",
            ],
            "is_featured": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_app_marketplace_metadata_and_preferences"),
        ("audittrail", "0001_initial"),
    ]
    operations = [migrations.RunPython(seed_audit_module, migrations.RunPython.noop)]
