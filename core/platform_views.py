"""Authenticated AcademiaLink application catalogue and module controls."""
import os
import json
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, NoReverseMatch
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import ensure_csrf_cookie

from schools.models import School, SchoolUser, CampusUserAssignment
from core.utils import get_default_school
from core.permissions import has_school_permission
from .models import ExtensionSubmission, ModuleDefinition, SchoolModule, SchoolAppPreference
from audittrail.services import record_event
from configcenter.services import get_effective_setting
from django.db import transaction
from django.utils import timezone


def _extension_version_tuple(value):
    """Compare the stable major/minor/patch portion of a validated SemVer."""
    import re
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)", value or "")
    return tuple(int(part) for part in match.groups()) if match else None

from .services import (
    activate_module, deactivate_module, ensure_core_modules, install_module,
    uninstall_module, user_can_access_module,
)


def _school_and_membership(request):
    school = get_default_school()
    staging_enabled = os.environ.get("ACADEMIALINK_STAGING_BOOTSTRAP_ADMIN") == "1"
    staging_admin_email = os.environ.get("ACADEMIALINK_TEST_ADMIN_EMAIL", "").strip().lower()
    is_staging_admin = staging_enabled and (
        request.user.username == "admin"
        or (
            staging_admin_email
            and request.user.email.strip().lower() == staging_admin_email
        )
    )
    if school is None and is_staging_admin:
        school = School.objects.create(
            name="AcademiaLink Demo School",
            subdomain="academialink-demo",
            email=request.user.email or staging_admin_email,
            status="active",
            is_demo=True,
            subscription_active=True,
        )
    if school is None:
        raise PermissionDenied("No school workspace is configured.")

    # Repair the disposable Render test administrator on each request. This
    # also covers accidental edits made through Django admin during staging.
    # The repair is strictly gated by the explicit staging environment flag.
    if is_staging_admin:
        changed_fields = []
        if not request.user.is_active:
            request.user.is_active = True
            changed_fields.append("is_active")
        if not request.user.is_staff:
            request.user.is_staff = True
            changed_fields.append("is_staff")
        if not request.user.is_superuser:
            request.user.is_superuser = True
            changed_fields.append("is_superuser")
        if changed_fields:
            request.user.save(update_fields=changed_fields)
        membership, _ = SchoolUser.objects.update_or_create(
            user=request.user,
            school=school,
            defaults={"role": "admin", "is_active": True},
        )
    else:
        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()

    if membership is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")

    return school, membership


