"""Which navigation links the signed-in person can actually open.

Menus are built from a catalogue of routes, but a route may belong to another
application (for example an Examinations link to Report layouts) or be reserved
for administrators. Offering those links only leads to a "403" page, so every
menu asks this gate first. The gate reuses the request middleware, which stays
the single source of truth for application and action permissions.
"""
from types import SimpleNamespace

from django.core.exceptions import PermissionDenied
from django.urls import NoReverseMatch, resolve, reverse

from .module_access_middleware import (
    ModuleAccessMiddleware, module_key_for_request, permission_action_for_request,
)
from .permissions import has_school_permission


ADMIN_ROLES = frozenset({"admin", "headmaster"})
STAFF_ROLES = ADMIN_ROLES | {"secretary", "teacher", "senior", "central_bursar"}

# Function views that check the role inside the view. Class-based views declare
# theirs through SchoolRoleMixin.required_roles, which is read directly.
ROUTE_ROLES = {
    "academics:management_dashboard": ADMIN_ROLES,
    "academics:class_subject_offerings": ADMIN_ROLES,
    "academics:subject_combinations": ADMIN_ROLES,
    "academics:academic_calendar": ADMIN_ROLES,
    "academics:student_progression": ADMIN_ROLES,
    "fees:expense_list": ADMIN_ROLES | {"central_bursar"},
    "reports:layouts": ADMIN_ROLES,
    "access_control": ADMIN_ROLES,
    "discipline:dashboard": ADMIN_ROLES,
    "discipline:case_add": ADMIN_ROLES,
    "hostel:inspections": ADMIN_ROLES,
    "hostel:incidents": ADMIN_ROLES,
    "assets:asset_create": ADMIN_ROLES,
    "assets:asset_edit": ADMIN_ROLES,
    "assets:schedule_create": ADMIN_ROLES,
    "assets:schedule_edit": ADMIN_ROLES,
    "assets:schedule_generate": ADMIN_ROLES,
    "assets:work_order_manage": ADMIN_ROLES,
    "assets:work_order_update": ADMIN_ROLES,
    "library:suppliers": ADMIN_ROLES,
    "library:purchase_orders": ADMIN_ROLES,
    "library:policy": ADMIN_ROLES,
    "attendance:home": STAFF_ROLES,
    "attendance:report": STAFF_ROLES,
}

# Views that need more than read permission to open.
ROUTE_PERMISSIONS = {
    "results:pending_approvals": ("examinations", "approve"),
    "hr:payroll_calendar": ("hr-payroll", "edit"),
    "hr:payroll_accounting_mapping": ("hr-payroll", "edit"),
}


class NavigationGate:
    """Answer "can this person open this route?" once per module and action."""

    def __init__(self, *, user, school, membership):
        self.user = user
        self.school = school
        self.role = getattr(membership, "role", "")
        self._answers = {}

    def can_open(self, route_name):
        if self.user.is_superuser:
            return True
        url = reverse(route_name)
        match = resolve(url)
        required_roles = ROUTE_ROLES.get(route_name) or getattr(
            getattr(match.func, "view_class", None), "required_roles", None
        )
        if required_roles and self.role not in required_roles:
            return False
        if route_name in ROUTE_PERMISSIONS and not has_school_permission(
            self.user, *ROUTE_PERMISSIONS[route_name], self.school
        ):
            return False
        probe = SimpleNamespace(
            user=self.user, method="GET", path_info=url, path=url, resolver_match=match,
        )
        # Parents are limited route by route, everybody else by module and action.
        answer_key = route_name if self.role == "parent" else (
            module_key_for_request(probe), permission_action_for_request(probe)
        )
        if answer_key not in self._answers:
            try:
                ModuleAccessMiddleware(None).process_view(probe, match.func, (), match.kwargs)
            except PermissionDenied:
                self._answers[answer_key] = False
            else:
                self._answers[answer_key] = True
        return self._answers[answer_key]

    def home_url(self, module_key, entries):
        """Landing page of an application: its first own page, not a shortcut."""
        for _label, route_name in entries:
            try:
                url = reverse(route_name)
                probe = SimpleNamespace(path_info=url, resolver_match=resolve(url))
                if module_key_for_request(probe) in {module_key, None} and self.can_open(route_name):
                    return url
            except NoReverseMatch:
                continue
        return None
