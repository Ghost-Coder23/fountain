from django.db import migrations

COMMUNICATION = {
    "description": (
        "A unified school communication workspace for internal conversations and "
        "the planned WhatsApp, SMS and email channels. External channels require "
        "school provider configuration before messages can be delivered."
    ),
    "tagline": "Every school conversation and channel in one place.",
    "features": [
        "School-scoped internal messages and conversation history",
        "WhatsApp Business channel planned; provider connection required",
        "SMS channel planned; gateway connection required",
        "Email channel planned; delivery configuration required",
        "Single workspace for channel management and future message templates",
        "Designed for fee reminders, attendance alerts, results notices and school announcements",
    ],
    "navigation": [
        {"label": "Communication Centre", "url": "messaging:list"},
    ],
}


def update_communication_catalogue(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="communication").update(**COMMUNICATION)


class Migration(migrations.Migration):
    dependencies = [("core", "0023_application_catalogue_copy")]
    operations = [
        migrations.RunPython(update_communication_catalogue, migrations.RunPython.noop),
    ]
