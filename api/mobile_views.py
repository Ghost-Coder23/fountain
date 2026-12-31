"""Session-based mobile authentication and role-scoped bootstrap endpoints.

The Android client uses Django's existing session security model. It does not
receive a second source of truth or bypass school module/permission checks.
"""
import json

from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_GET, require_POST

from core.permissions import MODULES, has_school_permission
from core.services import ensure_core_modules, user_can_access_module
from core.utils import get_default_school
from core.models import SchoolModule
from schools.models import SchoolUser

from .views import InitialSyncView, _campus_ids_for_membership


def _json_body(request):
    try:
        payload = json.loads(request.body or b"{}")
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _mobile_identity(user, school):
    membership = SchoolUser.objects.select_related("custom_role").filter(
        user=user, school=school, is_active=True
    ).first()
    if membership is None and not user.is_superuser:
        return None

    if user.is_superuser:
        role = "platform_admin"
        campus_ids = None
        modules = [{"key": item["key"], "label": item["label"]} for item in MODULES]
    else:
        role = membership.role
        campus_ids = _campus_ids_for_membership(membership)
        modules = []
        for item in MODULES:
            key = item["key"]
            if (
                user_can_access_module(user=user, school=school, module_key=key)
                and has_school_permission(user, key, "read", school)
            ):
                modules.append({"key": key, "label": item["label"]})

    from transport.models import TransportDriver
    transport_installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key="transport", is_installed=True, is_enabled=True,
    ).first()
    driver_access = bool(
        transport_installation and transport_installation.has_valid_entitlement
        and TransportDriver.objects.filter(
            user=user, school=school, is_active=True
        ).exists()
    )

    return {
        "driver_access": driver_access,
        "user": {
            "id": str(user.pk),
            "username": user.get_username(),
            "display_name": user.get_full_name() or user.get_username(),
            "email": user.email,
        },
        "school": {
            "id": str(school.pk),
            "name": school.name,
            "logo_url": school.logo.url if getattr(school, "logo", None) else None,
            "theme_color": school.theme_color,
            "secondary_color": school.secondary_color,
            "accent_color": school.accent_color,
        },
        "membership": {
            "role": role,
            "campus_scope": campus_ids,
            "campus_ids": campus_ids or [],
        },
        "modules": modules,
    }


@require_GET
def mobile_csrf(request):
    """Return a CSRF token and set the matching cookie for native login."""
    return JsonResponse({"csrf_token": get_token(request)})


@csrf_protect
@require_POST
def mobile_session_login(request):
    """Authenticate an Android client using the same Django session as the web."""
    payload = _json_body(request)
    if payload is None:
        return JsonResponse({"error": "Request body must be a JSON object."}, status=400)

    identifier = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    if not identifier or not password:
        return JsonResponse({"error": "Enter your username and password."}, status=400)

    school = get_default_school()
    if school is None:
        return JsonResponse({"error": "School context is not available on this server."}, status=404)

    user = authenticate(request, username=identifier, password=password)
    if user is None and "@" in identifier:
        from django.contrib.auth import get_user_model
        User = get_user_model()
        matching_user = User.objects.filter(email__iexact=identifier, is_active=True).first()
        if matching_user:
            user = authenticate(request, username=matching_user.get_username(), password=password)

    if user is None or not user.is_active:
        return JsonResponse({"error": "The username or password is incorrect."}, status=401)

    if not user.is_superuser and not SchoolUser.objects.filter(
        user=user, school=school, is_active=True
    ).exists():
        return JsonResponse({"error": "This account is not an active member of this school."}, status=403)

    ensure_core_modules(school)
    identity = _mobile_identity(user, school)
    if identity is None:
        return JsonResponse({"error": "This account is not an active member of this school."}, status=403)

    login(request, user)
    identity["csrf_token"] = get_token(request)
    return JsonResponse(identity)


@csrf_protect
@require_POST
def mobile_session_logout(request):
    """End the server-side Django session for this Android client."""
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Already signed out."})
    logout(request)
    return JsonResponse({"detail": "Signed out."})


