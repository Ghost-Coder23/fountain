"""Context processors for the AcademiaLink workspace shell."""
from django.urls import NoReverseMatch, reverse

from schools.models import CampusUserAssignment, SchoolUser, School
from core.models import ModuleDefinition, SchoolModule
from core.permissions import has_school_permission
from core.services import user_can_access_module


MODULE_NAVIGATION = {
    "students": [("Student directory", "academics:student_list"), ("Admissions", "academics:admission_list"), ("Enrol student", "academics:student_add")],
    "academics": [("Academic management", "academics:management_dashboard"), ("Academic years", "academics:academic_year_list"), ("Classes & streams", "academics:class_section_list"), ("Class levels", "academics:class_level_list"), ("Subjects", "academics:subject_list"), ("Teachers", "academics:teacher_list"), ("Teacher assignments", "academics:teacher_assignment_list"), ("School calendar", "academics:academic_calendar")],
    "attendance": [("Attendance overview", "attendance:home"), ("Attendance reports", "attendance:report")],
    "examinations": [("Enter results", "results:result_entry"), ("Pending approvals", "results:pending_approvals"), ("Terms", "results:term_list"), ("Grade scales", "results:grade_scale_list")],
    "fees": [("Fees overview", "fees:home"), ("Invoices", "fees:invoice_list"), ("Fee structures", "fees:structure_list"), ("Expenses", "fees:expense_list")],
    "basic-finance": [("Basic Accounting", "finance:basic_dashboard"), ("Cashbook", "finance:basic_transactions"), ("Record transaction", "finance:simple_transaction")],
    "accounting": [("Accounting overview", "finance:accounting_dashboard"), ("Chart of accounts", "finance:accounts"), ("Journal entries", "finance:journals"), ("Trial balance", "finance:trial_balance"), ("Financial statements", "finance:financial_reports"), ("Bank reconciliation", "finance:bank_reconciliation"), ("Suppliers", "finance:suppliers"), ("Supplier bills", "finance:supplier_bills"), ("Tax settings", "finance:tax_settings"), ("Tax report", "finance:tax_report"), ("Opening balances", "finance:opening_balances"), ("Accounting periods", "finance:accounting_periods")],
    "timetable": [("Timetable overview", "timetable:dashboard"), ("Subjects", "timetable:subjects"), ("Teachers", "timetable:teachers"), ("Classes", "timetable:classes"), ("Timetables", "timetable:timetables")],
    "inventory": [("Inventory overview", "inventory:dashboard"), ("Stocktakes", "inventory:stocktakes"), ("Add stock item", "inventory:add_item")],
    "library": [("Library overview", "library:dashboard"), ("Book catalogue", "library:books"), ("Loans", "library:loans"), ("Reservations", "library:reservations"), ("Library policy", "library:policy")],
    "lms": [("Learning overview", "lms:dashboard")],
    "canteen": [("Canteen overview", "canteen:dashboard"), ("Menu", "canteen:menu"), ("Sales", "canteen:sales")],
    "discipline": [("Discipline overview", "discipline:dashboard"), ("Record a case", "discipline:case_add")],
    "reports": [("Reports overview", "reports:dashboard"), ("Report Builder", "reports:builder"), ("Report layouts", "reports:layouts")],
    "ai": [("AI Assistant", "ai:assistant")],
    "audit": [("Audit Trail", "audittrail:dashboard")],
    "communication": [("Messages", "messaging:list")],
    "notifications": [("Notifications", "notifications:list"), ("Announcements", "notifications:announcements")],
    "transport": [("Transport overview", "transport:dashboard"), ("Routes & stops", "transport:routes"), ("Vehicles", "transport:vehicles"), ("Drivers", "transport:drivers"), ("Student allocations", "transport:allocations")],
    "hostel": [("Hostel overview", "hostel:dashboard"), ("Boarding houses", "hostel:buildings"), ("Rooms & beds", "hostel:rooms"), ("Resident register", "hostel:allocations")],
}


NAV_ICONS = {
    "Dashboard": "speedometer2", "Student directory": "people", "Admissions": "person-plus",
    "Enrol student": "person-check", "Academic management": "mortarboard", "Academic years": "calendar3",
    "Terms": "calendar-range", "Classes & streams": "collection", "Class levels": "diagram-3",
    "Subjects": "book", "Subject offerings": "journal-bookmark", "Subject combinations": "layers",
    "School calendar": "calendar-event", "Student progression": "graph-up-arrow", "Teachers": "person-workspace",
    "Teacher assignments": "clipboard2-check", "Attendance overview": "calendar-check",
    "Attendance reports": "clipboard-data", "Enter results": "pencil-square", "Pending approvals": "hourglass-split",
    "Grade scales": "award", "Report Builder": "file-earmark-bar-graph", "Report layouts": "layout-text-window",
    "Fees overview": "cash-coin", "Invoices": "receipt", "Fee structures": "list-check", "Expenses": "wallet2",
    "Basic Accounting": "calculator", "Cashbook": "journal-text", "Record transaction": "plus-circle",
    "Accounting overview": "bank", "Chart of accounts": "diagram-3", "Journal entries": "journal-richtext",
    "Library overview": "book-half", "Book catalogue": "bookshelf", "Loans": "journal-arrow-up", "Reservations": "bookmark-star",
    "Library policy": "sliders", "Learning overview": "mortarboard", "Canteen overview": "cup-hot", "Menu": "menu-button-wide",
    "Sales": "cart-check", "Discipline overview": "shield-check", "Record a case": "clipboard-plus", "Audit Trail": "clipboard2-data",
    "Daily runs": "calendar2-check", "Maintenance": "wrench-adjustable", "Incidents": "exclamation-triangle",
    "Roll calls": "clipboard-check", "Leave passes": "door-open", "Visitors": "person-badge", "Inspections": "clipboard2-pulse",
    "Welfare incidents": "heart-pulse", "Stocktakes": "clipboard2-check", "Add stock item": "box-seam",
    "Trial balance": "balance-scale", "Financial statements": "file-earmark-spreadsheet",
    "Bank reconciliation": "arrow-left-right", "Suppliers": "truck", "Supplier bills": "file-earmark-text",
    "Tax settings": "percent", "Tax report": "file-earmark-bar-graph", "Opening balances": "box-arrow-in-down",
    "Accounting periods": "calendar2-range", "Timetable overview": "calendar-week", "Timetables": "calendar2-week",
    "Inventory overview": "boxes", "Transport overview": "signpost-split", "Routes & stops": "map", "Vehicles": "truck-front", "Drivers": "person-vcard", "Student allocations": "person-lines-fill", "Hostel overview": "house-gear", "Boarding houses": "house", "Rooms & beds": "grid-3x3-gap", "Resident register": "person-badge", "Messages": "chat-dots", "Notifications": "bell", "Announcements": "megaphone", "AI Assistant": "stars", "Settings": "gear",
}


