from django.db import migrations


def rename_basic_finance(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="basic-finance").update(
        name="Basic Accounting",
        description="Straightforward income, expense and cashbook management with school fee visibility, backed by the shared accounting ledger.",
        tagline="Everyday accounting, without the complexity",
        features=[
            "Simple income and expense recording",
            "Searchable cashbook and transaction history",
            "Student fee balance visibility",
            "Currency and date filters",
            "Campus-aware entries for bursars",
            "Shared accounting ledger foundation",
        ],
    )


def restore_basic_finance_name(apps, schema_editor):
    apps.get_model("core", "ModuleDefinition").objects.filter(
        key="basic-finance"
    ).update(name="Basic Finance")


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0009_extension_version_history"),
    ]

    operations = [
        migrations.RunPython(rename_basic_finance, restore_basic_finance_name),
    ]
