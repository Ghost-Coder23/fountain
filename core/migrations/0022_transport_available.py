from django.db import migrations


def make_transport_available(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="transport").update(
        availability_status="available",
        version="1.0.0",
        navigation=[
            {"label": "Overview", "url": "/transport/"},
            {"label": "Drivers", "url": "/transport/drivers/"},
            {"label": "Vehicles", "url": "/transport/vehicles/"},
            {"label": "Routes & stops", "url": "/transport/routes/"},
            {"label": "Student allocations", "url": "/transport/allocations/"},
            {"label": "Daily trip sheets", "url": "/transport/runs/"},
            {"label": "Maintenance", "url": "/transport/maintenance/"},
            {"label": "Incidents", "url": "/transport/incidents/"},
            {"label": "Transport fees", "url": "/transport/fees/"},
        ],
        features=[
            "School-scoped drivers, vehicles, routes and stops",
            "Effective-dated student route allocations",
            "Daily trip lifecycle and pickup/drop-off register",
            "Vehicle maintenance schedules and completion records",
            "Route-linked incident register and escalation",
            "Guardian journey notifications",
            "Effective-dated transport fee schedules and prorated Fees invoices",
            "Campus and action-level permission controls",
        ],
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0021_hr_payroll_in_development"),
        ("transport", "0004_transport_fees"),
    ]

    operations = [
        migrations.RunPython(make_transport_available, migrations.RunPython.noop),
    ]
