from django.db import migrations


SETTINGS = [
    {
        "key": "attendance.allow_backdated_entry",
        "category": "Attendance",
        "label": "Allow backdated attendance",
        "description": "Allow authorised staff to record attendance for an earlier date.",
        "value_type": "boolean",
        "default_value": False,
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 10,
        "is_active": False,
    },
    {
        "key": "attendance.lock_after_submission",
        "category": "Attendance",
        "label": "Lock attendance after submission",
        "description": "Prevent routine edits after an attendance register has been submitted.",
        "value_type": "boolean",
        "default_value": True,
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 20,
        "is_active": False,
    },
    {
        "key": "results.require_result_approval",
        "category": "Examinations",
        "label": "Require result approval",
        "description": "Require an authorised reviewer to approve marks before publication.",
        "value_type": "boolean",
        "default_value": True,
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 10,
    },
    {
        "key": "academics.promote_requires_fee_clearance",
        "category": "Academics",
        "label": "Require fee clearance before promotion",
        "description": "Flag fee clearance as a prerequisite in the student promotion workflow.",
        "value_type": "boolean",
        "default_value": False,
        "allowed_scopes": ["school"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 20,
    },
    {
        "key": "fees.allow_partial_payments",
        "category": "Finance",
        "label": "Allow partial fee payments",
        "description": "Allow a payment to be allocated across an outstanding fee balance in instalments.",
        "value_type": "boolean",
        "default_value": True,
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 10,
    },
    {
        "key": "fees.receipt_prefix",
        "category": "Finance",
        "label": "Receipt number prefix",
        "description": "Prefix used when generating new receipt numbers. Existing receipts are not renamed.",
        "value_type": "text",
        "default_value": "RCT",
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 20,
    },
    {
        "key": "notifications.parent_sms_enabled",
        "category": "Communications",
        "label": "Enable parent SMS notifications",
        "description": "Allow supported notification workflows to send SMS messages to parents.",
        "value_type": "boolean",
        "default_value": False,
        "allowed_scopes": ["school", "campus"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 10,
    },
    {
        "key": "workspace.show_ai_insights",
        "category": "Workspace",
        "label": "Show AI insights",
        "description": "Show AI-generated summaries when the relevant AI integration is configured.",
        "value_type": "boolean",
        "default_value": True,
        "allowed_scopes": ["school", "user"],
        "allowed_roles": ["admin", "headmaster", "teacher", "central_bursar"],
        "sort_order": 10,
        "is_active": True,
    },
    {
        "key": "workspace.default_landing",
        "category": "Workspace",
        "label": "Default landing page",
        "description": "Choose the first workspace page shown after signing in. Available destinations depend on installed apps.",
        "value_type": "choice",
        "default_value": "workspace",
        "choices": [
            {"value": "workspace", "label": "Workspace"},
            {"value": "students", "label": "Students"},
            {"value": "analytics", "label": "Analytics"},
        ],
        "allowed_scopes": ["school", "user"],
        "allowed_roles": ["admin", "headmaster", "teacher", "central_bursar"],
        "sort_order": 20,
    },
    {
        "key": "security.require_reason_for_financial_reversal",
        "category": "Security",
        "label": "Require a reason for financial reversals",
        "description": "Require staff to explain why a payment or financial transaction is being reversed.",
        "value_type": "boolean",
        "default_value": True,
        "allowed_scopes": ["school"],
        "allowed_roles": ["admin", "headmaster"],
        "sort_order": 10,
    },
]


def seed_settings(apps, schema_editor):
    Definition = apps.get_model("configcenter", "SettingDefinition")
    for item in SETTINGS:
        Definition.objects.update_or_create(key=item["key"], defaults=item)


class Migration(migrations.Migration):
    dependencies = [("configcenter", "0001_initial")]
    operations = [migrations.RunPython(seed_settings, migrations.RunPython.noop)]
