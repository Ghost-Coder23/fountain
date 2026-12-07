"""Authenticated AcademiaLink application catalogue and module controls."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from schools.models import SchoolUser
from core.utils import get_default_school
from .models import ModuleDefinition, SchoolModule
from .services import (
    activate_module, deactivate_module, ensure_core_modules, install_module,
)


def _school_and_membership(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")

    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")

    return school, membership


def _can_manage_modules(request, membership):
    return request.user.is_superuser or (
        membership is not None and membership.role in {"admin", "headmaster"}
    )


@login_required
def apps_catalogue(request):
    """Show the school module catalogue and each module's lifecycle state."""
    school, membership = _school_and_membership(request)
    ensure_core_modules(school)
    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(school=school).select_related("module")
    }

    modules = []
    for module in ModuleDefinition.objects.filter(is_listed=True):
        installation = installations.get(module.pk)
        if installation is None:
            status = "Available"
        elif not installation.is_installed:
            status = "Not installed"
        elif not installation.is_enabled:
            status = "Installed · inactive"
        elif module.requires_subscription and not installation.has_valid_entitlement:
            status = "Subscription required"
        else:
            status = "Active"

        modules.append({
            "module": module,
            "installation": installation,
            "status": status,
            "is_active": bool(
                installation
                and installation.is_installed
                and installation.is_enabled
                and installation.has_valid_entitlement
            ),
        })

    return render(request, "core/apps.html", {
        "school": school,
        "modules": modules,
        "can_manage_modules": _can_manage_modules(request, membership),
        "active_module_count": sum(item["is_active"] for item in modules),
    })


@login_required
@require_POST
def install_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can install applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    try:
        install_module(school=school, module_key=module.key, actor=request.user)
        messages.success(request, f"{module.name} has been installed. Activate it when its dependencies are ready.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("core:apps")


@login_required
@require_POST
def activate_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can activate applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    try:
        activate_module(school=school, module_key=module.key, actor=request.user)
        messages.success(request, f"{module.name} is now active.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("core:apps")


@login_required
@require_POST
def deactivate_school_module(request, module_key):
    school, membership = _school_and_membership(request)
    if not _can_manage_modules(request, membership):
        raise PermissionDenied("Only authorised school administrators can deactivate applications.")

    module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
    try:
        deactivate_module(school=school, module_key=module.key)
        messages.success(request, f"{module.name} has been deactivated. Its data has been preserved.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    return redirect("core:apps")
