from django.db import migrations


SETTINGS = [
    {
        "key": "timetable.prevent_teacher_double_booking",
        "module_key": "timetable",
        "category": "Scheduling rules",
        "label": "Prevent teacher double-booking",
        "description": "Block a teacher from being assigned to two classes in the same day and period when manually editing a timetable.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "timetable.prevent_room_double_booking",
        "module_key": "timetable",
        "category": "Scheduling rules",
        "label": "Prevent classroom double-booking",
        "description": "Block a classroom from being assigned to two lessons in the same day and period.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 20,
    },
    {
        "key": "timetable.require_teacher_subject_match",
        "module_key": "timetable",
        "category": "Scheduling rules",
        "label": "Require teacher subject assignment",
        "description": "When enabled, a teacher can only be assigned to a subject included in their teacher profile. This is off by default until subject assignments are configured.",
        "value_type": "boolean", "default_value": False,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 30,
    },
    {
        "key": "inventory.require_asset_location",
        "module_key": "inventory",
        "category": "Asset register",
        "label": "Require an asset location",
        "description": "Require a location such as a classroom, office, laboratory or store when adding an asset.",
        "value_type": "boolean", "default_value": False,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "inventory.require_asset_condition",
        "module_key": "inventory",
        "category": "Asset register",
        "label": "Require an asset condition",
        "description": "Require a condition such as New, Good, Fair or Damaged when registering an asset.",
        "value_type": "boolean", "default_value": False,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 20,
    },
    {
        "key": "communication.allow_direct_messaging",
        "module_key": "communication",
        "category": "Messaging",
        "label": "Allow direct messaging",
        "description": "Allow school members to start conversations and send direct messages. Existing conversations remain available as records when messaging is disabled.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "notifications.allow_announcements",
        "module_key": "notifications",
        "category": "Announcements",
        "label": "Allow school announcements",
        "description": "Allow authorised administrators to create and distribute school-wide announcements.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
]


def seed_settings(apps, schema_editor):
    Definition = apps.get_model("configcenter", "SettingDefinition")
    for item in SETTINGS:
        defaults = {name: value for name, value in item.items() if name != "key"}
        Definition.objects.update_or_create(key=item["key"], defaults=defaults)


class Migration(migrations.Migration):
    dependencies = [("configcenter", "0005_seed_application_settings")]
    operations = [migrations.RunPython(seed_settings, migrations.RunPython.noop)]