MODULE_NAVIGATION = {
    "students": [("Student directory", "academics:student_list"), ("Admissions", "academics:admission_list"), ("Enrol student", "academics:student_add")],
    "portals": [("Parent & Student Portal", "workspace")],
    "academics": [("Academic management", "academics:management_dashboard"), ("Academic years", "academics:academic_year_list"), ("Terms", "results:term_list"), ("Classes & streams", "academics:class_section_list"), ("Class levels", "academics:class_level_list"), ("Subjects", "academics:subject_list"), ("Subject offerings", "academics:class_subject_offerings"), ("Subject combinations", "academics:subject_combinations"), ("School calendar", "academics:academic_calendar"), ("Student progression", "academics:student_progression"), ("Teachers", "academics:teacher_list"), ("Teacher assignments", "academics:teacher_assignment_list")],
    "attendance": [("Attendance overview", "attendance:home"), ("Attendance reports", "attendance:report")],
    "examinations": [("Enter results", "results:result_entry"), ("Pending approvals", "results:pending_approvals"), ("Terms", "results:term_list"), ("Grade scales", "results:grade_scale_list"), ("Report Builder", "reports:builder"), ("Report layouts", "reports:layouts")],
    "fees": [("Fees overview", "fees:home"), ("Invoices", "fees:invoice_list"), ("Fee structures", "fees:structure_list"), ("Transport fees", "transport:fee_schedules"), ("Expenses", "fees:expense_list")],
    "basic-finance": [("Finance overview", "finance:basic_dashboard"), ("Cashbook", "finance:basic_transactions"), ("Record transaction", "finance:simple_transaction")],
    "accounting": [("Accounting overview", "finance:accounting_dashboard"), ("Chart of accounts", "finance:accounts"), ("Journal entries", "finance:journals"), ("Trial balance", "finance:trial_balance"), ("Financial statements", "finance:financial_reports"), ("Bank reconciliation", "finance:bank_reconciliation"), ("Suppliers", "finance:suppliers"), ("Supplier bills", "finance:supplier_bills")],
    "timetable": [("Timetable overview", "timetable:dashboard"), ("Subjects", "timetable:subjects"), ("Teachers", "timetable:teachers"), ("Classes", "timetable:classes"), ("Timetables", "timetable:timetables")],
    "inventory": [("Inventory overview", "inventory:dashboard"), ("Stocktakes", "inventory:stocktakes"), ("Add stock item", "inventory:add_item")],
    "library": [("Library overview", "library:dashboard"), ("Book catalogue", "library:books"), ("Loans", "library:loans"), ("Reservations", "library:reservations"), ("Suppliers", "library:suppliers"), ("Acquisitions", "library:purchase_orders"), ("Library policy", "library:policy")],
    "lms": [("Learning overview", "lms:dashboard")],
    "canteen": [("Canteen overview", "canteen:dashboard"), ("Menu", "canteen:menu"), ("Sales", "canteen:sales"), ("Meal accounts", "canteen:meal_accounts")],
    "discipline": [("Discipline overview", "discipline:dashboard"), ("Record a case", "discipline:case_add")],
    "transport": [("Transport overview", "transport:dashboard"), ("Routes & stops", "transport:routes"), ("Vehicles", "transport:vehicles"), ("Drivers", "transport:drivers"), ("Student allocations", "transport:allocations"), ("Daily runs", "transport:runs"), ("Transport fees", "transport:fee_schedules"), ("Maintenance", "transport:maintenance"), ("Incidents", "transport:incidents")],
    "hostel": [("Hostel overview", "hostel:dashboard"), ("Boarding houses", "hostel:buildings"), ("Rooms & beds", "hostel:rooms"), ("Resident register", "hostel:allocations"), ("Roll calls", "hostel:roll_calls"), ("Leave passes", "hostel:leave_passes"), ("Visitors", "hostel:visitors"), ("Inspections", "hostel:inspections"), ("Welfare incidents", "hostel:incidents")],
    "audit": [("Audit Trail", "audittrail:dashboard")],
    "communication": [("Communication Centre", "messaging:list")],
    "notifications": [("Notifications", "notifications:list"), ("Announcements", "notifications:announcements")],
    "reports": [("Reports overview", "reports:dashboard"), ("Report Builder", "reports:builder"), ("Report layouts", "reports:layouts"), ("Attendance reports", "attendance:report"), ("Financial statements", "finance:financial_reports")],
    "ai": [("AI Assistant", "ai:assistant")],
    "access-control": [("Access Control", "access_control")],
    "hr-payroll": [("HR overview", "hr:dashboard"), ("Employees", "hr:employee_list"), ("Departments", "hr:department_list"), ("Positions", "hr:position_list"), ("Employment contracts", "hr:contract_list"), ("Leave management", "hr:leave_list"), ("Staff attendance", "hr:staff_attendance_list"), ("Overtime requests", "hr:overtime_list"), ("Loans & advances", "hr:loan_list"), ("Payroll periods", "hr:payroll_period_list"), ("Payroll runs", "hr:payroll_run_list"), ("Statutory rules", "hr:statutory_rule_list"), ("Exchange rates", "hr:exchange_rate_list"), ("Accounting mapping", "hr:payroll_accounting_mapping"), ("School calendar", "hr:payroll_calendar")],
}


def _user_can_access_module(request, membership, installation):
    """Apply the same app entitlement and read boundary used by protected views."""
    if request.user.is_superuser or (
        membership is not None and membership.role in {"admin", "headmaster"}
    ):
        return True
    if membership is None:
        return False
    if installation.allowed_roles and membership.role not in installation.allowed_roles:
        return False
    module_key = installation.module.key
    permission_module = {
        "timetable": "academics",
        "notifications": "communication",
        "audit": "users",
    }.get(module_key, module_key)
    return (
        user_can_access_module(
            user=request.user, school=installation.school, module_key=module_key
        )
        and has_school_permission(
            request.user, permission_module, "read", installation.school
        )
    )


def _module_available_to_school(module, school):
    return module.availability_status == "available" or (
        module.key == "hr-payroll" and bool(getattr(school, "is_demo", False))
    )


def _can_manage_modules(request, membership):
    return request.user.is_superuser or (
        membership is not None and membership.role in {"admin", "headmaster"}
    )