@require_GET
def mobile_bootstrap(request):
    """Refresh role, campus and installed-module access from the server."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)
    school = get_default_school()
    if school is None:
        return JsonResponse({"error": "School context is not available on this server."}, status=404)
    identity = _mobile_identity(request.user, school)
    if identity is None:
        return JsonResponse({"error": "This account is no longer an active member of this school."}, status=403)
    return JsonResponse(identity)



@require_GET
def mobile_driver_active_trips(request):
    """Return only in-progress trips assigned to the signed-in driver account."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)
    school = get_default_school()
    if school is None:
        return JsonResponse({"error": "School context is not available."}, status=404)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None:
        return JsonResponse({"error": "This account is not an active school member."}, status=403)

    from transport.models import TransportDriver, TransportRun
    installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key="transport", is_installed=True, is_enabled=True,
    ).first()
    driver = TransportDriver.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not installation or not installation.has_valid_entitlement or driver is None:
        return JsonResponse({"error": "Driver access is not enabled for this account."}, status=403)

    runs = TransportRun.objects.filter(
        school=school,
        route__driver=driver,
        status="in_progress",
    ).select_related("campus", "route", "route__vehicle").order_by("-started_at")
    return JsonResponse({
        "trips": [{
            "id": run.pk,
            "route_name": run.route.name,
            "vehicle_registration": run.route.vehicle.registration_number if run.route.vehicle else "",
            "campus": run.campus.name,
            "service_date": run.service_date.isoformat(),
            "direction": run.direction,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
        } for run in runs]
    })



@csrf_exempt
@require_POST
def mobile_driver_location(request, run_id):
    """Accept a native-app GPS ping only for the signed-in driver's active trip.

    The Android client sends a non-simple custom header and uses the same
    HttpOnly Django session cookie established by the CSRF-protected login.
    This endpoint is separate from browser form routes and still performs
    explicit user, school, campus, driver, trip and transport-entitlement checks.
    """
    if request.headers.get("X-AcademiaLink-Client") != "android":
        return JsonResponse({"error": "Native AcademiaLink client header required."}, status=400)
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    school = get_default_school()
    if school is None:
        return JsonResponse({"error": "School context is not available."}, status=404)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None:
        return JsonResponse({"error": "Active school membership required."}, status=403)

    from transport.models import TransportDriver, TransportLocationPing, TransportRun
    driver = TransportDriver.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key="transport", is_installed=True, is_enabled=True,
    ).first()
    if driver is None or not installation or not installation.has_valid_entitlement:
        return JsonResponse({"error": "Driver tracking is not enabled for this account."}, status=403)

    run = TransportRun.objects.filter(
        pk=run_id, school=school, route__driver=driver, status="in_progress"
    ).select_related("campus", "route__vehicle").first()
    if run is None:
        return JsonResponse({"error": "This active trip is not assigned to your driver account."}, status=404)

    from transport.views import _location_payload
    payload = _location_payload(request)
    if not payload:
        return JsonResponse({"error": "Provide valid GPS coordinates."}, status=400)
    ping = TransportLocationPing(
        school=run.school, campus=run.campus, run=run,
        vehicle=run.route.vehicle, source="driver_phone", **payload
    )
    try:
        ping.save()
    except Exception as exc:
        from django.core.exceptions import ValidationError
        if isinstance(exc, ValidationError):
            return JsonResponse({"error": " ".join(exc.messages)}, status=400)
        raise
    return JsonResponse({"ok": True, "received_at": ping.received_at.isoformat()})



