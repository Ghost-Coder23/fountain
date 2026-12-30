"""One description of every application's pages, shared by the home page and sidebar.

Links are only offered when the signed-in person can open them, so nobody is
shown a menu item that ends in an access-denied page.
"""
from django.urls import NoReverseMatch, reverse

from core.navigation import NavigationGate

# (label, route name, icon)
APP_NAVIGATION = {
    "students": [
        ("Student directory", "academics:student_list", "people"),
        ("Admissions", "academics:admission_list", "person-plus"),
        ("Enrol student", "academics:student_add", "person-check"),
        ("Parents & guardians", "academics:parent_list", "person-hearts"),
    ],
    "portals": [("Parent & Student Portal", "workspace", "house-heart")],
    "academics": [
        ("Academic management", "academics:management_dashboard", "mortarboard"),
        ("Academic years", "academics:academic_year_list", "calendar3"),
        ("Terms", "results:term_list", "calendar-range"),
        ("Classes & streams", "academics:class_section_list", "collection"),
        ("Class levels", "academics:class_level_list", "diagram-3"),
        ("Subjects", "academics:subject_list", "book"),
        ("Subject offerings", "academics:class_subject_offerings", "journal-bookmark"),
        ("Subject combinations", "academics:subject_combinations", "layers"),
        ("School calendar", "academics:academic_calendar", "calendar-event"),
        ("Student progression", "academics:student_progression", "graph-up-arrow"),
        ("Teachers", "academics:teacher_list", "person-workspace"),
        ("Teacher assignments", "academics:teacher_assignment_list", "clipboard2-check"),
    ],
    "attendance": [
        ("Attendance overview", "attendance:home", "calendar-check"),
        ("Attendance reports", "attendance:report", "clipboard-data"),
    ],
    "examinations": [
        ("Enter results", "results:result_entry", "pencil-square"),
        ("Pending approvals", "results:pending_approvals", "hourglass-split"),
        ("Class results", "results:class_results", "list-ol"),
        ("Terms", "results:term_list", "calendar-range"),
        ("Grade scales", "results:grade_scale_list", "award"),
        ("Assessment components", "results:assessment_component_list", "sliders2"),
        ("Report Builder", "reports:builder", "file-earmark-bar-graph"),
        ("Report layouts", "reports:layouts", "layout-text-window"),
    ],
    "fees": [
        ("Fees overview", "fees:home", "cash-coin"),
        ("Invoices", "fees:invoice_list", "receipt"),
        ("Fee structures", "fees:structure_list", "list-check"),
        ("Transport fees", "transport:fee_schedules", "bus-front"),
        ("Expenses", "fees:expense_list", "wallet2"),
    ],
    "basic-finance": [
        ("Finance overview", "finance:basic_dashboard", "calculator"),
        ("Cashbook", "finance:basic_transactions", "journal-text"),
        ("Record transaction", "finance:simple_transaction", "plus-circle"),
    ],
    "accounting": [
        ("Accounting overview", "finance:accounting_dashboard", "bank"),
        ("Chart of accounts", "finance:accounts", "diagram-3"),
        ("Journal entries", "finance:journals", "journal-richtext"),
        ("Trial balance", "finance:trial_balance", "list-columns"),
        ("Financial statements", "finance:financial_reports", "file-earmark-spreadsheet"),
        ("Bank reconciliation", "finance:bank_reconciliation", "arrow-left-right"),
        ("Suppliers", "finance:suppliers", "truck"),
        ("Supplier bills", "finance:supplier_bills", "file-earmark-text"),
        ("Tax settings", "finance:tax_settings", "percent"),
        ("Tax report", "finance:tax_report", "file-earmark-bar-graph"),
        ("Opening balances", "finance:opening_balances", "box-arrow-in-down"),
        ("Accounting periods", "finance:accounting_periods", "calendar2-range"),
    ],
    "timetable": [
        ("Timetable overview", "timetable:dashboard", "calendar-week"),
        ("Subjects", "timetable:subjects", "book"),
        ("Teachers", "timetable:teachers", "person-workspace"),
        ("Classes", "timetable:classes", "collection"),
        ("Timetables", "timetable:timetables", "calendar2-week"),
    ],
    "inventory": [
        ("Inventory overview", "inventory:dashboard", "boxes"),
        ("Stocktakes", "inventory:stocktakes", "clipboard2-check"),
        ("Add stock item", "inventory:add_item", "plus-circle"),
    ],
    "library": [
        ("Library overview", "library:dashboard", "book-half"),
        ("Book catalogue", "library:books", "bookshelf"),
        ("Loans", "library:loans", "journal-arrow-up"),
        ("Reservations", "library:reservations", "bookmark-star"),
        ("Suppliers", "library:suppliers", "truck"),
        ("Acquisitions", "library:purchase_orders", "bag-check"),
        ("Library policy", "library:policy", "sliders"),
    ],
    "lms": [("Learning overview", "lms:dashboard", "mortarboard")],
    "canteen": [
        ("Canteen overview", "canteen:dashboard", "cup-hot"),
        ("Menu", "canteen:menu", "menu-button-wide"),
        ("Sales", "canteen:sales", "cart-check"),
        ("Meal accounts", "canteen:meal_accounts", "credit-card-2-front"),
    ],
    "discipline": [
        ("Discipline overview", "discipline:dashboard", "shield-check"),
        ("Record a case", "discipline:case_add", "clipboard-plus"),
    ],
    "transport": [
        ("Transport overview", "transport:dashboard", "signpost-split"),
        ("Routes & stops", "transport:routes", "map"),
        ("Vehicles", "transport:vehicles", "truck-front"),
        ("Drivers", "transport:drivers", "person-vcard"),
        ("Student allocations", "transport:allocations", "person-lines-fill"),
        ("Daily runs", "transport:runs", "calendar2-check"),
        ("Transport fees", "transport:fee_schedules", "cash-coin"),
        ("Maintenance", "transport:maintenance", "wrench-adjustable"),
        ("Incidents", "transport:incidents", "exclamation-triangle"),
    ],
    "hostel": [
        ("Hostel overview", "hostel:dashboard", "house-gear"),
        ("Boarding houses", "hostel:buildings", "house"),
        ("Rooms & beds", "hostel:rooms", "grid-3x3-gap"),
        ("Resident register", "hostel:allocations", "person-badge"),
        ("Roll calls", "hostel:roll_calls", "clipboard-check"),
        ("Leave passes", "hostel:leave_passes", "door-open"),
        ("Visitors", "hostel:visitors", "person-vcard"),
        ("Inspections", "hostel:inspections", "clipboard2-pulse"),
        ("Welfare incidents", "hostel:incidents", "heart-pulse"),
    ],
    "audit": [("Audit Trail", "audittrail:dashboard", "clipboard2-data")],
    "communication": [("Communication Centre", "messaging:list", "chat-dots")],
    "notifications": [
        ("Notifications", "notifications:list", "bell"),
        ("Announcements", "notifications:announcements", "megaphone"),
    ],
    "reports": [
        ("Reports overview", "reports:dashboard", "bar-chart-line"),
        ("Report Builder", "reports:builder", "file-earmark-bar-graph"),
        ("Report layouts", "reports:layouts", "layout-text-window"),
        ("Attendance reports", "attendance:report", "clipboard-data"),
        ("Financial statements", "finance:financial_reports", "file-earmark-spreadsheet"),
    ],
    "ai": [("AI Assistant", "ai:assistant", "stars")],
    "access-control": [("Access Control", "access_control", "shield-lock")],
    "assets-maintenance": [
        ("Assets overview", "assets:dashboard", "boxes"),
        ("Register asset", "assets:asset_create", "plus-circle"),
        ("Maintenance requests", "assets:work_order_create", "wrench"),
        ("Preventive maintenance", "assets:schedule_create", "calendar-clock"),
    ],
    "hr-payroll": [
        ("HR overview", "hr:dashboard", "speedometer2"),
        ("Employees", "hr:employee_list", "people"),
        ("Departments", "hr:department_list", "diagram-3"),
        ("Positions", "hr:position_list", "briefcase"),
        ("Employment contracts", "hr:contract_list", "file-earmark-text"),
        ("Leave management", "hr:leave_list", "calendar2-heart"),
        ("Staff attendance", "hr:staff_attendance_list", "calendar-check"),
        ("Overtime requests", "hr:overtime_list", "clock-history"),
        ("Loans & advances", "hr:loan_list", "cash-stack"),
        ("Payroll periods", "hr:payroll_period_list", "calendar2-range"),
        ("Payroll runs", "hr:payroll_run_list", "cash-coin"),
        ("Statutory rules", "hr:statutory_rule_list", "percent"),
        ("Exchange rates", "hr:exchange_rate_list", "currency-exchange"),
        ("Accounting mapping", "hr:payroll_accounting_mapping", "signpost-split"),
        ("School calendar", "hr:payroll_calendar", "calendar-event"),
    ],
}