@login_required
@ensure_csrf_cookie
def workspace_dashboard(request):
    """Role-aware school dashboard with live, school-scoped operational indicators."""
    from django.db.models import Q, Sum
    from django.utils import timezone
    from academics.models import Student, ParentStudentLink
    from academics.models import AcademicYear, ClassSection
    from attendance.models import AttendanceRecord
    from fees.models import FeeInvoice

    school, membership = _school_and_membership(request)
    ensure_core_modules(school)
    today = timezone.localdate()
    show_ai_insights = get_effective_setting(
        key="workspace.show_ai_insights", school=school, user=request.user
    )[0]
    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(
            school=school, is_installed=True, is_enabled=True
        ).select_related("module")
    }

    active_modules = []
    sidebar_modules = []
    active_keys = set()
    for module in ModuleDefinition.objects.filter(is_listed=True):
        installation = installations.get(module.pk)
        if not installation or not installation.has_valid_entitlement:
            continue
        if not _user_can_access_module(request, membership, installation):
            continue
        active_keys.add(module.key)
        children = []
        for label, route_name in MODULE_NAVIGATION.get(module.key, []):
            try:
                children.append({"label": label, "url": reverse(route_name)})
            except NoReverseMatch:
                continue
        url = children[0]["url"] if children else "/apps/"
        if module.key not in {"audit", "notifications", "portals"}:
            sidebar_modules.append({"module": module, "children": children, "url": url})
        active_modules.append({"module": module, "url": url, "description": module.description})

    preferences = {
        p.module_id: p.sort_order
        for p in SchoolAppPreference.objects.filter(school=school, user=request.user)
    }
    active_modules.sort(
        key=lambda item: (preferences.get(item["module"].pk, 100000), item["module"].name.lower())
    )

    # Only show indicators for modules the signed-in user can access.
    stats = {
        "students": None, "teachers": None, "attendance_pct": None,
        "attendance_present": None, "attendance_total": None, "attendance_other": None,
        "fees_collected": [], "fees_outstanding": [], "fees_progress": None,
        "classes": None, "academic_year": None,
    }
    from reports.report_builder_views import _accessible_campus_ids
    campus_ids = _accessible_campus_ids(request, school)
    student_scope = Student.all_objects.filter(
        school=school, is_active=True, is_deleted=False
    )
    if membership and membership.role == "parent":
        student_scope = student_scope.filter(parent_links__parent=membership).distinct()
    elif membership and membership.role == "student":
        student_scope = student_scope.filter(school_user=membership)
    elif campus_ids is not None:
        student_scope = student_scope.filter(
            Q(campus_enrollments__is_current=True, campus_enrollments__campus_id__in=campus_ids)
            | Q(current_class__campus_id__in=campus_ids)
        ).distinct()

    if "students" in active_keys:
        stats["students"] = student_scope.count()

    if "academics" in active_keys:
        stats["academic_year"] = AcademicYear.all_objects.filter(
            school=school, is_current=True
        ).order_by("-start_date").first()
        if not membership or membership.role not in {"parent", "student"}:
            classes = ClassSection.all_objects.filter(
                school=school, academic_year__is_current=True
            )
            if campus_ids is not None:
                classes = classes.filter(campus_id__in=campus_ids)
            stats["classes"] = classes.count()
            teachers = SchoolUser.objects.filter(
                school=school, role="teacher", is_active=True
            )
            if campus_ids is not None:
                if campus_ids:
                    teachers = teachers.filter(
                        campus_assignments__is_active=True,
                        campus_assignments__campus_id__in=campus_ids,
                    ).distinct()
                else:
                    teachers = teachers.none()
            stats["teachers"] = teachers.count()

    if stats["academic_year"] is None and "fees" in active_keys:
        stats["academic_year"] = AcademicYear.all_objects.filter(
            school=school, is_current=True
        ).order_by("-start_date").first()

    if "attendance" in active_keys:
        records = AttendanceRecord.objects.filter(
            session__school=school, session__date=today, session__is_finalized=True
        )
        if membership and membership.role in {"parent", "student"}:
            records = records.filter(student__in=student_scope)
        elif campus_ids is not None:
            records = records.filter(session__class_section__campus_id__in=campus_ids)
        total = records.count()
        present = records.filter(status__in=["present", "late"]).count()
        stats["attendance_total"] = total
        stats["attendance_present"] = present
        stats["attendance_other"] = total - present
        stats["attendance_pct"] = round((present / total) * 100) if total else None

    if "fees" in active_keys:
        invoices = FeeInvoice.objects.filter(school=school, is_void=False)
        if membership and membership.role in {"parent", "student"} or campus_ids is not None:
            invoices = invoices.filter(student__in=student_scope)
        year = stats["academic_year"]
        if year:
            invoices = invoices.filter(academic_year=year)
        currency_totals = list(
            invoices.values("currency").annotate(
                collected=Sum("amount_paid"), outstanding=Sum("balance")
            ).order_by("currency")
        )
        stats["fees_collected"] = [
            {"currency": row["currency"], "amount": row["collected"] or 0}
            for row in currency_totals
        ]
        stats["fees_outstanding"] = [
            {"currency": row["currency"], "amount": row["outstanding"] or 0}
            for row in currency_totals
        ]
        total_collected = sum((row["collected"] or 0) for row in currency_totals)
        total_balance = sum((row["outstanding"] or 0) for row in currency_totals)
        denominator = total_collected + total_balance
        stats["fees_progress"] = round((total_collected / denominator) * 100) if denominator and len(currency_totals) == 1 else None

    role = membership.role if membership else "admin"
    from core.models import SchoolModule
    portal_timetable_installation = SchoolModule.objects.filter(
        school=school, module__key="timetable", is_installed=True, is_enabled=True
    ).select_related("module").first()
    portal_timetable_enabled = bool(
        portal_timetable_installation
        and portal_timetable_installation.has_valid_entitlement
        and (not portal_timetable_installation.allowed_roles or role in portal_timetable_installation.allowed_roles)
    )
    parent_children = []
    if role == "parent" and membership:
        linked_children = ParentStudentLink.objects.filter(
            school=school,
            parent=membership,
            student__school=school,
            student__is_active=True,
            student__is_deleted=False,
        ).select_related(
            "student__user", "student__current_class",
            "student__current_class__campus",
        ).order_by("student__user__last_name", "student__user__first_name")
        for link in linked_children:
            child = link.student
            child_item = {
                "student": child,
                "relationship": link.get_relationship_display(),
                "attendance_url": None,
                "fee_url": None,
                "results_url": None,
                "timetable_url": None,
            }
            if "attendance" in active_keys:
                child_item["attendance_url"] = reverse("attendance:parent_attendance", args=[child.pk])
            if "fees" in active_keys:
                try:
                    child_item["fee_url"] = reverse("fees:student_statement", args=[child.pk])
                except NoReverseMatch:
                    pass
            if "examinations" in active_keys:
                try:
                    child_item["results_url"] = reverse("results:student_results", args=[child.pk])
                except NoReverseMatch:
                    pass
            if portal_timetable_enabled and role == "parent":
                child_item["timetable_url"] = reverse("timetable:parent_timetable", args=[child.pk])
            parent_children.append(child_item)
    student_portal = None
    if role == "student" and membership:
        student_record = Student.all_objects.filter(
            school=school, school_user=membership,
            is_active=True, is_deleted=False,
        ).select_related("user", "current_class", "current_class__campus").first()
        if student_record:
            student_portal = {
                "student": student_record,
                "attendance_url": reverse("attendance:student_attendance", args=[student_record.pk]) if "attendance" in active_keys else None,
                "results_url": reverse("results:student_results", args=[student_record.pk]) if "examinations" in active_keys else None,
                "fee_url": reverse("fees:student_statement", args=[student_record.pk]) if "fees" in active_keys else None,
                "lms_url": reverse("lms:dashboard") if "lms" in active_keys else None,
                "timetable_url": reverse("timetable:student_timetable") if portal_timetable_enabled else None,
            }

    teacher_timetable_url = None
    if role == "teacher" and "timetable" in active_keys:
        try:
            teacher_timetable_url = reverse("timetable:my_timetable")
        except NoReverseMatch:
            pass

    role_titles = {
        "admin": ("School administration", "Manage your school's daily operations from one place."),
        "headmaster": ("Headmaster overview", "Monitor academic progress and the daily running of your school."),
        "teacher": ("Teaching workspace", "Get to your classes, attendance and assessment tasks quickly."),
        "secretary": ("School office", "Manage student records and keep school administration moving."),
        "central_bursar": ("Finance workspace", "Review fee activity and keep financial operations on track."),
        "senior": ("Student workspace", "Keep track of your learning and school activities."),
        "student": ("Student workspace", "Your learning information and school activities."),
        "parent": ("Parent workspace", "Stay informed about your child's school activity."),
    }
    role_title, role_description = role_titles.get(
        role, (membership.custom_role.name if membership and membership.custom_role_id else "School workspace",
               "Your school workspace and permitted applications.")
    )
    action_catalogue = {
        "admin": [
            ("Register a student", "academics:student_add", "students"),
            ("Review admissions", "academics:admission_list", "students"),
            ("Take attendance", "attendance:home", "attendance"),
            ("Manage fee invoices", "fees:invoice_list", "fees"),
            ("Enter examination results", "results:result_entry", "examinations"),
        ],
        "headmaster": [
            ("Review attendance", "attendance:home", "attendance"),
            ("Review examination results", "results:pending_approvals", "examinations"),
            ("View academic management", "academics:management_dashboard", "academics"),
            ("View fee invoices", "fees:invoice_list", "fees"),
        ],
        "teacher": [
            ("Take attendance", "attendance:home", "attendance"),
            ("Enter examination results", "results:result_entry", "examinations"),
            ("View academic management", "academics:management_dashboard", "academics"),
            ("Open timetable", "timetable:dashboard", "timetable"),
        ],
        "secretary": [
            ("Review admissions", "academics:admission_list", "students"),
            ("Register a student", "academics:student_add", "students"),
            ("Open student directory", "academics:student_list", "students"),
            ("Review attendance", "attendance:home", "attendance"),
        ],
        "central_bursar": [
            ("Open finance overview", "finance:basic_dashboard", "basic-finance"),
            ("Manage fee invoices", "fees:invoice_list", "fees"),
            ("Open accounting", "finance:accounting_dashboard", "accounting"),
        ],
    }
    dashboard_quick_actions = []
    for label, route_name, module_key in action_catalogue.get(role, []):
        if module_key not in active_keys:
            continue
        try:
            dashboard_quick_actions.append({"label": label, "url": reverse(route_name)})
        except NoReverseMatch:
            continue

    return render(request, "core/workspace.html", {
        "school": school,
        "dashboard_role_title": role_title,
        "dashboard_role_description": role_description,
        "dashboard_quick_actions": dashboard_quick_actions,
        "parent_children": parent_children,
        "student_portal": student_portal,
        "teacher_timetable_url": teacher_timetable_url,
        "sidebar_modules": sidebar_modules,
        "active_modules": active_modules,
        "active_module_keys": sorted(active_keys),
        "can_manage_modules": _can_manage_modules(request, membership),
        "show_ai_insights": show_ai_insights,
        "dashboard_stats": stats,
        "today": today,
        "school_role": role,
    })

