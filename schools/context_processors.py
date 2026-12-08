"""Context processors for the AcademiaLink workspace shell."""
from django.urls import NoReverseMatch, reverse

from schools.models import SchoolUser, School
from core.models import ModuleDefinition, SchoolModule


MODULE_NAVIGATION = {
    "students": [("Student directory", "academics:student_list"), ("Admissions", "academics:admission_list"), ("Enrol student", "academics:student_add")],
    "academics": [("Academic years", "academics:academic_year_list"), ("Classes", "academics:class_level_list"), ("Subjects", "academics:subject_list"), ("Teachers", "academics:teacher_list")],
    "attendance": [("Attendance overview", "attendance:home"), ("Attendance reports", "attendance:report")],
    "examinations": [("Enter results", "results:result_entry"), ("Pending approvals", "results:pending_approvals"), ("Terms", "results:term_list"), ("Grade scales", "results:grade_scale_list")],
    "fees": [("Fees overview", "fees:home"), ("Invoices", "fees:invoice_list"), ("Fee structures", "fees:structure_list"), ("Expenses", "fees:expense_list")],
    "timetable": [("Timetable overview", "timetable:dashboard"), ("Subjects", "timetable:subjects"), ("Teachers", "timetable:teachers"), ("Classes", "timetable:classes"), ("Timetables", "timetable:timetables")],
    "inventory": [("Inventory overview", "inventory:dashboard")],
    "communication": [("Messages", "messaging:list")],
    "notifications": [("Notifications", "notifications:list")],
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
            can_access = can_manage or not allowed_roles or school_role in allowed_roles
            if not can_access:
                continue
            children = []
            for label, route_name in MODULE_NAVIGATION.get(module.key, []):
                try:
                    children.append({"label": label, "url": reverse(route_name)})
                except NoReverseMatch:
                    continue
            sidebar_modules.append({
                "module": module,
                "children": children,
                "url": children[0]["url"] if children else "/apps/",
            })

    return {
        "school": school,
        "current_school": school,
        "school_role": school_role,
        "sidebar_modules": sidebar_modules,
    }
