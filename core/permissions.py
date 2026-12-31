"""Granular school-level permission checks for AcademiaLink."""
from functools import wraps
from django.core.exceptions import PermissionDenied

MODULES = [
    {"key":"students","label":"Students"},
    {"key":"academics","label":"Academics"},
    {"key":"timetable","label":"Timetable"},
    {"key":"attendance","label":"Attendance"},
    {"key":"examinations","label":"Examinations"},
    {"key":"fees","label":"Fees"},
    {"key":"basic-finance","label":"Basic Accounting"},
    {"key":"accounting","label":"Full Accounting"},
    {"key":"library","label":"Library"},
    {"key":"lms","label":"Learning Management System"},
    {"key":"hostel","label":"Hostel & Boarding"},
    {"key":"transport","label":"Transport"},
    {"key":"canteen","label":"Canteen & Meals"},
    {"key":"discipline","label":"Discipline & Safeguarding"},
    {"key":"inventory","label":"Inventory"},
    {"key":"assets-maintenance","label":"Assets & Maintenance"},
    {"key":"health","label":"Health & Clinic"},
    {"key":"hr-payroll","label":"HR & Payroll"},
    {"key":"communication","label":"Communication"},
    {"key":"notifications","label":"Notifications"},
    {"key":"reports","label":"Reports & Analytics"},
    {"key":"audit","label":"Audit Trail"},
    {"key":"ai","label":"AI Assistant"},
    {"key":"portals","label":"Parent & Student Portal"},
    {"key":"users","label":"Users & Roles"},
    {"key":"settings","label":"School Settings"},
    {"key":"hr","label":"HR (legacy permission key)"},
]
ACTIONS = [{"key":key,"label":label} for key,label in [("access","Open app"),("read","Read"),("create","Create"),("edit","Edit"),("delete","Delete"),("approve","Approve"),("export","Export")]]
ALL_ACTIONS = [item["key"] for item in ACTIONS]
ALL_MODULES = [item["key"] for item in MODULES]

def _all_permissions(enabled=False):
    return {module: {action: enabled for action in ALL_ACTIONS} for module in ALL_MODULES}

def default_role_permissions(role):
    permissions = _all_permissions()
    def grant(module, *actions):
        if actions: permissions[module]["access"] = True
        for action in actions: permissions[module][action] = True
    # The product assistant is available across school roles. Its data tools
    # still enforce each user's separate module and campus permissions.
    if role in {"central_bursar", "secretary", "teacher", "senior", "student", "parent"}:
        grant("ai", "read", "create")
    if role in {"admin", "headmaster"}: return _all_permissions(True)
    if role == "central_bursar":
        for module in ("fees", "basic-finance", "accounting"): grant(module, "read", "create", "edit", "approve", "export")
        grant("hr-payroll", "read", "create", "edit", "approve", "export")
        grant("students", "read"); grant("audit", "read"); grant("reports", "read", "export")
        grant("notifications", "read")
    elif role == "secretary":
        grant("students", "read", "create", "edit", "export"); grant("academics", "read")
        grant("attendance", "read", "create", "edit", "export"); grant("fees", "read", "create", "export")
        grant("communication", "read", "create"); grant("reports", "read", "export")
        grant("notifications", "read")
    elif role == "teacher":
        grant("students", "read"); grant("academics", "read"); grant("attendance", "read", "create", "edit")
        grant("examinations", "read", "create", "edit"); grant("communication", "read", "create")
        grant("notifications", "read"); grant("timetable", "read"); grant("reports", "read")
        grant("lms", "read", "create", "edit", "approve")
        # Staff may raise maintenance requests; asset administration remains restricted.
        grant("assets-maintenance", "read", "create")
    elif role == "senior":
        for module in ("students", "academics", "attendance", "examinations", "reports", "communication"): grant(module, "read", "create", "edit", "export")
        grant("examinations", "approve"); grant("notifications", "read")
    elif role == "student":
        for module in ("students", "academics", "attendance", "examinations", "fees", "communication", "notifications", "reports", "portals", "lms", "timetable"): grant(module, "read")
        grant("lms", "create")
    elif role == "parent":
        for module in ("students", "academics", "attendance", "examinations", "fees", "communication", "notifications", "reports", "portals", "lms", "timetable"): grant(module, "read")
        grant("communication", "create")
    return permissions

# Custom role profiles saved before these applications had their own permission
# row fall back to the older key.
LEGACY_PERMISSION_MODULES = {"timetable": "academics", "notifications": "communication", "audit": "users"}

def permission_module_for(membership, module_key):
    """Permission key that governs an application for this member."""
    role = membership.custom_role if membership is not None and membership.custom_role_id else None
    if role is None or module_key in role.permissions:
        return module_key
    return LEGACY_PERMISSION_MODULES.get(module_key, module_key)

def has_school_permission(user, module, action, school=None):
    if not getattr(user, "is_authenticated", False): return False
    if getattr(user, "is_superuser", False): return True
    if module not in ALL_MODULES or action not in ALL_ACTIONS: return False
    if school is None:
        from core.utils import get_default_school
        school = get_default_school()
    if school is None: return False
    from schools.models import SchoolUser
    membership = SchoolUser.objects.select_related("custom_role").filter(user=user, school=school, is_active=True).first()
    if membership is None: return False
    if membership.role in {"admin", "headmaster"}: return True
    if module == "accounting" and membership.role not in {"admin", "headmaster", "central_bursar"}:
        return False
    if membership.custom_role_id:
        role = membership.custom_role
        if not role.is_active or role.school_id != school.pk: return False
        module_permissions = role.permissions.get(module, {})
        if action == "access" and "access" not in module_permissions:
            return bool(module_permissions.get("read", False))
        return bool(module_permissions.get(action, False))
    if module in {"basic-finance", "fees"}:
        from schools.models import CampusUserAssignment
        if CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).exists():
            return action in {"access", "read", "create", "edit", "export"}
    return bool(default_role_permissions(membership.role).get(module, {}).get(action, False))

def school_permission_required(module, action):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not has_school_permission(request.user, module, action): raise PermissionDenied("Your school role does not allow this action.")
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator