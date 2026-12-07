from django.db import migrations

MODULES = [
    {"key": "basic-finance", "name": "Basic Finance", "app_label": "finance", "category": "finance", "icon": "wallet", "description": "Straightforward school income, expenses, cashbooks and financial summaries without requiring accounting expertise.", "tagline": "Everyday school finances, made simple", "sort_order": 52, "features": ["Income and expense recording", "Student fee collection overview", "Cash and bank tracking", "Simple financial summaries", "Campus-aware transaction records"]},
    {"key": "accounting", "name": "Full Accounting", "app_label": "finance", "category": "finance", "icon": "calculator", "description": "Professional double-entry accounting with a chart of accounts, journals, general ledger, trial balance and controlled reversals.", "tagline": "Complete double-entry accounting", "sort_order": 53, "features": ["Chart of accounts", "Double-entry journals", "General ledger", "Trial balance", "Audit-ready reversals", "Fee invoice and payment posting"]},
]


def seed(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    for item in MODULES:
        ModuleDefinition.objects.update_or_create(key=item["key"], defaults={
            **item, "version": "1.0.0", "is_listed": True, "is_core": False,
            "is_paid": False, "requires_subscription": False, "navigation": [],
            "publisher": "BC Labs", "is_featured": True,
        })


def unseed(apps, schema_editor):
    apps.get_model("core", "ModuleDefinition").objects.filter(key__in=[m["key"] for m in MODULES]).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0005_seed_audit_trail"), ("finance", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
