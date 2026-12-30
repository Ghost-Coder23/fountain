from calendar import monthrange
from datetime import date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.db import transaction

from core.services import user_can_access_module
from core.utils import get_default_school
from schools.campus_services import get_accessible_campuses
from schools.models import SchoolUser

from .forms import AssetForm, MaintenanceWorkOrderForm, MaintenanceManagementForm, MaintenanceScheduleForm
from .models import Asset, MaintenanceWorkOrder, MaintenanceSchedule


def _scope(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school is available for this account.")
    if not user_can_access_module(user=request.user, school=school, module_key="assets-maintenance"):
        raise PermissionDenied("Assets & Maintenance is not enabled for this account.")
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
        "today": timezone.localdate(),
        "schedules": MaintenanceSchedule.objects.filter(school=school, campus__in=campuses, is_active=True).select_related("asset", "campus", "assigned_to")[:100],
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
    previous_status = order.status
    form = MaintenanceManagementForm(
        request.POST or None, instance=order, school=school
    )
    if request.method == "POST" and form.is_valid():
        new_status = form.cleaned_data["status"]
        if new_status not in transitions.get(previous_status, set()):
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
def schedule_create(request):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can create preventive maintenance schedules.")
    form = MaintenanceScheduleForm(
        request.POST or None, school=school, campuses=campuses
    )
    form.instance.school = school
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Preventive maintenance schedule created.")
        return redirect("assets:dashboard")
    return render(request, "assets/schedule_form.html", {"form": form})


@login_required
def schedule_edit(request, pk):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can edit preventive maintenance schedules.")
    schedule = get_object_or_404(
        MaintenanceSchedule, pk=pk, school=school, campus__in=campuses
    )
    form = MaintenanceScheduleForm(
        request.POST or None, instance=schedule, school=school, campuses=campuses
    )
    form.instance.school = school
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Preventive maintenance schedule updated.")
        return redirect("assets:dashboard")
    return render(request, "assets/schedule_form.html", {"form": form, "heading": "Edit preventive maintenance schedule"})


def _advance_schedule_date(value, months):
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return date(year, month, day)


@login_required
@require_POST
def generate_scheduled_work_order(request, pk):
    school, membership, campuses = _scope(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only school administrators can generate scheduled maintenance work.")
    with transaction.atomic():
        schedule = get_object_or_404(
            MaintenanceSchedule.objects.select_for_update(),
            pk=pk, school=school, campus__in=campuses, is_active=True,
        )
        today = timezone.localdate()
        if schedule.next_due_date > today:
            messages.error(request, "This preventive maintenance task is not due yet.")
            return redirect("assets:dashboard")
        due_date = schedule.next_due_date
        if schedule.last_generated_for == due_date:
            messages.error(request, "A work order has already been generated for this scheduled date.")
            return redirect("assets:dashboard")
        order = MaintenanceWorkOrder.objects.create(
            school=school, campus=schedule.campus, asset=schedule.asset,
            title=schedule.title, description=schedule.description or schedule.title,
            priority=MaintenanceWorkOrder.Priority.NORMAL,
            status=MaintenanceWorkOrder.Status.SCHEDULED,
            requested_by=request.user, assigned_to=schedule.assigned_to,
            scheduled_for=due_date,
        )
        months = {
            MaintenanceSchedule.Frequency.MONTHLY: 1,
            MaintenanceSchedule.Frequency.QUARTERLY: 3,
            MaintenanceSchedule.Frequency.SEMIANNUAL: 6,
            MaintenanceSchedule.Frequency.ANNUAL: 12,
        }[schedule.frequency]
        next_due = _advance_schedule_date(due_date, months)
        while next_due <= today:
            next_due = _advance_schedule_date(next_due, months)
        schedule.last_generated_for = due_date
        schedule.next_due_date = next_due
        schedule.save(update_fields=["last_generated_for", "next_due_date", "updated_at"])
        schedule.asset.status = Asset.Status.MAINTENANCE
        schedule.asset.save()
    messages.success(request, f"Work order #{order.pk} created from the preventive maintenance schedule.")
    return redirect("assets:dashboard")


@login_required
def work_order_create(request):
    school, membership, campuses = _scope(request)
    form = MaintenanceWorkOrderForm(
        request.POST or None, school=school, campuses=campuses
    )
    # ModelForm validation calls model.clean(); set the excluded ownership
    # fields before validation so a valid same-school asset is accepted.
    form.instance.school = school
    form.instance.requested_by = request.user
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