@login_required
def developer_studio(request):
    """Admin-only extension workspace; GitHub source is inspected, never executed."""
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only school administrators can access Developer Studio.")

    from .github_extensions import GitHubInspectionError, inspect_public_repository
    from .manifests import validate_module_manifest

    manifest_text = ""
    validation = None
    if request.method == "POST":
        action = request.POST.get("action", "validate_manifest")

        if action == "connect_repository":
            repository_url = request.POST.get("repository_url", "").strip()
            try:
                remote = inspect_public_repository(repository_url)
                manifest, errors, warnings = validate_module_manifest(remote["manifest"])
                known_dependencies = set(
                    ModuleDefinition.objects.values_list("key", flat=True)
                )
                unknown_dependencies = sorted(
                    set(manifest.get("dependencies", [])) - known_dependencies
                )
                if unknown_dependencies:
                    warnings.append(
                        "Dependencies not present in the current catalogue: "
                        + ", ".join(unknown_dependencies) + "."
                    )
                checks = {
                    "ok": not errors,
                    "errors": errors,
                    "warnings": list(dict.fromkeys(warnings)),
                }
                submission = ExtensionSubmission.objects.filter(
                    school=school,
                    repository_owner=remote["owner"],
                    repository_name=remote["repository"],
                    branch=remote["branch"],
                ).first()
                if submission and submission.commit_sha != remote["commit_sha"]:
                    history = list(submission.version_history or [])
                    previous_version = (submission.manifest or {}).get("version", "")
                    incoming_version = manifest.get("version", "")
                    previous_tuple = _extension_version_tuple(previous_version)
                    incoming_tuple = _extension_version_tuple(incoming_version)
                    if previous_tuple and incoming_tuple and incoming_tuple <= previous_tuple:
                        errors.append(
                            f"Extension updates must increase the version number (current: {previous_version}, submitted: {incoming_version})."
                        )
                    snapshot = {
                        "commit_sha": submission.commit_sha,
                        "manifest": submission.manifest,
                        "validation_results": submission.validation_results,
                        "ci_status": submission.ci_status,
                        "ci_conclusion": submission.ci_conclusion,
                        "status": submission.status,
                        "reviewed_by_id": submission.reviewed_by_id,
                        "reviewed_at": submission.reviewed_at.isoformat() if submission.reviewed_at else None,
                        "review_notes": submission.review_notes,
                    }
                    if not any(item.get("commit_sha") == submission.commit_sha for item in history):
                        history.append(snapshot)
                    submission.version_history = history
                    submission.commit_sha = remote["commit_sha"]
                    submission.manifest = manifest if isinstance(manifest, dict) else {}
                    submission.validation_results = {
                        "ok": not errors,
                        "errors": errors,
                        "warnings": list(dict.fromkeys(warnings)),
                    }
                    submission.ci_status = remote["ci_status"]
                    submission.ci_conclusion = remote["ci_conclusion"]
                    submission.status = "draft"
                    submission.submitted_by = None
                    submission.submitted_at = None
                    submission.reviewed_by = None
                    submission.reviewed_at = None
                    submission.review_notes = ""
                    submission.save()
                elif submission:
                    submission.manifest = manifest if isinstance(manifest, dict) else {}
                    submission.validation_results = checks
                    submission.ci_status = remote["ci_status"]
                    submission.ci_conclusion = remote["ci_conclusion"]
                    submission.save(update_fields=("manifest", "validation_results", "ci_status", "ci_conclusion", "updated_at"))
                else:
                    submission = ExtensionSubmission.objects.create(
                        school=school,
                        repository_url=remote["repository_url"],
                        repository_owner=remote["owner"],
                        repository_name=remote["repository"],
                        branch=remote["branch"],
                        commit_sha=remote["commit_sha"],
                        manifest=manifest if isinstance(manifest, dict) else {},
                        validation_results=checks,
                        ci_status=remote["ci_status"],
                        ci_conclusion=remote["ci_conclusion"],
                        status="draft",
                    )
                if errors:
                    messages.warning(
                        request,
                        "Repository connected, but its manifest needs changes before review."
                    )
                else:
                    messages.success(
                        request,
                        "Repository inspected and saved as a draft. No extension code was downloaded or executed."
                    )
            except GitHubInspectionError as exc:
                messages.error(request, str(exc))
            except Exception:
                messages.error(
                    request,
                    "The repository could not be saved. Please retry; no extension code was executed."
                )
            return redirect("core:developer_studio")

        if action == "restore_approved_version":
            if not request.user.is_superuser:
                raise PermissionDenied("Only a BC Labs platform reviewer can restore an approved revision.")
            submission = get_object_or_404(
                ExtensionSubmission, pk=request.POST.get("submission_id"), school=school
            )
            target_sha = request.POST.get("commit_sha", "")
            history = list(submission.version_history or [])
            target = next((item for item in history if item.get("commit_sha") == target_sha), None)
            if not target or target.get("status") != "approved":
                messages.error(request, "Only a previously approved revision can be restored.")
            else:
                current = {
                    "commit_sha": submission.commit_sha,
                    "manifest": submission.manifest,
                    "validation_results": submission.validation_results,
                    "ci_status": submission.ci_status,
                    "ci_conclusion": submission.ci_conclusion,
                    "status": submission.status,
                    "reviewed_by_id": submission.reviewed_by_id,
                    "reviewed_at": submission.reviewed_at.isoformat() if submission.reviewed_at else None,
                    "review_notes": submission.review_notes,
                }
                if not any(item.get("commit_sha") == submission.commit_sha for item in history):
                    history.append(current)
                submission.version_history = history
                submission.commit_sha = target.get("commit_sha", "")
                submission.manifest = target.get("manifest", {})
                submission.validation_results = target.get("validation_results", {})
                submission.ci_status = target.get("ci_status", "unknown")
                submission.ci_conclusion = target.get("ci_conclusion", "")
                submission.status = "approved"
                submission.reviewed_by_id = target.get("reviewed_by_id")
                submission.reviewed_at = timezone.now()
                submission.review_notes = "Restored previously approved revision. Runtime package rollback is not available until extension installation is implemented."
                submission.save()
                messages.success(request, "Approved revision restored as the selected extension revision. No package code was deployed.")
            return redirect("core:developer_studio")

        if action in {"submit_review", "approve_extension", "reject_extension"}:
            submission = get_object_or_404(
                ExtensionSubmission, pk=request.POST.get("submission_id"), school=school
            )
            if action == "submit_review":
                if not submission.validation_results.get("ok"):
                    messages.error(request, "Fix manifest validation errors before submitting.")
                elif submission.status == "approved":
                    messages.info(request, "This extension has already been approved.")
                else:
                    submission.status = "submitted"
                    submission.submitted_by = request.user
                    submission.submitted_at = timezone.now()
                    submission.reviewed_by = None
                    submission.reviewed_at = None
                    submission.review_notes = ""
                    submission.save()
                    messages.success(request, "Extension submitted for platform review.")
            else:
                if not request.user.is_superuser:
                    raise PermissionDenied("Only a BC Labs platform reviewer can approve or reject extensions.")
                if submission.status != "submitted":
                    messages.error(request, "Only submitted extensions can be reviewed.")
                elif action == "approve_extension":
                    if not submission.validation_results.get("ok"):
                        messages.error(request, "Approval blocked: manifest validation has errors.")
                    elif submission.ci_status != "completed" or submission.ci_conclusion != "success":
                        messages.error(request, "Approval blocked: the latest CI run for this exact commit must succeed.")
                    else:
                        submission.status = "approved"
                        submission.reviewed_by = request.user
                        submission.reviewed_at = timezone.now()
                        submission.review_notes = request.POST.get("review_notes", "").strip()
                        submission.save()
                        messages.success(request, "Extension approved. It has not been installed or published.")
                else:
                    note = request.POST.get("review_notes", "").strip()
                    if not note:
                        messages.error(request, "Add a short review note when requesting changes.")
                    else:
                        submission.status = "rejected"
                        submission.reviewed_by = request.user
                        submission.reviewed_at = timezone.now()
                        submission.review_notes = note[:4000]
                        submission.save()
                        messages.success(request, "Changes requested. The extension remains uninstalled.")
            return redirect("core:developer_studio")

        if action == "validate_manifest":
            manifest_text = request.POST.get("manifest_json", "")
            try:
                payload = json.loads(manifest_text)
            except (json.JSONDecodeError, TypeError):
                validation = {
                    "ok": False,
                    "errors": ["The manifest is not valid JSON. Check commas, quotation marks and braces."],
                    "warnings": [],
                    "manifest": None,
                }
            else:
                normalised, errors, warnings = validate_module_manifest(payload)
                validation = {
                    "ok": not errors,
                    "errors": errors,
                    "warnings": warnings,
                    "manifest": normalised,
                }

    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(school=school).select_related("module")
    }
    module_rows = []
    for module in ModuleDefinition.objects.all():
        installation = installations.get(module.pk)
        if installation and installation.is_installed and installation.is_enabled and installation.has_valid_entitlement:
            status = "Active"
        elif installation and installation.is_installed:
            status = "Installed · inactive"
        else:
            status = "Catalogue only"
        module_rows.append({"module": module, "installation": installation, "status": status})

    submissions = ExtensionSubmission.objects.filter(school=school).select_related(
        "submitted_by", "reviewed_by"
    )
    return render(request, "core/developer_studio.html", {
        "school": school,
        "module_rows": module_rows,
        "manifest_text": manifest_text,
        "validation": validation,
        "extension_submissions": submissions,
        "is_platform_reviewer": request.user.is_superuser,
    })

