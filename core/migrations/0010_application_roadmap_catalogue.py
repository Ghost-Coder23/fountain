from django.db import migrations, models


MODULES = [
    {
        "key": "library",
        "name": "Library",
        "app_label": "library",
        "category": "operations",
        "icon": "book-half",
        "description": "Library catalogue, acquisitions, circulation, reservations and overdue tracking.",
        "tagline": "Manage your school's physical and digital library.",
        "sort_order": 110,
    },
    {
        "key": "transport",
        "name": "Transport",
        "app_label": "transport",
        "category": "operations",
        "icon": "bus-front",
        "description": "School routes, vehicles, drivers, stops, student allocations and transport fees.",
        "tagline": "Coordinate school transport and student journeys.",
        "sort_order": 120,
    },
    {
        "key": "hostel",
        "name": "Hostel & Boarding",
        "app_label": "hostel",
        "category": "operations",
        "icon": "buildings",
        "description": "Boarding houses, rooms, bed allocation, resident registers, leave and roll calls.",
        "tagline": "Manage boarding life, accommodation and student welfare.",
        "sort_order": 130,
    },
    {
        "key": "lms",
        "name": "Learning Management System",
        "app_label": "lms",
        "category": "academic",
        "icon": "laptop",
        "description": "Digital courses, learning materials, assignments, quizzes, submissions and learner progress.",
        "tagline": "Extend classroom learning into a digital campus.",
        "sort_order": 140,
    },
    {
        "key": "assets-maintenance",
        "name": "Assets & Maintenance",
        "app_label": "assets",
        "category": "operations",
        "icon": "tools",
        "description": "Asset register, maintenance schedules, work orders and service history.",
        "tagline": "Track school assets and keep facilities maintained.",
        "sort_order": 150,
    },
    {
        "key": "canteen",
        "name": "Canteen & Meals",
        "app_label": "canteen",
        "category": "operations",
        "icon": "cup-hot",
        "description": "Meal plans, menus, meal sales, student meal accounts and kitchen operations.",
        "tagline": "Organise school meals and canteen operations.",
        "sort_order": 160,
    },
    {
        "key": "health",
        "name": "Health & Clinic",
        "app_label": "health",
        "category": "administration",
        "icon": "heart-pulse",
        "description": "Clinic visits, incident records, medication administration and student health follow-up.",
        "tagline": "Coordinate school clinic and student care records.",
        "sort_order": 170,
    },
    {
        "key": "hr-payroll",
        "name": "HR & Payroll",
        "app_label": "hr",
        "category": "administration",
        "icon": "people",
        "description": "Staff records, contracts, leave, attendance, payroll and payslips.",
        "tagline": "Manage the employee lifecycle and payroll.",
        "sort_order": 180,
    },
    {
        "key": "portals",
        "name": "Parent & Student Portal",
        "app_label": "portals",
        "category": "engagement",
        "icon": "person-vcard",
        "description": "Parent and student access to attendance, results, fees, announcements and learning.",
        "tagline": "Give families and learners a connected school portal.",
        "sort_order": 190,
    },
    {
        "key": "discipline",
        "name": "Discipline & Safeguarding",
        "app_label": "discipline",
        "category": "administration",
        "icon": "shield-check",
        "description": "Behaviour records, incidents, interventions, safeguarding referrals and follow-up.",
        "tagline": "Support student wellbeing and safe school operations.",
        "sort_order": 200,
    },
]


def seed_roadmap_modules(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDependency = apps.get_model("core", "ModuleDependency")
    created = {}
    for item in MODULES:
        module, _ = ModuleDefinition.objects.update_or_create(
            key=item["key"],
            defaults={
                **item,
                "version": "0.1.0",
                "availability_status": "planned",
                "is_core": False,
                "is_listed": True,
                "is_paid": False,
                "requires_subscription": False,
                "navigation": [],
                "features": [],
            },
        )
        created[item["key"]] = module
    for module_key in ("library", "transport", "hostel", "lms", "portals"):
        ModuleDependency.objects.get_or_create(
            module=created[module_key],
            dependency=ModuleDefinition.objects.get(key="students"),
        )
    ModuleDependency.objects.get_or_create(
        module=created["lms"],
        dependency=ModuleDefinition.objects.get(key="academics"),
    )
    for module_key, dependency_key in [
        ("assets-maintenance", "inventory"),
        ("canteen", "inventory"),
        ("health", "students"),
        ("discipline", "students"),
        ("hr-payroll", "accounting"),
    ]:
        ModuleDependency.objects.get_or_create(
            module=created[module_key],
            dependency=ModuleDefinition.objects.get(key=dependency_key),
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0009_extension_version_history")]
    operations = [
        migrations.AddField(
            model_name="moduledefinition",
            name="availability_status",
            field=models.CharField(
                choices=[("available", "Available"), ("in_development", "In development"), ("planned", "Planned")],
                default="available", help_text="Only available applications can be installed and activated by schools.",
                max_length=20,
            ),
        ),
        migrations.RunPython(seed_roadmap_modules, migrations.RunPython.noop),
    ]
