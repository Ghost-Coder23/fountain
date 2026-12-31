"""Server-side module entitlement and role enforcement for AcademiaLink routes."""
from django.core.exceptions import PermissionDenied
from django.http import Http404

from core.utils import get_default_school
from core.services import user_can_access_module
from core.permissions import has_school_permission, permission_module_for


# Keep these prefixes aligned with installed application URL configurations.
# Specific prefixes must appear before broader parent prefixes.
MODULE_ROUTE_PREFIXES = (
    ("/academics/students/", "students"),
    ("/academics/admissions/", "students"),
    ("/academics/", "academics"),
    ("/attendance/", "attendance"),
    # Terms belong to the academic calendar: a school needs them before it
    # installs Examinations.
    ("/results/terms/", "academics"),
    ("/results/", "examinations"),
    ("/fees/expenses/", "basic-finance"),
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
    ("/notifications/invoice/", "fees"),
    ("/notifications/", "notifications"),
    ("/audit/", "audit"),
    ("/ai/", "ai"),
    ("/library/", "library"),
    ("/lms/", "lms"),
    ("/hostel/", "hostel"),
    ("/transport/", "transport"),
    ("/canteen/", "canteen"),
    ("/discipline/", "discipline"),
    ("/assets/", "assets-maintenance"),
    # Everyone may open their own leave and payslips; the pages check that the
    # HR application is active and only use the signed-in person's own record.
    ("/hr/me/", None),
    ("/hr/", "hr-payroll"),
)


def module_key_for_request(request):
    """Resolve which application owns the requested route."""
    route_match = getattr(request, "resolver_match", None)
    route_name = getattr(route_match, "url_name", "") or ""
    app_names = getattr(route_match, "app_names", []) or []
    if "transport" in app_names and route_name in {
        "fee_schedules", "fee_schedule_add", "fee_invoices_generate",
    }:
        return "fees"
    return next(
        (
            key for prefix, key in MODULE_ROUTE_PREFIXES
            if request.path_info.startswith(prefix)
        ),
        None,
    )


def permission_action_for_request(request):
    """Resolve the granular action represented by a named route and HTTP method."""
    route_name = (getattr(getattr(request, "resolver_match", None), "url_name", "") or "").lower()
    route_name = route_name.replace("-", "_")

    if request.method.upper() == "POST" and route_name in {"expense_list", "fee_structure_list"}:
        return "create"
    app_names = getattr(getattr(request, "resolver_match", None), "app_names", []) or []
    if "results" in app_names and route_name == "pending_approvals" and request.method.upper() == "POST":
        return "approve"
    if "transport" in app_names and route_name in {
        "run_start", "run_complete", "run_cancel", "maintenance_complete",
    }:
        return "edit"
    if "notifications" in app_names and route_name == "mark_read":
        # People who may read their own notifications may also dismiss them.
        return "read"
    if "messaging" in app_names:
        return "create" if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"} else "read"
    if any(token in route_name for token in ("export", "download", "print", "pdf", "excel", "csv")):
        return "export"
    route_kwargs = getattr(getattr(request, "resolver_match", None), "kwargs", {}) or {}
    route_action = str(route_kwargs.get("action", "")).lower()
    if route_action in {"approve", "reject", "resolve", "complete", "cancel", "checkout", "issue"}:
        return "approve"
    # Match whole route-name tokens. Substring matching misclassified
    # "student_autocomplete" as an approval route because it contains
    # "complete".
    route_tokens = set(route_name.split("_"))
    if route_tokens.intersection({"approve", "verify", "authorize", "review", "finalize", "finalise", "publish", "unpublish", "reverse", "void", "proceed", "refund", "resolve", "checkout", "complete", "cancel", "post", "grade", "receive", "reconcile"}):
        return "approve"
    if route_tokens.intersection({"delete", "remove", "deactivate"}):
        return "delete"
    if route_tokens.intersection({"edit", "update", "change", "toggle", "save", "config"}):
        return "edit"
    if route_tokens.intersection({"add", "create", "new", "record", "pay", "payment", "generate", "bulk", "import", "start", "send", "mark", "entry", "enrol", "link", "chat", "message", "prompt", "ask", "submit", "clone"}):
        return "create"

    method = request.method.upper()
    if method in {"PUT", "PATCH"}:
        return "edit"
    if method == "DELETE":
        return "delete"
    if method == "POST":
        return "edit"
    return "read"