@login_required
@ensure_csrf_cookie
def apps_catalogue(request):
    """Show the school module catalogue and each module's lifecycle state."""
    school, membership = _school_and_membership(request)
    ensure_core_modules(school)
    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(school=school).select_related("module")
    }

    modules = []
    sidebar_modules = []
    for module in ModuleDefinition.objects.filter(is_listed=True):
        installation = installations.get(module.pk)
        can_test_module = module.key == "hr-payroll" and bool(getattr(school, "is_demo", False))
        if can_test_module and module.availability_status != "available":
            status = "Testing · demo school only"
        elif module.availability_status == "planned":
            status = "Planned · coming soon"
        elif module.availability_status == "in_development":
            status = "In development"
        elif installation is None:
            status = "Available"
        elif not installation.is_installed:
            status = "Not installed"
        elif not installation.is_enabled:
            status = "Installed · inactive"
        elif module.requires_subscription and not installation.has_valid_entitlement:
            status = "Subscription required"
        else:
            status = "Active"

        is_active = bool(
            installation
            and installation.is_installed
            and installation.is_enabled
            and installation.has_valid_entitlement
        )
        can_access = bool(
            is_active and _user_can_access_module(request, membership, installation)
        )
        if is_active and not can_access:
            status = "Not assigned to your role"
        if not _can_manage_modules(request, membership) and not can_access:
            continue
        modules.append({
            "module": module,
            "installation": installation,
            "status": status,
            "is_active": is_active,
            "can_access": can_access,
            "can_install": _module_available_to_school(module, school),
        })
        if can_access:
            children = []
            for label, route_name in MODULE_NAVIGATION.get(module.key, []):
                try:
                    children.append({"label": label, "url": reverse(route_name)})
                except NoReverseMatch:
                    continue
            if module.key not in {"audit", "notifications"}:
                sidebar_modules.append({
                    "module": module,
                    "children": children,
                    "url": children[0]["url"] if children else "/apps/",
                })

    preferences = {p.module_id: p.sort_order for p in SchoolAppPreference.objects.filter(school=school, user=request.user)}
    modules.sort(key=lambda item: (preferences.get(item["module"].pk, 100000), item["module"].sort_order, item["module"].name.lower()))

    return render(request, "core/apps.html", {
        "school": school,
        "modules": modules,
        "can_manage_modules": _can_manage_modules(request, membership),
        "active_module_count": sum(item["can_access"] for item in modules),
        "sidebar_modules": sidebar_modules,
        "role_choices": SchoolUser.ROLE_CHOICES,
        "category_choices": ModuleDefinition.CATEGORY_CHOICES,
    })


