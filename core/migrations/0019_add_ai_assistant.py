from django.db import migrations


def add_ai_module(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.update_or_create(
        key="ai",
        defaults={
            "name": "AI Assistant",
            "description": "School intelligence, report explanations and central report generation.",
            "app_label": "ai",
            "category": "platform",
            "icon": "stars",
            "version": "1.0.0",
            "availability_status": "available",
            "is_core": True,
            "is_listed": True,
            "is_paid": False,
            "requires_subscription": False,
            "sort_order": 65,
            "navigation": [],
            "tagline": "Understand your school data with AI",
            "publisher": "BC Labs",
            "features": [
                "Owner-authorised AI chat",
                "Central report generation",
                "Recommendation-only assistance",
            ],
            "is_featured": True,
        },
    )


def remove_ai_module(apps, schema_editor):
    apps.get_model("core", "ModuleDefinition").objects.filter(key="ai").delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0018_discipline_available")]
    operations = [migrations.RunPython(add_ai_module, remove_ai_module)]
