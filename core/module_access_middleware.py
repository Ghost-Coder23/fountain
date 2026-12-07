"""Server-side module entitlement and role enforcement for AcademiaLink routes."""
from django.core.exceptions import PermissionDenied

from core.utils import get_default_school
from schools.models import SchoolUser
from core.models import ModuleDefinition, SchoolModule


MODULE_ROUTE_PREFIXES = (
    ("/academics/students/", "students"),
    ("/academics/", "academics"),
    ("/attendance/", "attendance"),
    ("/results/", "examinations"),
    ("/fees/", "fees"),
    ("/reports/", "reports"),
    ("/analytics/", "reports"),
    ("/timetable/", "timetable"),
    ("/inventory/", "inventory"),
    ("/messages/", "communication"),
    ("/notifications/", "notifications"),
)


class ModuleAccessMiddleware:
    """Fail closed when a school module is inactive or not assigned to the user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or request.user.is_superuser:
            return None

        module_key = next(
            (
                key for prefix, key in MODULE_ROUTE_PREFIXES
                if request.path_info.startswith(prefix)
            ),
            None,
        )
        if module_key is None:
            return None

        school = get_default_school()
        if school is None:
            raise PermissionDenied("No school workspace is configured.")

        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        if membership is None:
            raise PermissionDenied("You are not an active member of this school.")

        installation = SchoolModule.objects.select_related("module").filter(
            school=school,
            module__key=module_key,
            is_installed=True,
            is_enabled=True,
        ).first()
        if installation is None:
            raise PermissionDenied("This application is not enabled for this school.")

        if not installation.has_valid_entitlement:
            raise PermissionDenied("The subscription for this application is not active.")

        if (
            installation.allowed_roles
            and membership.role not in installation.allowed_roles
            and membership.role not in {"admin", "headmaster"}
        ):
            raise PermissionDenied("You do not have access to this application.")

        return None