class ModuleAccessMiddleware:
    """Fail closed when a school module is inactive or not assigned to the user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    @staticmethod
    def _is_linked_report_card(request, school, route_name, view_kwargs):
        """Allow one learner's report card for the people linked to that learner.

        Parents, students and teachers have no general access to the Reports
        exports. A report card is part of the learner's results, so it follows
        the Examinations app plus the family, student or teaching link.
        """
        from reports.access import REPORT_CARD_ROUTES, has_learner_report_access
        if school is None or request.method.upper() != "GET" or route_name not in REPORT_CARD_ROUTES:
            return False
        from academics.models import Student
        from schools.models import SchoolUser
        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        student = Student.objects.filter(
            pk=view_kwargs.get("student_id"), school=school
        ).first()
        return bool(
            student
            and has_learner_report_access(membership, student)
            and user_can_access_module(
                user=request.user, school=school, module_key="examinations"
            )
        )

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated or request.user.is_superuser:
            return None

        route_match = getattr(request, "resolver_match", None)
        route_name = getattr(route_match, "url_name", "") or ""
        module_key = module_key_for_request(request)
        if module_key is None:
            return None

        school = get_default_school()
        if module_key == "reports" and self._is_linked_report_card(request, school, route_name, view_kwargs):
            return None

        # Narrow transport exceptions for assigned drivers and linked parents.
        if "transport" in (getattr(route_match, "app_names", []) or []) and route_name in {
            "driver_tracking", "driver_location_update", "parent_tracking", "parent_run_location_feed",
        }:
            from core.models import SchoolModule
            from schools.models import SchoolUser
            installation = SchoolModule.objects.select_related("module").filter(
                school=school, module__key="transport", is_installed=True, is_enabled=True,
            ).first() if school else None
            if not installation or not installation.has_valid_entitlement:
                raise PermissionDenied("The school's Transport application is not active.")
            if route_name in {"driver_tracking", "driver_location_update"}:
                from transport.models import TransportDriver, TransportRun
                active_school_member = SchoolUser.objects.filter(
                    user=request.user, school=school, is_active=True,
                ).exists()
                if route_name == "driver_tracking":
                    allowed = active_school_member and TransportDriver.objects.filter(
                        user=request.user, school=school, is_active=True,
                    ).exists()
                else:
                    run = TransportRun.objects.filter(
                        pk=view_kwargs.get("pk"), school=school, status="in_progress",
                        route__driver__user=request.user, route__driver__is_active=True,
                    ).exists()
                    allowed = active_school_member and bool(run)
                if not allowed:
                    raise PermissionDenied("This driver account is not assigned to the requested trip.")
                return None
            from schools.models import SchoolUser
            from core.services import portal_is_enabled_for_role
            parent_membership = SchoolUser.objects.filter(
                user=request.user, school=school, role="parent", is_active=True,
            ).first()
            if not parent_membership or not portal_is_enabled_for_role(school=school, role="parent"):
                raise PermissionDenied("Parent portal access is not enabled.")
            return None

        # Resolve the parent first so an unlinked learner identifier is hidden
        # even when the parent has no other linked children (and therefore no
        # general access to the module).
        from schools.models import SchoolUser
        membership = SchoolUser.objects.select_related("custom_role").filter(
            user=request.user, school=school, is_active=True
        ).first() if school is not None else None
        parent_child_routes = {
            "fees": {"student_statement"},
            "examinations": {"student_results"},
            "attendance": {"parent_attendance"},
            "timetable": {"parent_timetable"},
        }
        if (
            membership and membership.role == "parent"
            and route_name in parent_child_routes.get(module_key, set())
        ):
            from academics.models import ParentStudentLink
            student_id = view_kwargs.get("student_id") or view_kwargs.get("pk")
            if not student_id or not ParentStudentLink.objects.filter(
                parent=membership, student_id=student_id,
                student__school=school, student__is_active=True,
                student__is_deleted=False,
            ).exists():
                raise Http404("This learner is not linked to your parent account.")

        if school is None or not user_can_access_module(
            user=request.user, school=school, module_key=module_key
        ):
            raise PermissionDenied(
                "You do not have access to this application, or its subscription is inactive."
            )

        # Every non-administrator receives the same action-level enforcement;
        # built-in role presets and custom-role profiles use one server boundary.
        # Parent access is deliberately limited to the linked-child directory
        # and profile pages. All write, export and unrelated student routes stay
        # behind the normal staff/module permission rules.
        if membership and membership.role == "parent" and module_key in {"students", "fees", "examinations", "attendance", "timetable"}:
            route_name = getattr(getattr(request, "resolver_match", None), "url_name", "")
            allowed_routes = {
                "students": {"student_list", "student_detail", "student_autocomplete"},
                "fees": {"student_statement"},
                "examinations": {"student_results"},
                "attendance": {"parent_attendance"},
                "timetable": {"parent_timetable"},
            }
            if request.method.upper() != "GET" or route_name not in allowed_routes[module_key]:
                raise PermissionDenied("Parents can only view linked-child records and statements.")
            if route_name not in {"student_list", "student_autocomplete"}:
                from academics.models import ParentStudentLink
                student_id = view_kwargs.get("student_id") or view_kwargs.get("pk")
                if not student_id or not ParentStudentLink.objects.filter(
                    parent=membership, student_id=student_id,
                    student__school=school, student__is_active=True,
                    student__is_deleted=False,
                ).exists():
                    raise Http404("This learner is not linked to your parent account.")
            return None
        if membership and membership.role not in {"admin", "headmaster"}:
            permission_module = permission_module_for(membership, module_key)
            action = permission_action_for_request(request)
            if not has_school_permission(request.user, permission_module, action, school):
                raise PermissionDenied("Your assigned role does not permit this action.")
        return None