PORTAL_ROLES = frozenset({"parent", "student"})
# Learners and parents reach these through their own records, not staff pages.
PORTAL_HIDDEN_APPS = frozenset({
    "students", "academics", "attendance", "examinations", "fees", "reports",
    "timetable", "portals",
})


def _gate(request, school, membership):
    """Reuse one gate, and the answers it has already worked out, per request."""
    gate = getattr(request, "_navigation_gate", None)
    if gate is None or gate.school != school or gate.user != request.user:
        gate = NavigationGate(user=request.user, school=school, membership=membership)
        request._navigation_gate = gate
    return gate


def can_open_route(request, school, membership, route_name):
    """Return whether this person can open a menu destination."""
    return _gate(request, school, membership).can_open(route_name)


def app_links(request, school, membership, module_key):
    """Return the openable pages of one application, its landing page first.

    An application whose own pages are all closed to this person has no links,
    even if some of its shortcuts lead to pages they can open elsewhere.
    """
    if (
        membership is not None and membership.role in PORTAL_ROLES
        and not request.user.is_superuser and module_key in PORTAL_HIDDEN_APPS
    ):
        return []
    entries = APP_NAVIGATION.get(module_key, [])
    gate = _gate(request, school, membership)
    home = gate.home_url(module_key, [(label, route_name) for label, route_name, _icon in entries])
    if home is None:
        return []
    links = []
    for label, route_name, icon in entries:
        try:
            if gate.can_open(route_name):
                links.append({"label": label, "url": reverse(route_name), "icon": icon})
        except NoReverseMatch:
            continue
    return sorted(links, key=lambda link: link["url"] != home)
