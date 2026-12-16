from django.db import migrations


def enable_hr_payroll_for_testing(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="hr-payroll").update(
        availability_status="available",
        description=(
            "School workforce management, employee records, contracts, leave, "
            "staff attendance, multi-currency payroll and accounting integration."
        ),
        tagline="Manage school employees and run USD and ZiG payroll workflows.",
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0024_unified_communication_centre")]

    operations = [
        migrations.RunPython(
            enable_hr_payroll_for_testing,
            migrations.RunPython.noop,
        ),
    ]