def _module_action_json(request, module, installation, message, error=None):
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        return None
    return JsonResponse({
        "ok": error is None, "module_key": module.key, "module_name": module.name,
        "is_installed": bool(installation and installation.is_installed),
        "is_enabled": bool(installation and installation.is_enabled and installation.has_valid_entitlement),
        "message": message, "error": error or "",
    }, status=400 if error else 200)

@login_required
@require_POST
def install_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can install applications.")
    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    if not _module_available_to_school(module, school):
        message = f"{module.name} is not yet available to install."
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": message}, status=400)
        messages.info(request, message)
        return redirect("core:apps")
    try:
        installation = install_module(school=school, module_key=module.key, actor=request.user)
        record_event(school=school, actor=request.user, action="install", module=module.key, summary=f"Installed {module.name}", obj=installation, request=request)
        try:
            installation = activate_module(school=school, module_key=module.key, actor=request.user)
        except ValidationError as activation_error:
            message = f"{module.name} is installed, but needs attention: " + " ".join(activation_error.messages)
            messages.warning(request, message)
        else:
            record_event(school=school, actor=request.user, action="activate", module=module.key, summary=f"Activated {module.name} after installation", obj=installation, request=request)
            message = f"{module.name} is installed and active. It is now available in your workspace."
            messages.success(request, message)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "error": message}, status=400)
        messages.error(request, message)
        return redirect("core:apps")
    ajax = _module_action_json(request, module, installation, message)
    return ajax if ajax is not None else redirect("core:apps")

