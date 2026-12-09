from django.db import migrations


SETTINGS = [
    {
        "key": "students.show_inactive_by_default",
        "module_key": "students",
        "category": "Student directory",
        "label": "Include inactive students by default",
        "description": "Show active and inactive student records when opening the directory. Staff can still filter the directory at any time.",
        "value_type": "boolean", "default_value": False,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "admissions.require_application_review",
        "module_key": "students",
        "category": "Admissions",
        "label": "Require application review",
        "description": "When enabled, an administrator must accept an application before it can be enrolled. When disabled, new applications are accepted automatically.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 20,
    },
    {
        "key": "academics.promote_requires_fee_clearance",
        "module_key": "academics",
        "category": "Student progression",
        "label": "Require fee clearance before promotion",
        "description": "Prevent promotion to the next class while the student has an outstanding, non-void fee invoice. Repeating a class is not blocked.",
        "value_type": "boolean", "default_value": False,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "examinations.require_result_approval",
        "module_key": "examinations",
        "category": "Results workflow",
        "label": "Require headmaster approval",
        "description": "Keep submitted marks pending until an authorised headmaster approves them. Disable only if the school permits automatic approval on submission.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
    {
        "key": "fees.allow_partial_payments",
        "module_key": "fees",
        "category": "Payments",
        "label": "Allow partial fee payments",
        "description": "Allow payments smaller than the outstanding invoice balance. When disabled, payment entry must settle the full remaining invoice balance.",
        "value_type": "boolean", "default_value": True,
        "allowed_scopes": ["school"], "allowed_roles": ["admin", "headmaster"],
        "is_active": True, "sort_order": 10,
    },
]


def seed_module_settings(apps, schema_editor):
    Definition = apps.get_model("configcenter", "SettingDefinition")
    for item in SETTINGS:
        defaults = {name: value for name, value in item.items() if name != "key"}
        Definition.objects.update_or_create(key=item["key"], defaults=defaults)


def remove_module_settings(apps, schema_editor):
    Definition = apps.get_model("configcenter", "SettingDefinition")
    Definition.objects.filter(key__in=[item["key"] for item in SETTINGS]).delete()


class Migration(migrations.Migration):
    dependencies = [("configcenter", "0004_application_scoped_settings")]
    operations = [migrations.RunPython(seed_module_settings, migrations.RunPython.noop)]