def school_context(request):
    """Expose school identity, role and authorised app navigation everywhere."""
    school = School.objects.first()
    membership = None
    school_role = ""
    sidebar_modules = []

    if school and request.user.is_authenticated:
        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        if membership:
            school_role = membership.role

        installations = {
            item.module_id: item
            for item in SchoolModule.objects.filter(
                school=school, is_installed=True, is_enabled=True
            ).select_related("module")
        }
        can_manage = request.user.is_superuser or school_role in {"admin", "headmaster"}
        for module in ModuleDefinition.objects.filter(is_listed=True):
            installation = installations.get(module.pk)
            if not installation or not installation.has_valid_entitlement:
                continue
            allowed_roles = installation.allowed_roles
            if can_manage:
                can_access = True
            elif membership is None:
                can_access = False
            else:
                permission_module = {
                    "timetable": "academics",
                    "notifications": "communication",
                    "audit": "users",
                }.get(module.key, module.key)
                can_access = (
                    (not allowed_roles or school_role in allowed_roles)
                    and user_can_access_module(
                        user=request.user, school=school, module_key=module.key
                    )
                    and has_school_permission(
                        request.user, permission_module, "read", school
                    )
                )
            if not can_access:
                continue
            children = []
            used_icons = {module.icon} if module.icon else set()
            fallback_icons = ["circle", "bookmark", "record-circle", "dot", "asterisk", "diamond"]
            for label, route_name in MODULE_NAVIGATION.get(module.key, []):
                try:
                    icon = NAV_ICONS.get(label, "circle")
                    if icon in used_icons:
                        icon = next((candidate for candidate in fallback_icons if candidate not in used_icons), "circle")
                    used_icons.add(icon)
                    children.append({"label": label, "url": reverse(route_name), "icon": icon})
                except NoReverseMatch:
                    continue
            module_settings_url = reverse("configcenter:module_settings", kwargs={"module_key": module.key})
            settings_icon = "gear" if "gear" not in used_icons else next((candidate for candidate in fallback_icons if candidate not in used_icons), "circle")
            children.append({"label": "Settings", "url": module_settings_url, "icon": settings_icon})
            # The top-level application link is already its overview/landing
            # page. Do not repeat that same destination as the first submenu item.
            module_home_url = children[0]["url"] if children else "/apps/"
            child_links = [child for child in children if child["url"] != module_home_url]
            sidebar_modules.append({
                "module": module,
                "children": child_links,
                "url": module_home_url,
            })

    active_module_key = ""
    match = getattr(request, "resolver_match", None)
    namespace = getattr(match, "namespace", "") if match else ""
    path = request.path
    if namespace == "configcenter" and match and match.kwargs.get("module_key"):
        active_module_key = match.kwargs["module_key"]
    elif namespace == "finance":
        active_module_key = "accounting" if path.startswith("/finance/accounting/") else "basic-finance" if path.startswith("/finance/basic/") else ""
    elif namespace == "fees":
        active_module_key = "fees"
    elif namespace == "academics":
        active_module_key = "students" if path.startswith(("/academics/students/", "/academics/admissions/")) else "academics"
    elif namespace == "attendance":
        active_module_key = "attendance"
    elif namespace == "results":
        active_module_key = "examinations"
    elif namespace == "timetable":
        active_module_key = "timetable"
    elif namespace == "inventory":
        active_module_key = "inventory"
    elif namespace == "transport":
        active_module_key = "transport"
    elif namespace == "hostel":
        active_module_key = "hostel"
    elif namespace == "ai":
        active_module_key = "ai"
    elif namespace == "library":
        active_module_key = "library"
    elif namespace == "lms":
        active_module_key = "lms"
    elif namespace == "canteen":
        active_module_key = "canteen"
    elif namespace == "discipline":
        active_module_key = "discipline"
    elif namespace in {"messaging", "communications"}:
        active_module_key = "communication"
    elif namespace == "notifications":
        active_module_key = "notifications"
    elif namespace in {"analytics", "reports"}:
        active_module_key = "reports"
    elif namespace == "audittrail":
        active_module_key = "audit"

    active_sidebar_module = next(
        (item for item in sidebar_modules if item["module"].key == active_module_key), None
    )
    if active_sidebar_module:
        sidebar_modules = [active_sidebar_module]

    return {
        "school": school,
        "current_school": school,
        "school_role": school_role,
        "sidebar_modules": sidebar_modules,
        "active_sidebar_module": active_sidebar_module,
        "active_sidebar_module_key": active_module_key,
    }
