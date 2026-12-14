from django.db import migrations

# Marketplace copy is maintained centrally so every application has its own
# accurate purpose and workflow list. Keep the claims tied to implemented
# screens and existing module metadata; roadmap applications retain their
# separate availability status.
CATALOGUE = {
    "students": {
        "description": "Maintain the school's learner register from admission through enrolment and ongoing student record management.",
        "tagline": "One reliable record for every learner.",
        "features": ["Student directory and learner profiles", "Admission records and enrolment", "Class placement and student lifecycle records", "Parent and guardian links", "Searchable student records"],
    },
    "academics": {
        "description": "Configure the academic structure of the school, including years, terms, classes, streams, subjects and teacher assignments.",
        "tagline": "Organise the academic life of your school.",
        "features": ["Academic year and term setup", "Classes, streams and class levels", "Subject and class-subject configuration", "Teacher and subject assignments", "Student progression and school calendar"],
    },
    "attendance": {
        "description": "Record learner attendance and review attendance patterns by class, date and reporting period.",
        "tagline": "Keep track of every school day.",
        "features": ["Daily student attendance recording", "Class and date-based attendance views", "Attendance corrections and history", "Attendance summaries and reports"],
    },
    "examinations": {
        "description": "Manage assessment periods, learner marks, grading rules and academic results.",
        "tagline": "From assessment entry to learner results.",
        "features": ["Academic terms and assessment setup", "Result and mark entry", "Grade scales and grading", "Pending result approvals", "Learner report cards and result reporting"],
    },
    "fees": {
        "description": "Manage school fee structures, learner invoices, collections, payment allocations and receipts.",
        "tagline": "Clear fee records from billing to receipt.",
        "features": ["Fee structures and billing", "Student fee invoices", "Payment recording and allocation", "Receipts and learner statements", "Outstanding balance visibility"],
    },
    "reports": {
        "description": "Build and review operational, academic and financial reports using the data available to the signed-in user.",
        "tagline": "Turn school records into useful information.",
        "features": ["Central reports dashboard", "Configurable report builder", "Reusable report layouts", "Attendance and financial report access", "Role-aware report data access"],
    },
    "timetable": {
        "description": "Prepare and manage lesson timetables around the school's classes, subjects and teachers.",
        "tagline": "Bring the school day into a clear schedule.",
        "features": ["Timetable classes and subjects", "Teacher scheduling records", "Timetable creation and management", "Timetable overview"],
    },
    "inventory": {
        "description": "Maintain school stock and item records and monitor stock-related operations.",
        "tagline": "Know what the school holds and uses.",
        "features": ["School inventory dashboard", "Stock item register", "Stocktake records", "Stock movement visibility"],
    },
    "communication": {
        "description": "Support school communication through internal messages and announcements.",
        "tagline": "Keep school conversations connected.",
        "features": ["School message inbox and conversations", "Internal communication workflows", "School announcement access"],
    },
    "notifications": {
        "description": "Give users a central place to review notifications and school announcements.",
        "tagline": "Important school updates in one place.",
        "features": ["Personal notification list", "School announcements", "Read and review notification activity"],
    },
    "audit": {
        "description": "Review an attributable history of important school activity, access changes and operational actions.",
        "tagline": "Know what changed, who changed it and when.",
        "features": ["Append-only activity history", "User, campus and module attribution", "Search and date/action filters", "Sensitive value redaction"],
    },
    "library": {
        "description": "Manage the school library catalogue and circulation of books to learners.",
        "tagline": "Organise books, loans and returns.",
        "features": ["School book catalogue", "Campus-level copy tracking", "Student issue and return register", "Overdue loan tracking"],
    },
    "hostel": {
        "description": "Coordinate boarding accommodation and resident administration across school boarding facilities.",
        "tagline": "Manage boarding accommodation and daily routines.",
        "features": ["Boarding house and building records", "Rooms and bed management", "Student residence allocations", "Roll calls and leave passes", "Visitor and welfare incident records"],
    },
    "lms": {
        "description": "Deliver class-linked digital courses with structured lessons, learning resources and assignment workflows.",
        "tagline": "Extend classroom learning into a digital campus.",
        "features": ["Class and subject-linked courses", "Sequenced lessons and learning resources", "Published assignments and due dates", "Student submissions and teacher grading", "Learner course progress tracking"],
    },
    "transport": {
        "description": "Coordinate school transport operations, student route allocations, daily trips, vehicle upkeep and transport fees.",
        "tagline": "Coordinate school transport and student journeys.",
        "features": ["School-scoped drivers, vehicles, routes and stops", "Effective-dated student route allocations", "Daily trip sheets and pickup/drop-off records", "Vehicle maintenance and incident registers", "Transport fee schedules and fee integration"],
    },
    "assets-maintenance": {
        "description": "Keep a register of school assets and coordinate maintenance work and service history.",
        "tagline": "Track school assets and maintenance work.",
        "features": ["School asset register", "Maintenance schedules", "Work order records", "Asset service history"],
    },
    "canteen": {
        "description": "Organise school meal menus and prices, record canteen sales and monitor meal account activity.",
        "tagline": "Manage school meals and canteen sales.",
        "features": ["Campus-scoped menu and pricing", "Student and walk-in meal sales", "Payment method register", "Daily sales totals", "Student meal account records"],
    },
    "health": {
        "description": "Maintain school clinic and student care records with appropriate access restrictions.",
        "tagline": "Coordinate school clinic and student care.",
        "features": ["Student clinic visit records", "Health incident documentation", "Medication administration records", "Student health follow-up"],
    },
    "hr-payroll": {
        "description": "Manage employee records and core HR workflows. Payroll capabilities are still being completed and reviewed.",
        "tagline": "Manage the employee lifecycle with controlled payroll workflows.",
        "features": ["Employee directory and profiles", "Departments and job positions", "Employment contracts", "Leave and staff attendance records", "Payroll periods, runs and payslips — in development"],
    },
    "portals": {
        "description": "Provide parents and learners with access to school information permitted by their linked account and role.",
        "tagline": "Connect families and learners to school information.",
        "features": ["Parent access to linked learner records", "Student access to own school information", "Attendance and results visibility", "Fees and announcement access where permitted"],
    },
    "discipline": {
        "description": "Record and manage student discipline cases, interventions and follow-up with restricted access.",
        "tagline": "Support student wellbeing and safe school operations.",
        "features": ["Restricted discipline case register", "Student and campus validation", "Intervention and follow-up tracking", "Case resolution workflow"],
    },
    "ai": {
        "description": "Help authorised school users understand school information through AI-assisted questions, report explanations and recommendations.",
        "tagline": "Understand your school data with AI.",
        "features": ["Owner-authorised AI chat", "School data and report explanations", "Central report generation", "Recommendation-only assistance; people remain in control"],
    },
    "access-control": {
        "description": "Control school users, roles, application visibility, action permissions and campus assignments.",
        "tagline": "Decide who can see and do what across your school.",
        "features": ["School user and role management", "Application visibility by role", "Read, create, edit, delete, approve and export permissions", "Campus assignment management", "Access-control overview"],
    },
    "basic-finance": {
        "description": "Simple school income, expenses, fee visibility and a searchable cashbook for everyday finance work.",
        "tagline": "Everyday school finances, made simple.",
        "features": ["Simple income and expense capture", "Searchable cashbook and transaction history", "Student fee balance visibility", "Currency and date filters", "Campus-aware transaction records"],
    },
    "accounting": {
        "description": "Professional double-entry accounting with a chart of accounts, journals, general ledger, financial statements and reconciliation controls.",
        "tagline": "Complete double-entry accounting.",
        "features": ["Chart of accounts and control accounts", "Balanced double-entry journals", "General ledger and trial balance", "Profit and loss and statement of financial position", "Manual bank and cash reconciliation", "Supplier records and bills", "Auditable reversals and fee transaction integration"],
    },
}

def populate_catalogue(apps, schema_editor):
    ModuleDefinition = apps.get_model("core", "ModuleDefinition")
    for key, values in CATALOGUE.items():
        ModuleDefinition.objects.filter(key=key).update(**values)


class Migration(migrations.Migration):
    dependencies = [("core", "0022_transport_available")]
    operations = [migrations.RunPython(populate_catalogue, migrations.RunPython.noop)]
