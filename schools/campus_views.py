from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from .campus_forms import CampusAssignmentForm, CampusForm
from .models import Campus, CampusUserAssignment, SchoolUser
from .views import _report_form_errors
from audittrail.services import record_event


def _school_admin(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not request.user.is_superuser and (
        membership is None or membership.role not in {"admin", "headmaster"}
    ):
        raise PermissionDenied("Only authorised school administrators can manage campuses.")
    return school


@login_required
def campus_list(request):
    school = _school_admin(request)
    campus_cards = []
    for campus in Campus.objects.filter(school=school):
        campus_cards.append({
            "campus": campus,
            "form": CampusForm(instance=campus, school=school),
            "assignment_form": CampusAssignmentForm(school=school, campus=campus),
            "assignments": CampusUserAssignment.objects.filter(
                campus=campus, is_active=True
            ).select_related("school_user__user"),
        })
    return render(request, "schools/campuses.html", {
        "school": school,
        "campus_cards": campus_cards,
        "create_form": CampusForm(school=school),
        "active_campus_count": Campus.objects.filter(school=school, is_active=True).count(),
    })


@login_required
@require_POST
def campus_create(request):
    school = _school_admin(request)
    form = CampusForm(request.POST, school=school)
    if form.is_valid():
        campus = form.save(commit=False)
        campus.school = school
        campus.is_default = False
        campus.save()
        record_event(school=school, campus=campus, actor=request.user, action="create", module="users", obj=campus, summary=f"Created campus {campus.name}", changes={"name": campus.name, "code": campus.code, "is_active": campus.is_active}, request=request)
        messages.success(request, f"{campus.name} has been added.")
    else:
        _report_form_errors(request, form, "The campus was not added.")
    return redirect("campuses")


@login_required
@require_POST
def campus_update(request, campus_id):
    school = _school_admin(request)
    campus = get_object_or_404(Campus, pk=campus_id, school=school)
    # Validation writes the submitted values onto the instance: read the old ones first.
    before = {"name": campus.name, "code": campus.code, "is_active": campus.is_active}
    form = CampusForm(request.POST, instance=campus, school=school)
    if form.is_valid():
        campus = form.save()
        after = {"name": campus.name, "code": campus.code, "is_active": campus.is_active}
        changes = {key: {"before": before[key], "after": after[key]} for key in before if before[key] != after[key]}
        if changes:
            record_event(school=school, campus=campus, actor=request.user, action="update", module="users", obj=campus, summary=f"Updated campus {campus.name}", changes=changes, request=request)
        messages.success(request, f"{campus.name} has been updated.")
    else:
        _report_form_errors(request, form, "Campus details were not saved.")
    return redirect("campuses")


@login_required
@require_POST
def campus_assign_user(request, campus_id):
    school = _school_admin(request)
    campus = get_object_or_404(Campus, pk=campus_id, school=school)
    member = get_object_or_404(
        SchoolUser, pk=request.POST.get("school_user"), school=school, is_active=True
    )
    existing = CampusUserAssignment.objects.filter(
        school_user=member, campus=campus
    ).first()
    before = None if existing is None else {"role": existing.role, "is_active": existing.is_active, "is_primary": existing.is_primary}
    form = CampusAssignmentForm(
        request.POST, instance=existing, school=school, campus=campus
    )
    if form.is_valid():
        assignment = form.save(commit=False)
        assignment.campus = campus
        with transaction.atomic():
            if assignment.is_primary:
                CampusUserAssignment.objects.filter(
                    school_user=assignment.school_user, is_primary=True
                ).exclude(pk=assignment.pk).update(is_primary=False)
            assignment.save()
        after = {"role": assignment.role, "is_active": assignment.is_active, "is_primary": assignment.is_primary}
        if before != after:
            record_event(school=school, campus=campus, actor=request.user, action="access", module="users", obj=assignment, summary=f"Changed campus access for {assignment.school_user.user.get_full_name() or assignment.school_user.user.username}", changes={"before": before, "after": after}, request=request)
        messages.success(
            request,
            f"{assignment.school_user.user.get_full_name() or assignment.school_user.user.username} was assigned to {campus.name}.",
        )
    else:
        _report_form_errors(request, form, "The campus assignment could not be saved.")
    return redirect("campuses")


@login_required
@require_POST
def campus_assignment_deactivate(request, assignment_id):
    school = _school_admin(request)
    assignment = get_object_or_404(
        CampusUserAssignment, pk=assignment_id, campus__school=school
    )
    before = {"is_active": assignment.is_active, "is_primary": assignment.is_primary}
    assignment.is_active = False
    assignment.is_primary = False
    assignment.save(update_fields=("is_active", "is_primary", "updated_at"))
    record_event(school=school, campus=assignment.campus, actor=request.user, action="access", module="users", obj=assignment, summary=f"Deactivated campus access for {assignment.school_user.user.get_full_name() or assignment.school_user.user.username}", changes={"before": before, "after": {"is_active": False, "is_primary": False}}, request=request)
    messages.success(request, "The campus assignment has been deactivated.")
    return redirect("campuses")
