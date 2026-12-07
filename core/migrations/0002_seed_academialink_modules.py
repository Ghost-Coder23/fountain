from django.db import migrations


MODULES = [
    {
        "key": "students",
        "name": "Students",
        "app_label": "academics",
        "category": "academic",
        "icon": "users",
        "description": "Student profiles, admissions records and enrolments.",
        "is_core": True,
        "sort_order": 10,
    },
    {
        "key": "academics",
        "name": "Academics",
        "app_label": "academics",
        "category": "academic",
        "icon": "book-open",
        "description": "Academic years, terms, classes, streams and subjects.",
        "is_core": True,
        "sort_order": 20,
    },
    {
        "key": "attendance",
        "name": "Attendance",
        "app_label": "attendance",
        "category": "academic",
        "icon": "calendar-check",
        "description": "Student attendance and attendance reporting.",
        "sort_order": 30,
    },
    {
        "key": "examinations",
        "name": "Examinations and Results",
        "app_label": "results",
        "category": "academic",
        "icon": "graduation-cap",
        "description": "Assessments, marks, grading and report cards.",
        "sort_order": 40,
    },
    {
        "key": "fees",
        "name": "Fees",
        "app_label": "fees",
        "category": "finance",
        "icon": "wallet",
        "description": "Fee structures, invoices, payments and receipts.",
        "is_core": True,
        "sort_order": 50,
    },
    {
        "key": "reports",
        "name": "Reports and Analytics",
        "app_label": "reports",
        "category": "administration",
        "icon": "chart-no-axes-combined",
        "description": "School-wide operational and academic reporting.",
        "sort_order": 60,
    },
    {
        "key": "timetable",
        "name": "Timetable",
        "app_label": "timetable",
        "category": "academic",
        "icon": "calendar-days",
        "description": "Class timetables and lesson scheduling.",
        "sort_order": 70,
    },
    {
        "key": "inventory",
        "name": "Inventory",
        "app_label": "inventory",
        "category": "operations",
        "icon": "package",
        "description": "School stock, supplies and assets.",
        "sort_order": 80,
    },
    {
        "key": "communication",
        "name": "Communication",
        "app_label": "messaging",
        "category": "engagement",
        "icon": "messages-square",
        "description": "School messages and announcements.",
        "sort_order": 90,
    },
    {
        "key": "notifications",
        "name": "Notifications",
        "app_label": "notifications",
        "category": "engagement",
        "icon": "bell",
        "description": "System and school notifications.",
        "is_core": True,
        "sort_order": 100,
    },
]


def seed_modules(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    created = {}
    for item in MODULES:
        module, _ = ModuleDefinition.objects.update_or_create(
            key=item["key"],
            defaults={
                **item,
                "version": "1.0.0",
                "is_listed": True,
                "is_paid": False,
                "requires_subscription": False,
                "navigation": [],
            },
        )
        created[item["key"]] = module

    ModuleDependency = apps.get_model("core", "ModuleDependency")
    for module_key, dependency_key in [
        ("academics", "students"),
        ("attendance", "students"),
        ("examinations", "students"),
        ("examinations", "academics"),
        ("fees", "students"),
        ("timetable", "academics"),
    ]:
        ModuleDependency.objects.get_or_create(
            module=created[module_key], dependency=created[dependency_key]
        )


def unseed_modules(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    ModuleDefinition.objects.filter(key__in=[item["key"] for item in MODULES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_academialink_module_registry"),
    ]

    operations = [
        migrations.RunPython(seed_modules, unseed_modules),
    ]