@login_required
@require_POST
def activate_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can activate applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    if not _module_available_to_school(module, school):
        message = f"{module.name} is still on the roadmap and cannot be activated yet."
        ajax = _module_action_json(request, module, None, message, error=message)
        if ajax is not None:
            return ajax
        messages.info(request, message)
        return redirect("core:apps")
    installation = SchoolModule.objects.filter(school=school, module=module).first()
    try:
        installation = activate_module(school=school, module_key=module.key, actor=request.user)
        record_event(school=school, actor=request.user, action="activate", module=module.key, summary=f"Activated {module.name}", obj=installation, request=request)
        message = f"{module.name} is now active."
        messages.success(request, message)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        ajax = _module_action_json(request, module, installation, message, error=message)
        if ajax is not None:
            return ajax
        messages.error(request, message)
        return redirect("core:apps")
    ajax = _module_action_json(request, module, installation, message)
    return ajax if ajax is not None else redirect("core:apps")


@login_required
@require_POST
def deactivate_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can deactivate applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    try:
        installation = deactivate_module(school=school, module_key=module.key)
        record_event(school=school, actor=request.user, action="deactivate", module=module.key, summary=f"Deactivated {module.name}; existing data retained", obj=installation, request=request)
        message = f"{module.name} has been deactivated. Its data has been preserved."
        messages.success(request, message)
    except ValidationError as exc:
        message = " ".join(exc.messages)
        ajax = _module_action_json(request, module, locals().get("installation"), message, error=message)
        if ajax is not None:
            return ajax
        messages.error(request, message)
        return redirect("core:apps")
    ajax = _module_action_json(request, module, installation, message)
    return ajax if ajax is not None else redirect("core:apps")


