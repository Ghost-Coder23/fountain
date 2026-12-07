"""Server-side module entitlement and role enforcement for AcademiaLink routes."""
from django.core.exceptions import PermissionDenied

from core.utils import get_default_school
from core.services import user_can_access_module


MODULE_ROUTE_PREFIXES = (
    ("/academics/students/", "students"),
    ("/academics/", "academics"),
    ("/attendance/", "attendance"),
    ("/results/", "examinations"),
    ("/fees/", "fees"),
    ("/finance/basic/", "basic-finance"),
    ("/finance/accounting/", "accounting"),
    ("/reports/", "reports"),
    ("/analytics/dashboard/", "reports"),
    ("/analytics/docs/usage/", "reports"),
    ("/analytics/api/attendance/", "attendance"),
    ("/analytics/api/fees/", "fees"),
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
        if school is None or not user_can_access_module(
            user=request.user, school=school, module_key=module_key
        ):
            raise PermissionDenied(
                "You do not have access to this application, or its subscription is inactive."
            )
        return None
