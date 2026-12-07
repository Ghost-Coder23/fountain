from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from .campus_forms import CampusAssignmentForm, CampusForm
from .models import Campus, CampusUserAssignment, SchoolUser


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
        messages.success(request, f"{campus.name} has been added.")
    else:
        messages.error(request, "Please correct the campus details and try again.")
    return redirect("schools:campuses")


@login_required
@require_POST
def campus_update(request, campus_id):
    school = _school_admin(request)
    campus = get_object_or_404(Campus, pk=campus_id, school=school)
    form = CampusForm(request.POST, instance=campus, school=school)
    if form.is_valid():
        form.save()
        messages.success(request, f"{campus.name} has been updated.")
    else:
        messages.error(request, "Campus details were not saved. Check the fields and try again.")
    return redirect("schools:campuses")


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
        messages.success(
            request,
            f"{assignment.school_user.user.get_full_name() or assignment.school_user.user.username} was assigned to {campus.name}.",
        )
    else:
        messages.error(request, "The campus assignment could not be saved. Check the selected user and details.")
    return redirect("schools:campuses")


@login_required
@require_POST
def campus_assignment_deactivate(request, assignment_id):
    school = _school_admin(request)
    assignment = get_object_or_404(
        CampusUserAssignment, pk=assignment_id, campus__school=school
    )
    assignment.is_active = False
    assignment.is_primary = False
    assignment.save(update_fields=("is_active", "is_primary", "updated_at"))
    messages.success(request, "The campus assignment has been deactivated.")
    return redirect("schools:campuses")