@login_required
@require_POST
def update_module_roles(request, module_key):
    """Set which school roles can access an installed application."""
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can manage application access.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    installation = get_object_or_404(
        SchoolModule, school=school, module=module, is_installed=True
    )

    previous_roles = list(installation.allowed_roles)
    if request.POST.get("allow_all_roles") == "on":
        installation.allowed_roles = []
    else:
        selected_roles = request.POST.getlist("allowed_roles")
        valid_roles = {value for value, _label in SchoolUser.ROLE_CHOICES}
        if not selected_roles or any(role not in valid_roles for role in selected_roles):
            message = "Select at least one valid role, or choose all active school members."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "error": message}, status=400)
            messages.error(request, message)
            return redirect("core:apps")
        installation.allowed_roles = selected_roles

    installation.save(update_fields=("allowed_roles", "updated_at"))
    record_event(school=school, actor=request.user, action="access", module=module.key, summary=f"Updated role access for {module.name}", obj=installation, changes={"allowed_roles": {"before": previous_roles, "after": list(installation.allowed_roles)}}, request=request)
    message = f"Access rules for {module.name} have been updated."
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": message, "allowed_roles": installation.allowed_roles, "all_roles": not bool(installation.allowed_roles)})
    messages.success(request, message)
    if request.POST.get("return_to") == "access_control":
        return redirect("access_control")
    return redirect("core:apps")


@login_required
def app_detail(request, module_key):
    """Show a full app profile before the school decides to install it."""
    school, membership = _school_and_membership(request)
    ensure_core_modules(school)
    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    installation = SchoolModule.objects.filter(school=school, module=module).first()
    can_manage = _can_manage_modules(request, membership)
    can_access = bool(installation and installation.is_installed and installation.is_enabled and installation.has_valid_entitlement and _user_can_access_module(request, membership, installation))
    if not can_manage and not can_access:
        raise PermissionDenied("You do not have permission to view this application.")
    workspace_url = "/apps/"
    if MODULE_NAVIGATION.get(module.key):
        try:
            workspace_url = reverse(MODULE_NAVIGATION[module.key][0][1])
        except NoReverseMatch:
            pass
    return render(request, "core/app_detail.html", {
        "school": school, "module": module, "installation": installation,
        "can_manage_modules": can_manage, "is_active": can_access,
        "is_enabled": bool(installation and installation.is_installed and installation.is_enabled and installation.has_valid_entitlement),
        "is_installed": bool(installation and installation.is_installed),
        "workspace_url": workspace_url,
        "can_test_module": module.key == "hr-payroll" and bool(getattr(school, "is_demo", False)),
        "role_choices": SchoolUser.ROLE_CHOICES,
    })


@login_required
@require_POST
def save_app_order(request):
    """Persist only the current user's visible app ordering."""
    school, membership = _school_and_membership(request)
    try:
        payload = json.loads(request.body.decode("utf-8"))
        keys = payload.get("module_keys", [])
        scope = payload.get("scope", "catalogue")
        if (not isinstance(keys, list) or len(keys) > 200
                or any(not isinstance(key, str) for key in keys)
                or len(keys) != len(set(keys))
                or scope not in {"workspace", "catalogue"}):
            raise ValueError("Invalid app order.")
    except (ValueError, UnicodeDecodeError, AttributeError, TypeError):
        return JsonResponse({"ok": False, "error": "Invalid app order."}, status=400)

    if scope == "workspace" or not _can_manage_modules(request, membership):
        installed = SchoolModule.objects.filter(
            school=school, is_installed=True, is_enabled=True
        ).select_related("module")
        visible = [
            item.module.key for item in installed
            if item.module.is_listed and item.has_valid_entitlement
            and _user_can_access_module(request, membership, item)
        ]
    else:
        visible = list(ModuleDefinition.objects.filter(is_listed=True).values_list("key", flat=True))

    if set(keys) != set(visible):
        return JsonResponse({"ok": False, "error": "The app list has changed. Refresh and try again."}, status=400)
    modules = {m.key: m for m in ModuleDefinition.objects.filter(key__in=keys)}
    with transaction.atomic():
        for index, key in enumerate(keys, start=1):
            SchoolAppPreference.objects.update_or_create(
                school=school, user=request.user, module=modules[key],
                defaults={"sort_order": index * 10},
            )
    return JsonResponse({"ok": True, "saved": len(keys)})



@login_required
@require_POST
def uninstall_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can uninstall applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    try:
        installation = uninstall_module(school=school, module_key=module.key)
        record_event(
            school=school, actor=request.user, action="uninstall",
            module=module.key,
            summary=f"Uninstalled {module.name}; school data retained",
            obj=installation, request=request,
        )
        messages.success(
            request,
            f"{module.name} has been removed from the installed apps list. Existing records have been retained.",
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("core:apps")
