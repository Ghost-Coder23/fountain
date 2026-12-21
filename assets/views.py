from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from schools.campus_services import get_accessible_campuses
from schools.models import SchoolUser

from .forms import AssetForm, MaintenanceWorkOrderForm, MaintenanceManagementForm
from .models import Asset, MaintenanceWorkOrder


def _scope(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school is available for this account.")
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not request.user.is_superuser and membership is None:
        raise PermissionDenied("You do not have access to this school's assets.")
    campuses = get_accessible_campuses(request.user, school)
    return school, membership, campuses


def _can_manage(membership, user):
    return user.is_superuser or (membership and membership.role in {"admin", "headmaster"})


@login_required
def dashboard(request):
    school, membership, campuses = _scope(request)
    assets = Asset.objects.filter(school=school, campus__in=campuses).select_related("campus")
    orders = MaintenanceWorkOrder.objects.filter(
        school=school, campus__in=campuses
    ).select_related("asset", "campus", "requested_by", "assigned_to")
    context = {
        "assets": assets[:100],
        "work_orders": orders[:100],
        "asset_count": assets.count(),
        "in_service_count": assets.filter(status=Asset.Status.ACTIVE).count(),
        "maintenance_count": assets.filter(status=Asset.Status.MAINTENANCE).count(),
        "open_work_orders": orders.exclude(status__in=[MaintenanceWorkOrder.Status.COMPLETED, MaintenanceWorkOrder.Status.CANCELLED]).count(),
        "can_manage": _can_manage(membership, request.user),
        "work_order_status_choices": MaintenanceWorkOrder.Status.choices,
    }
    return render(request, "assets/dashboard.html", context)


@login_required
def asset_create(request):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can register or edit school assets.")
    form = AssetForm(
        request.POST or None, school=school, campuses=campuses
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Asset registered successfully.")
        return redirect("assets:dashboard")
    return render(request, "assets/asset_form.html", {"form": form, "heading": "Register asset"})


@login_required
def asset_edit(request, pk):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can edit school assets.")
    asset = get_object_or_404(Asset, pk=pk, school=school, campus__in=campuses)
    form = AssetForm(request.POST or None, instance=asset, school=school, campuses=campuses)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Asset details updated.")
        return redirect("assets:dashboard")
    return render(request, "assets/asset_form.html", {"form": form, "heading": "Edit asset"})


@login_required
def work_order_manage(request, pk):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can manage maintenance work orders.")
    order = get_object_or_404(
        MaintenanceWorkOrder.objects.select_related("asset"),
        pk=pk, school=school, campus__in=campuses,
    )
    transitions = {
        MaintenanceWorkOrder.Status.REQUESTED: {MaintenanceWorkOrder.Status.REQUESTED, MaintenanceWorkOrder.Status.APPROVED, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.APPROVED: {MaintenanceWorkOrder.Status.APPROVED, MaintenanceWorkOrder.Status.SCHEDULED, MaintenanceWorkOrder.Status.IN_PROGRESS, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.SCHEDULED: {MaintenanceWorkOrder.Status.SCHEDULED, MaintenanceWorkOrder.Status.IN_PROGRESS, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.IN_PROGRESS: {MaintenanceWorkOrder.Status.IN_PROGRESS, MaintenanceWorkOrder.Status.COMPLETED, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.COMPLETED: {MaintenanceWorkOrder.Status.COMPLETED},
        MaintenanceWorkOrder.Status.CANCELLED: {MaintenanceWorkOrder.Status.CANCELLED},
    }
    form = MaintenanceManagementForm(
        request.POST or None, instance=order, school=school
    )
    if request.method == "POST" and form.is_valid():
        new_status = form.cleaned_data["status"]
        if new_status not in transitions.get(order.status, set()):
            form.add_error("status", "That status transition is not allowed.")
        else:
            managed_order = form.save(commit=False)
            managed_order.school = school
            managed_order.save()
            has_open_orders = order.asset.work_orders.exclude(
                status__in=[MaintenanceWorkOrder.Status.COMPLETED, MaintenanceWorkOrder.Status.CANCELLED]
            ).exists()
            order.asset.status = Asset.Status.MAINTENANCE if has_open_orders else Asset.Status.ACTIVE
            order.asset.save()
            messages.success(request, "Maintenance work order updated.")
            return redirect("assets:dashboard")
    return render(request, "assets/work_order_manage.html", {"form": form, "order": order})


@login_required
def work_order_create(request):
    school, membership, campuses = _scope(request)
    form = MaintenanceWorkOrderForm(
        request.POST or None, school=school, campuses=campuses
    )
    if request.method == "POST" and form.is_valid():
        order = form.save(commit=False)
        order.school = school
        order.requested_by = request.user
        order.save()
        Asset.objects.filter(pk=order.asset_id, school=school).update(status=Asset.Status.MAINTENANCE)
        messages.success(request, "Maintenance request submitted.")
        return redirect("assets:dashboard")
    return render(request, "assets/work_order_form.html", {"form": form})


@login_required
@require_POST
def work_order_update(request, pk):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can update maintenance work orders.")
    order = get_object_or_404(
        MaintenanceWorkOrder.objects.select_related("asset"),
        pk=pk, school=school, campus__in=campuses,
    )
    status = request.POST.get("status", "")
    transitions = {
        MaintenanceWorkOrder.Status.REQUESTED: {MaintenanceWorkOrder.Status.APPROVED, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.APPROVED: {MaintenanceWorkOrder.Status.SCHEDULED, MaintenanceWorkOrder.Status.IN_PROGRESS, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.SCHEDULED: {MaintenanceWorkOrder.Status.IN_PROGRESS, MaintenanceWorkOrder.Status.CANCELLED},
        MaintenanceWorkOrder.Status.IN_PROGRESS: {MaintenanceWorkOrder.Status.COMPLETED, MaintenanceWorkOrder.Status.CANCELLED},
    }
    if status not in transitions.get(order.status, set()):
        messages.error(request, "That maintenance status transition is not allowed.")
        return redirect("assets:dashboard")
    order.status = status
    order.completed_at = timezone.now() if status == MaintenanceWorkOrder.Status.COMPLETED else None
    order.save()
    # An asset remains under maintenance while any non-terminal work order is open.
    has_open_orders = order.asset.work_orders.exclude(
        status__in=[MaintenanceWorkOrder.Status.COMPLETED, MaintenanceWorkOrder.Status.CANCELLED]
    ).exists()
    order.asset.status = Asset.Status.MAINTENANCE if has_open_orders else Asset.Status.ACTIVE
    order.asset.save()
    messages.success(request, "Maintenance work order updated.")
    return redirect("assets:dashboard")
