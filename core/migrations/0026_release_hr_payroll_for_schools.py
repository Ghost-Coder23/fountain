from django.db import migrations


def release_hr_payroll_catalogue(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key="hr-payroll").update(
        availability_status="available",
        description=(
            "School workforce management covering employee records, departments, "
            "positions, contracts, leave, staff attendance, configurable payroll "
            "workflows and accounting integration. Payroll statutory rules must be "
            "verified and approved by the school before live processing."
        ),
        tagline="Manage school employees and configure controlled payroll workflows.",
        features=[
            "Employee directory, profiles and multi-campus assignments",
            "Departments, positions and employment contracts",
            "Leave requests, approvals and leave balances",
            "Staff attendance, overtime and employee loans",
            "USD and ZiG payroll periods, runs, review and approval workflows",
            "Payslips, payment batches and accounting integration",
            "Effective-dated payroll rules and exchange-rate configuration",
            "Audit history for sensitive payroll decisions",
        ],
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0025_enable_hr_payroll_testing")]

    operations = [
        migrations.RunPython(
            release_hr_payroll_catalogue,
            migrations.RunPython.noop,
        ),
    ]
