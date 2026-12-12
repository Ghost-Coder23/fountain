from django.db import migrations


def register_hr_payroll(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.update_or_create(
        key="hr-payroll",
        defaults={
            "name": "HR & Payroll",
            "description": "Employee records, contracts, leave, staff attendance and Zimbabwe-compliant payroll.",
            "app_label": "hr",
            "category": "administration",
            "icon": "users",
            "version": "0.1.0",
            "availability_status": "in_development",
            "is_core": False,
            "is_listed": True,
            "is_paid": False,
            "requires_subscription": False,
            "sort_order": 180,
            "navigation": [
                {"label": "HR overview", "url_name": "hr:dashboard"},
                {"label": "Employees", "url_name": "hr:employee_list"},
                {"label": "Departments", "url_name": "hr:department_list"},
                {"label": "Positions", "url_name": "hr:position_list"},
                {"label": "Employment contracts", "url_name": "hr:contract_list"},
            ],
            "tagline": "Manage the employee lifecycle and payroll.",
            "publisher": "BC Labs",
            "features": [
                "Employee directory and profiles",
                "Departments and job positions",
                "Multi-campus employee assignments",
                "Employment contracts in USD and ZiG",
                "Zimbabwe PAYE, NSSA and education NEC compliance engine (in development)",
            ],
            "is_featured": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0020_access_control_module")]
    operations = [migrations.RunPython(register_hr_payroll, migrations.RunPython.noop)]