@require_GET
def mobile_initial_sync(request):
    """Return role-safe offline data; teacher data is assignment-scoped at query time."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)
    school = get_default_school()
    if school is None:
        return JsonResponse({"error": "School context is not available."}, status=404)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None and not request.user.is_superuser:
        return JsonResponse({"error": "Active school membership required."}, status=403)

    if membership and membership.role == "teacher":
        from academics.models import (
            AcademicYear, ClassLevel, ClassSection, Student,
            Subject, TeacherSubjectAssignment,
        )
        from attendance.models import AttendanceRecord, AttendanceSession
        from notifications.utils import active_announcements
        from results.models import GradeScale, StudentResult, Term
        from timetable.models import TimetableEntry
        from .serializers import (
            AcademicYearSerializer, ClassLevelSerializer, ClassSectionSerializer,
            AnnouncementSerializer, SchoolSerializer, StudentSerializer,
            SubjectSerializer, TermSerializer,
            GradeScaleSerializer, StudentResultSerializer,
            AttendanceSessionSerializer,
        )

        assignments = TeacherSubjectAssignment.objects.filter(
            school=school, teacher=membership
        ).select_related("class_section", "subject", "academic_year")
        assigned_class_ids = set(assignments.values_list("class_section_id", flat=True))
        assigned_class_ids.update(ClassSection.objects.filter(
            school=school, class_teacher=membership
        ).values_list("pk", flat=True))
        assigned_subject_ids = set(assignments.values_list("subject_id", flat=True))
        class_sections = ClassSection.objects.filter(
            school=school, pk__in=assigned_class_ids
        ).select_related("class_level", "academic_year", "campus")
        students = Student.objects.filter(
            school=school, current_class__in=class_sections,
            is_active=True, is_deleted=False,
        ).select_related("user", "current_class")
        year_ids = set(class_sections.values_list("academic_year_id", flat=True))
        class_level_ids = set(class_sections.values_list("class_level_id", flat=True))

        allowed = {
            key: user_can_access_module(user=request.user, school=school, module_key=key)
                 and has_school_permission(request.user, key, "read", school)
            for key in ("students", "academics", "attendance", "examinations", "notifications", "timetable")
        }
        data = {
            "school": SchoolSerializer(school).data,
            "class_sections": [],
            "students": [],
            "subjects": [],
            "academic_years": [],
            "class_levels": [],
            "attendance_sessions": [],
            "attendance_records": [],
            "terms": [],
            "grade_scales": [],
            "results": [],
            "announcements": [],
            "timetable_entries": [],
        }
        if allowed["academics"]:
            data["class_sections"] = list(ClassSectionSerializer(class_sections, many=True).data)
            data["subjects"] = list(SubjectSerializer(
                Subject.objects.filter(school=school, pk__in=assigned_subject_ids), many=True
            ).data)
            data["academic_years"] = list(AcademicYearSerializer(
                AcademicYear.objects.filter(school=school, pk__in=year_ids), many=True
            ).data)
            data["class_levels"] = list(ClassLevelSerializer(
                ClassLevel.objects.filter(school=school, pk__in=class_level_ids), many=True
            ).data)
        if allowed["students"]:
            data["students"] = list(StudentSerializer(students, many=True).data)
        if allowed["attendance"]:
            sessions = AttendanceSession.objects.filter(
                school=school, class_section__in=class_sections
            ).order_by("-date")[:100]
            data["attendance_sessions"] = list(AttendanceSessionSerializer(sessions, many=True).data)
            data["attendance_records"] = [{
                "id": str(record.pk),
                "session": str(record.session_id),
                "student": str(record.student_id),
                "status": record.status,
                "notes": record.notes,
            } for record in AttendanceRecord.objects.filter(
                session__in=sessions
            ).select_related("session", "student")]
        if allowed["examinations"]:
            year_terms = Term.objects.filter(academic_year__school=school, academic_year_id__in=year_ids)
            results = StudentResult.objects.filter(student__in=students).order_by("-created_at")[:200]
            data["terms"] = list(TermSerializer(year_terms, many=True).data)
            data["grade_scales"] = list(GradeScaleSerializer(
                GradeScale.objects.filter(school=school), many=True
            ).data)
            data["results"] = list(StudentResultSerializer(results, many=True).data)
        if allowed["timetable"] and request.user.email:
            entries = TimetableEntry.objects.filter(
                school=school, teacher__email__iexact=request.user.email,
                timetable__published=True,
            ).select_related(
                "period", "subject", "classroom", "teacher", "timetable__school_class"
            ).order_by("day_of_week", "period__order")
            data["timetable_entries"] = [{
                "id": str(entry.pk),
                "day": entry.get_day_of_week_display(),
                "period": entry.period.label,
                "start_time": entry.period.start_time.strftime("%H:%M"),
                "end_time": entry.period.end_time.strftime("%H:%M"),
                "subject": entry.subject.name,
                "class_name": entry.timetable.school_class.class_name,
                "classroom": entry.classroom.room_name,
                "term": entry.timetable.term,
                "academic_year": entry.timetable.academic_year,
            } for entry in entries]
        if allowed["notifications"]:
            data["announcements"] = list(AnnouncementSerializer(
                active_announcements(school, "teacher"), many=True
            ).data)
        return JsonResponse(data)

    response = InitialSyncView.as_view()(request)
    if response.status_code != 200:
        return JsonResponse(response.data, status=response.status_code)
    return JsonResponse(dict(response.data))
