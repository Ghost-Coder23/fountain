"""Context processors for the AcademiaLink workspace shell."""
from django.urls import reverse

from hr.models import Employee
from schools.models import CampusUserAssignment, SchoolUser, School
from core.app_navigation import app_links
from core.models import ModuleDefinition, SchoolModule
from core.permissions import has_school_permission, permission_module_for
from core.services import user_can_access_module


def school_context(request):
    """Expose school identity, role and authorised app navigation everywhere."""
    school = School.objects.first()
    membership = None
    school_role = ""
    sidebar_modules = []
    has_own_employment = False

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
        has_own_employment = bool(
            membership
            and any(
                item.module.key == "hr-payroll" and item.has_valid_entitlement
                for item in installations.values()
            )
            and Employee.objects.filter(school=school, school_user=membership).exists()
        )
        can_manage = request.user.is_superuser or school_role in {"admin", "headmaster"}
        for module in ModuleDefinition.objects.filter(is_listed=True):
            installation = installations.get(module.pk)
            if not installation or not installation.has_valid_entitlement:
                continue
            if can_manage:
                can_access = True
            elif membership is None:
                can_access = False
            else:
                can_access = (
                    user_can_access_module(
                        user=request.user, school=school, module_key=module.key
                    )
                    and has_school_permission(
                        request.user, permission_module_for(membership, module.key), "read", school
                    )
                )
            if not can_access:
                continue
            children = app_links(request, school, membership, module.key)
            # The top-level application link is already its overview/landing
            # page. Do not repeat that same destination as the first submenu item.
            settings_url = reverse("configcenter:module_settings", kwargs={"module_key": module.key})
            module_home_url = children[0]["url"] if children else ""
            child_links = children[1:]
            if can_manage:
                child_links.append({"label": "Settings", "url": settings_url, "icon": "gear"})
            sidebar_modules.append({
                "module": module,
                "children": child_links,
                "url": module_home_url or (settings_url if can_manage else reverse("workspace")),
            })

    can_access_ai = bool(
        request.user.is_authenticated and school and (
            request.user.is_superuser or (
                membership is not None and has_school_permission(request.user, "ai", "access", school)
            )
        )
    )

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
    elif namespace == "hr":
        active_module_key = "hr-payroll"

    active_sidebar_module = next(
        (item for item in sidebar_modules if item["module"].key == active_module_key), None
    )
    if active_sidebar_module:
        sidebar_modules = [active_sidebar_module]
    elif active_module_key:
        # The page belongs to an application this person cannot open.
        sidebar_modules = []

    return {
        "school": school,
        "current_school": school,
        "school_role": school_role,
        "school_role_label": membership.get_role_display() if membership else "",
        "has_own_employment": has_own_employment,
        "can_access_ai": can_access_ai,
        "sidebar_modules": sidebar_modules,
        "active_sidebar_module": active_sidebar_module,
        "active_sidebar_module_key": active_module_key,
    }
