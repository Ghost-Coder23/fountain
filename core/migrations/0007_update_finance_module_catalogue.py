from django.db import migrations


def update_finance_catalogue(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="basic-finance").update(
        description="Simple school income, expenses, fee visibility and a searchable cashbook for everyday finance work.",
        tagline="Everyday school finances, made simple",
        features=[
            "Simple income and expense capture",
            "Searchable cashbook and transaction history",
            "Student fee balance visibility",
            "Currency and date filters",
            "Campus-aware entries created by campus bursars",
            "Shared ledger records without exposing accounting complexity",
        ],
        sort_order=52,
    )
    ModuleDefinition.objects.filter(key="accounting").update(
        description="Professional double-entry accounting with a chart of accounts, journals, general ledger, financial statements and reconciliation controls.",
        tagline="Complete double-entry accounting",
        features=[
            "Chart of accounts and control accounts",
            "Balanced double-entry journals",
            "General ledger and trial balance",
            "Profit and loss and statement of financial position",
            "Manual bank and cash reconciliation",
            "Supplier records, bills and payment tracking",
            "Auditable reversals and fee transaction integration",
            "Currency-specific reporting",
        ],
        sort_order=53,
    )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_seed_finance_modules"),
        ("finance", "0005_backfill_legacy_expenses"),
    ]
    operations = [migrations.RunPython(update_finance_catalogue, noop_reverse)]
