from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from datetime import date
from decimal import Decimal
from calendar import monthrange
import uuid
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
import json
import hashlib
import secrets
from decimal import InvalidOperation
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST, require_http_methods
from core.utils import get_default_school
from core.services import user_can_access_module
from core.permissions import has_school_permission
from schools.models import Campus, CampusUserAssignment, SchoolUser
from academics.models import ParentStudentLink
from notifications.models import Notification
from fees.models import FeeInvoice, FeeStructure
from .models import TransportDriver, TransportVehicle, TransportRoute, RouteStop, StudentTransportAllocation, TransportRun, TransportRunAttendance, VehicleMaintenance, TransportIncident, TransportFeeSchedule, TransportFeeCharge
from .forms import DriverForm, VehicleForm, RouteForm, RouteStopForm, AllocationForm, TransportRunForm, RunAttendanceForm, VehicleMaintenanceForm, TransportIncidentForm, TransportFeeScheduleForm



def _notify_student_parents(*, school, student, title, message, notification_type="info"):
    """Send an in-app notice only to explicitly linked parent/guardian accounts."""
    links = ParentStudentLink.objects.filter(
        school=school, student=student, parent__school=school,
        parent__role="parent", parent__is_active=True,
    ).select_related("parent__user")
    for link in links:
        Notification.objects.create(
            school=school, recipient=link.parent.user, title=title,
            message=message, notification_type=notification_type,
            link="/notifications/",
        )


def _notify_transport_staff(*, school, campus, title, message, notification_type="info"):
    recipients = {
        member.user_id: member.user
        for member in SchoolUser.objects.filter(
            school=school, role__in=("admin", "headmaster"), is_active=True
        ).select_related("user")
    }
    campus_heads = CampusUserAssignment.objects.filter(
        campus=campus, role="campus_head", is_active=True,
        school_user__is_active=True,
    ).select_related("school_user__user")
    for assignment in campus_heads:
        recipients[assignment.school_user.user_id] = assignment.school_user.user
    for recipient in recipients.values():
        Notification.objects.create(
            school=school, recipient=recipient, title=title,
            message=message, notification_type=notification_type,
            link="/transport/incidents/",
        )


def _school(request, action="read"):
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    if not user_can_access_module(user=request.user, school=school, module_key="transport"):
        raise PermissionDenied("Transport is not active for this school or your role cannot access it.")
    if not has_school_permission(request.user, "transport", action, school):
        raise PermissionDenied("Your role does not permit this Transport action.")
    return school


def _campuses(request, school):
    campuses = Campus.objects.filter(school=school, is_active=True)
    if request.user.is_superuser:
        return campuses
    member = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if member and member.role in {"admin", "headmaster"}:
        return campuses
    campus_ids = CampusUserAssignment.objects.filter(
        school_user=member, is_active=True
    ).values_list("campus_id", flat=True) if member else []
    return campuses.filter(pk__in=campus_ids)


@login_required
def dashboard(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    context = {
        "school": school,
        "metrics": [("Vehicles", TransportVehicle.objects.filter(school=school, campus__in=campuses).count()), ("Active drivers", TransportDriver.objects.filter(school=school, campus__in=campuses, is_active=True).count()), ("Active routes", TransportRoute.objects.filter(school=school, campus__in=campuses, is_active=True).count()), ("Students allocated", StudentTransportAllocation.objects.filter(school=school, campus__in=campuses, is_active=True).count())],
        "routes": TransportRoute.objects.filter(school=school, campus__in=campuses, is_active=True).select_related("campus", "vehicle", "driver").annotate(student_count=Count("allocations", filter=Q(allocations__is_active=True))),
        "today_runs": TransportRun.objects.filter(school=school, campus__in=campuses, service_date=timezone.localdate()).select_related("route", "route__driver", "route__vehicle"),
    }
    return render(request, "transport/dashboard.html", context)


@login_required
def drivers(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    items = [{"object": x, "cells": [x.name, x.phone, x.campus.name, x.licence_number or "—", "Active" if x.is_active else "Inactive"]} for x in TransportDriver.objects.filter(school=school, campus__in=campuses).select_related("campus")]
    return render(request, "transport/list.html", {"title": "Drivers", "items": items, "add_url": "transport:driver_add", "edit_base": "transport:driver_edit", "columns": ["Driver", "Phone", "Campus", "Licence", "Status"]})


@login_required
def driver_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    form = DriverForm(request.POST or None)
    form.instance.school = school
    form.fields["campus"].queryset = campuses
    form.fields["user"].queryset = form.fields["user"].queryset.filter(pk__in=SchoolUser.objects.filter(school=school, is_active=True).values_list("user_id", flat=True))
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Driver added."); return redirect("transport:drivers")
    return render(request, "transport/form.html", {"form": form, "title": "Add driver", "back_url": "transport:drivers"})


@login_required
def vehicles(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    items = [{"object": x, "cells": [x.registration_number, x.make_model or "—", x.capacity, x.get_status_display(), x.campus.name]} for x in TransportVehicle.objects.filter(school=school, campus__in=campuses).select_related("campus")]
    return render(request, "transport/list.html", {"title": "Vehicles", "items": items, "add_url": "transport:vehicle_add", "edit_base": "transport:vehicle_edit", "columns": ["Registration", "Make / model", "Seats", "Status", "Campus"]})


@login_required
def vehicle_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    form = VehicleForm(request.POST or None)
    form.fields["campus"].queryset = campuses
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Vehicle added."); return redirect("transport:vehicles")
    return render(request, "transport/form.html", {"form": form, "title": "Add vehicle", "back_url": "transport:vehicles"})


@login_required
def routes(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    items = TransportRoute.objects.filter(school=school, campus__in=campuses).select_related("campus", "vehicle", "driver").annotate(student_count=Count("allocations", filter=Q(allocations__is_active=True)))
    return render(request, "transport/routes.html", {"routes": items})


@login_required
def route_map(request, pk):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    route = get_object_or_404(TransportRoute.objects.select_related("campus", "vehicle", "driver"), pk=pk, school=school, campus__in=campuses)
    stops = list(route.stops.all())
    map_stops = [{"name": stop.name, "sequence": stop.sequence, "latitude": float(stop.latitude), "longitude": float(stop.longitude), "pickup_time": stop.pickup_time.strftime("%H:%M") if stop.pickup_time else "", "dropoff_time": stop.dropoff_time.strftime("%H:%M") if stop.dropoff_time else ""} for stop in stops if stop.latitude is not None and stop.longitude is not None]
    return render(request, "transport/route_map.html", {"route": route, "stops": stops, "map_stops_json": json.dumps(map_stops), "mapped_stop_count": len(map_stops)})


@login_required
def route_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    form = RouteForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["vehicle"].queryset = form.fields["vehicle"].queryset.filter(campus__in=campuses)
    form.fields["driver"].queryset = form.fields["driver"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Route created."); return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": "Create route", "back_url": "transport:routes"})


@login_required
def stop_add(request, pk):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    route = get_object_or_404(TransportRoute, pk=pk, school=school, campus__in=campuses)
    form = RouteStopForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        stop = form.save(commit=False); stop.route = route
        try:
            stop.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Route stop added."); return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": f"Add stop · {route.name}", "back_url": "transport:routes"})


@login_required
def allocations(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    items = StudentTransportAllocation.objects.filter(school=school, campus__in=campuses).select_related("student__user", "route", "pickup_stop", "dropoff_stop", "campus")
    return render(request, "transport/allocations.html", {"allocations": items})


@login_required
def allocation_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    form = AllocationForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["student"].queryset = form.fields["student"].queryset.filter(
        Q(current_class__campus__in=campuses)
    )
    form.fields["route"].queryset = form.fields["route"].queryset.filter(campus__in=campuses)
    form.fields["pickup_stop"].queryset = form.fields["pickup_stop"].queryset.filter(route__campus__in=campuses)
    form.fields["dropoff_stop"].queryset = form.fields["dropoff_stop"].queryset.filter(route__campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Student allocated to the transport route."); return redirect("transport:allocations")
    return render(request, "transport/form.html", {"form": form, "title": "Allocate student", "back_url": "transport:allocations"})

@login_required
def driver_edit(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(TransportDriver, pk=pk, school=school, campus__in=campuses)
    form = DriverForm(request.POST or None, instance=obj)
    form.fields["campus"].queryset = campuses
    form.fields["user"].queryset = form.fields["user"].queryset.filter(pk__in=SchoolUser.objects.filter(school=school, is_active=True).values_list("user_id", flat=True))
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Driver updated.")
            return redirect("transport:drivers")
    return render(request, "transport/form.html", {"form": form, "title": "Edit driver", "back_url": "transport:drivers"})


@login_required
def vehicle_edit(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(TransportVehicle, pk=pk, school=school, campus__in=campuses)
    form = VehicleForm(request.POST or None, instance=obj)
    form.fields["campus"].queryset = campuses
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Vehicle updated.")
            return redirect("transport:vehicles")
    return render(request, "transport/form.html", {"form": form, "title": "Edit vehicle", "back_url": "transport:vehicles"})


@login_required
def route_edit(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(TransportRoute, pk=pk, school=school, campus__in=campuses)
    form = RouteForm(request.POST or None, instance=obj, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["vehicle"].queryset = form.fields["vehicle"].queryset.filter(campus__in=campuses)
    form.fields["driver"].queryset = form.fields["driver"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Route updated.")
            return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": "Edit route", "back_url": "transport:routes"})


@login_required
def stop_edit(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(RouteStop, pk=pk, route__school=school, route__campus__in=campuses)
    form = RouteStopForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Route stop updated.")
            return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": "Edit stop", "back_url": "transport:routes"})


@login_required
def allocation_edit(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(StudentTransportAllocation, pk=pk, school=school, campus__in=campuses)
    form = AllocationForm(request.POST or None, instance=obj, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["student"].queryset = form.fields["student"].queryset.filter(Q(current_class__campus__in=campuses))
    form.fields["route"].queryset = form.fields["route"].queryset.filter(campus__in=campuses)
    form.fields["pickup_stop"].queryset = form.fields["pickup_stop"].queryset.filter(route__campus__in=campuses)
    form.fields["dropoff_stop"].queryset = form.fields["dropoff_stop"].queryset.filter(route__campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        try:
            form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Student allocation updated.")
            return redirect("transport:allocations")
    return render(request, "transport/form.html", {"form": form, "title": "Edit student allocation", "back_url": "transport:allocations"})


@login_required
@require_POST
def allocation_end(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    obj = get_object_or_404(StudentTransportAllocation, pk=pk, school=school, campus__in=campuses, is_active=True)
    obj.is_active = False
    obj.end_date = max(timezone.localdate(), obj.start_date)
    obj.save()
    messages.success(request, "Student transport allocation ended.")
    return redirect("transport:allocations")


@login_required
def runs(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    run_list = TransportRun.objects.filter(school=school, campus__in=campuses).select_related("route", "route__vehicle", "route__driver", "campus")
    selected_date = request.GET.get("date", "").strip()
    parsed_date = parse_date(selected_date) if selected_date else None
    if parsed_date:
        run_list = run_list.filter(service_date=parsed_date)
    return render(request, "transport/runs.html", {"runs": run_list[:200], "selected_date": selected_date})


@login_required
def run_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    form = TransportRunForm(request.POST or None, school=school)
    form.fields["route"].queryset = form.fields["route"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        run = form.save(commit=False)
        run.school = school
        run.campus = run.route.campus
        run.created_by = request.user
        try:
            run.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Daily trip sheet created.")
            return redirect("transport:run_detail", pk=run.pk)
    return render(request, "transport/form.html", {"form": form, "title": "Create daily trip sheet", "back_url": "transport:runs"})


@login_required
def run_detail(request, pk):
    school = _school(request, "edit" if request.method == "POST" else "read")
    campuses = _campuses(request, school)
    run = get_object_or_404(TransportRun.objects.select_related("route", "route__vehicle", "route__driver", "campus"), pk=pk, school=school, campus__in=campuses)
    allocations = StudentTransportAllocation.objects.filter(
        school=school, route=run.route, start_date__lte=run.service_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=run.service_date)).select_related("student__user", "pickup_stop", "dropoff_stop")
    records = {item.allocation_id: item for item in run.attendance.select_related("marked_by")}
    rows = [{"allocation": allocation, "record": records.get(allocation.pk)} for allocation in allocations]
    if request.method == "POST":
        if run.status not in {"planned", "in_progress"}:
            raise PermissionDenied("Attendance cannot be changed after a trip is completed or cancelled.")
        allocation = get_object_or_404(allocations, pk=request.POST.get("allocation_id"))
        form = RunAttendanceForm(request.POST)
        if form.is_valid():
            status = form.cleaned_data["status"]
            invalid_direction = (run.direction == "pickup" and status == "dropped_off") or (run.direction == "dropoff" and status == "picked_up")
            if invalid_direction:
                form.add_error("status", "Choose a status appropriate for this trip direction.")
            else:
                previous = TransportRunAttendance.objects.filter(
                    run=run, allocation=allocation
                ).first()
                previous_status = previous.status if previous else None
                TransportRunAttendance.objects.update_or_create(
                    run=run, allocation=allocation,
                    defaults={"status": status, "notes": form.cleaned_data["notes"], "marked_by": request.user},
                )
                if status != previous_status and status in {"picked_up", "dropped_off", "absent"}:
                    journey_state = {
                        "picked_up": "has been picked up for the school journey",
                        "dropped_off": "has arrived at the school drop-off point",
                        "absent": "was marked absent from the scheduled school transport journey",
                    }[status]
                    _notify_student_parents(
                        school=school, student=allocation.student,
                        title="School transport update",
                        message=f"{allocation.student} {journey_state} on {run.service_date} ({run.route.name}).",
                        notification_type="attendance" if status == "absent" else "info",
                    )
                messages.success(request, f"Journey status updated for {allocation.student}.")
                return redirect("transport:run_detail", pk=run.pk)
    else:
        form = None
    return render(request, "transport/run_detail.html", {"run": run, "rows": rows, "attendance_form": form})


@login_required
@require_POST
def run_start(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    run = get_object_or_404(TransportRun.objects.select_related("route__vehicle", "route__driver"), pk=pk, school=school, campus__in=campuses, status="planned")
    if not run.route.is_active or not run.route.vehicle_id or run.route.vehicle.status != "available" or not run.route.driver_id or not run.route.driver.is_active:
        messages.error(request, "This route needs an active driver and an available vehicle before the trip can start.")
        return redirect("transport:run_detail", pk=run.pk)
    run.status = "in_progress"
    run.started_at = timezone.now()
    run.save()
    messages.success(request, "Trip marked as started.")
    return redirect("transport:run_detail", pk=run.pk)


@login_required
@require_POST
def run_complete(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    run = get_object_or_404(TransportRun, pk=pk, school=school, campus__in=campuses, status="in_progress")
    required_status = "picked_up" if run.direction == "pickup" else "dropped_off"
    allocations = StudentTransportAllocation.objects.filter(
        school=school, route=run.route, start_date__lte=run.service_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gte=run.service_date))
    marked_ids = set(run.attendance.filter(status__in=[required_status, "absent"]).values_list("allocation_id", flat=True))
    outstanding = allocations.exclude(pk__in=marked_ids).count()
    if outstanding:
        messages.error(request, f"Record the journey outcome for all students before completing this trip ({outstanding} unmarked).")
        return redirect("transport:run_detail", pk=run.pk)
    run.status = "completed"
    run.completed_at = timezone.now()
    run.save()
    messages.success(request, "Trip completed.")
    return redirect("transport:run_detail", pk=run.pk)


@login_required
@require_POST
def run_cancel(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    run = get_object_or_404(TransportRun, pk=pk, school=school, campus__in=campuses, status="planned")
    run.status = "cancelled"
    run.save()
    messages.success(request, "Planned trip cancelled.")
    return redirect("transport:runs")

def _require_transport_admin(request, school, action="read"):
    if not has_school_permission(request.user, "transport", action, school):
        raise PermissionDenied("Your role does not permit this Transport administration action.")
    return SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()


@login_required
def maintenance_records(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "read")
    items = VehicleMaintenance.objects.filter(school=school, campus__in=campuses).select_related("campus", "vehicle", "created_by")
    return render(request, "transport/maintenance.html", {"records": items[:200]})


@login_required
def maintenance_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "create")
    form = VehicleMaintenanceForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["vehicle"].queryset = form.fields["vehicle"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        record.school = school
        record.created_by = request.user
        try:
            record.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Vehicle maintenance scheduled.")
            return redirect("transport:maintenance")
    return render(request, "transport/form.html", {"form": form, "title": "Schedule vehicle maintenance", "back_url": "transport:maintenance"})


@login_required
@require_POST
def maintenance_complete(request, pk):
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "edit")
    record = get_object_or_404(VehicleMaintenance, pk=pk, school=school, campus__in=campuses, status__in=["scheduled", "in_progress"])
    record.status = "completed"
    record.completed_date = timezone.localdate()
    try:
        record.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Maintenance marked as completed.")
    return redirect("transport:maintenance")


@login_required
def incidents(request):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "read")
    items = TransportIncident.objects.filter(school=school, campus__in=campuses).select_related("campus", "route", "run", "allocation__student__user", "reported_by")
    return render(request, "transport/incidents.html", {"incidents": items[:200]})


@login_required
def incident_add(request):
    school = _school(request, "create")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "create")
    form = TransportIncidentForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["route"].queryset = form.fields["route"].queryset.filter(campus__in=campuses)
    form.fields["run"].queryset = form.fields["run"].queryset.filter(campus__in=campuses)
    form.fields["allocation"].queryset = form.fields["allocation"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        incident = form.save(commit=False)
        incident.school = school
        incident.reported_by = request.user
        try:
            incident.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            incident_level = "warning" if incident.severity in {"high", "critical"} else "info"
            _notify_transport_staff(
                school=school, campus=incident.campus,
                title="Transport incident recorded",
                message=f"A {incident.severity} transport incident ({incident.get_category_display()}) was recorded for {incident.route.name}. Review the incident register and follow-up actions.",
                notification_type=incident_level,
            )
            if incident.allocation_id and incident.severity in {"high", "critical"}:
                _notify_student_parents(
                    school=school, student=incident.allocation.student,
                    title="School transport incident notice",
                    message="The school has recorded a transport incident involving your learner. Please contact the school office for verified details and follow-up.",
                    notification_type="warning",
                )
            messages.success(request, "Transport incident recorded and the responsible school team has been notified.")
            return redirect("transport:incidents")
    return render(request, "transport/form.html", {"form": form, "title": "Record transport incident", "back_url": "transport:incidents"})


@login_required
@require_POST
def incident_resolve(request, pk):
    school = _school(request, "approve")
    campuses = _campuses(request, school)
    _require_transport_admin(request, school, "approve")
    incident = get_object_or_404(TransportIncident, pk=pk, school=school, campus__in=campuses)
    incident.status = "resolved"
    incident.resolved_at = timezone.now()
    incident.resolution_notes = request.POST.get("resolution_notes", "").strip()
    try:
        incident.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Transport incident marked as resolved.")
    return redirect("transport:incidents")



def _fee_school(request, action="read"):
    school = get_default_school()
    if not school or not user_can_access_module(
        user=request.user, school=school, module_key="fees"
    ):
        raise PermissionDenied("Fees is not active for this school or your role cannot access it.")
    if not has_school_permission(request.user, "fees", action, school):
        raise PermissionDenied("Your role does not permit this Fees action.")
    return school


def _require_transport_fee_billing(request, school, action="create"):
    if not user_can_access_module(user=request.user, school=school, module_key="fees"):
        raise PermissionDenied("The Fees application must be active before Transport invoices can be generated.")
    if not has_school_permission(request.user, "fees", action, school):
        raise PermissionDenied("Your role does not permit creating fee invoices.")
    return SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()


@login_required
def fee_schedules(request):
    school = _fee_school(request, "read")
    campuses = _campuses(request, school)
    _require_transport_fee_billing(request, school, "read")
    schedules = TransportFeeSchedule.objects.filter(
        school=school, route__campus__in=campuses
    ).select_related("route", "route__campus", "created_by")
    return render(request, "transport/fee_schedules.html", {
        "schedules": schedules,
        "month": timezone.localdate().month,
        "year": timezone.localdate().year,
        "month_choices": FeeStructure.MONTH_CHOICES,
    })


@login_required
@require_http_methods(["GET", "POST"])
def fee_schedule_add(request):
    school = _fee_school(request, "create")
    campuses = _campuses(request, school)
    _require_transport_fee_billing(request, school)
    form = TransportFeeScheduleForm(request.POST or None, school=school)
    form.fields["route"].queryset = form.fields["route"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        schedule = form.save(commit=False)
        schedule.school = school
        schedule.created_by = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        try:
            schedule.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Transport fee schedule saved.")
            return redirect("transport:fee_schedules")
    return render(request, "transport/form.html", {
        "form": form, "title": "Create transport fee schedule",
        "back_url": "transport:fee_schedules",
    })


@login_required
@require_POST
def fee_invoices_generate(request):
    school = _fee_school(request, "create")
    campuses = _campuses(request, school)
    membership = _require_transport_fee_billing(request, school)
    try:
        month = int(request.POST.get("month", ""))
        year = int(request.POST.get("year", ""))
        if month < 1 or month > 12 or year < 2000 or year > 2100:
            raise ValueError
    except (TypeError, ValueError):
        messages.error(request, "Choose a valid billing month and year.")
        return redirect("transport:fee_schedules")

    period_start = date(year, month, 1)
    last_day = monthrange(year, month)[1]
    period_end = date(year, month, last_day)
    schedules = TransportFeeSchedule.objects.filter(
        school=school, route__campus__in=campuses, is_active=True,
        effective_from__lte=period_end,
    ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=period_start)).select_related(
        "route", "route__campus"
    )

    created_count = 0
    skipped_count = 0
    with transaction.atomic():
        for schedule in schedules:
            allocations = StudentTransportAllocation.objects.select_for_update().filter(
                school=school, campus__in=campuses, route=schedule.route,
                is_active=True, start_date__lte=period_end,
            ).filter(Q(end_date__isnull=True) | Q(end_date__gte=period_start)).select_related(
                "student", "route"
            )
            for allocation in allocations:
                if TransportFeeCharge.objects.filter(
                    schedule=schedule, allocation=allocation, period_start=period_start
                ).exists():
                    skipped_count += 1
                    continue
                charge_start = max(period_start, allocation.start_date, schedule.effective_from)
                charge_end = min(
                    period_end,
                    allocation.end_date or period_end,
                    schedule.effective_to or period_end,
                )
                active_days = (charge_end - charge_start).days + 1
                if active_days <= 0:
                    continue
                amount = Decimal(schedule.amount)
                if schedule.prorate_partial_months and active_days < last_day:
                    amount = (amount * Decimal(active_days) / Decimal(last_day)).quantize(Decimal("0.01"))
                if amount <= 0:
                    continue
                due_date = date(year, month, min(schedule.due_day, last_day))
                invoice = FeeInvoice.objects.create(
                    school=school,
                    student=allocation.student,
                    fee_structure=None,
                    billing_month=month,
                    billing_year=year,
                    billing_period_start=period_start,
                    invoice_number=uuid.uuid4().hex[:10].upper(),
                    amount=amount,
                    currency=schedule.currency,
                    amount_paid=Decimal("0.00"),
                    balance=amount,
                    due_date=due_date,
                    issued_date=timezone.localdate(),
                    notes=f"Transport charge · {schedule.route.name} · {period_start:%B %Y}",
                    created_by=membership,
                )
                TransportFeeCharge.objects.create(
                    school=school, schedule=schedule, allocation=allocation,
                    invoice=invoice, period_start=period_start,
                    period_end=period_end, amount=amount, currency=schedule.currency,
                )
                created_count += 1

    messages.success(
        request,
        f"Created {created_count} transport invoice(s) for {period_start:%B %Y}; "
        f"skipped {skipped_count} duplicate allocation(s).",
    )
    return redirect("transport:fee_schedules")



def _location_payload(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        from decimal import Decimal
        latitude = Decimal(str(payload.get("latitude")))
        longitude = Decimal(str(payload.get("longitude")))
        accuracy = Decimal(str(payload["accuracy_metres"])) if payload.get("accuracy_metres") not in (None, "") else None
        speed = Decimal(str(payload["speed_kph"])) if payload.get("speed_kph") not in (None, "") else None
        heading = Decimal(str(payload["heading_degrees"])) if payload.get("heading_degrees") not in (None, "") else None
        numeric_values = [latitude, longitude] + [value for value in (accuracy, speed, heading) if value is not None]
        if any(not value.is_finite() for value in numeric_values):
            return None
    except (InvalidOperation, TypeError, ValueError):
        return None
    recorded_at = payload.get("recorded_at")
    parsed_at = None
    if recorded_at:
        from django.utils.dateparse import parse_datetime
        parsed_at = parse_datetime(recorded_at)
    return {"latitude": latitude, "longitude": longitude, "accuracy_metres": accuracy,
            "speed_kph": speed, "heading_degrees": heading, "recorded_at": parsed_at or timezone.now()}


@login_required
@require_POST
def driver_location_update(request, pk):
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    from .models import TransportLocationPing
    run = get_object_or_404(TransportRun.objects.select_related("route__driver", "route__vehicle"),
                            pk=pk, school=school, status="in_progress")
    driver = run.route.driver
    if not driver or driver.user_id != request.user.pk or not driver.is_active:
        raise PermissionDenied("This trip is not assigned to your driver account.")
    payload = _location_payload(request)
    if not payload:
        return JsonResponse({"error": "Provide valid GPS coordinates."}, status=400)
    ping = TransportLocationPing(school=run.school, campus=run.campus, run=run,
                                 vehicle=run.route.vehicle, source="driver_phone", **payload)
    try:
        ping.save()
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    return JsonResponse({"ok": True, "received_at": ping.received_at.isoformat()})


@csrf_exempt
@require_POST
def vehicle_device_location_update(request):
    from .models import TransportTrackingDevice, TransportLocationPing
    raw_token = request.headers.get("X-Transport-Device-Token", "").strip()
    if not raw_token:
        return JsonResponse({"error": "Device token required."}, status=401)
    digest = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    device = TransportTrackingDevice.objects.select_related("vehicle").filter(
        token_digest=digest, is_active=True, vehicle__status="available").first()
    if not device:
        return JsonResponse({"error": "Invalid or inactive tracking device."}, status=401)
    run = TransportRun.objects.filter(school=device.school, campus=device.campus,
        route__vehicle=device.vehicle, status="in_progress").order_by("-started_at").first()
    if not run:
        return JsonResponse({"error": "No active trip is assigned to this vehicle."}, status=409)
    payload = _location_payload(request)
    if not payload:
        return JsonResponse({"error": "Provide valid GPS coordinates."}, status=400)
    source = request.headers.get("X-Transport-Source", "vehicle_device").strip()
    if source not in {"vehicle_device", "driver_phone"}:
        return JsonResponse({"error": "Unsupported tracking source."}, status=400)
    ping = TransportLocationPing(school=device.school, campus=device.campus, run=run,
        vehicle=device.vehicle, device=device, source=source, **payload)
    try:
        ping.save()
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    device.last_seen_at = ping.received_at
    device.save(update_fields=["last_seen_at"])
    return JsonResponse({"ok": True, "received_at": ping.received_at.isoformat()})


def _tracking_snapshot(run):
    """Prefer a live vehicle tracker; fall back to the driver's phone when needed."""
    from datetime import timedelta
    from .models import TransportLocationPing

    now = timezone.now()
    pings = {
        source: run.location_pings.filter(source=source).order_by("-recorded_at").first()
        for source in ("vehicle_device", "driver_phone")
    }
    def age_seconds(ping):
        return max(0, int((now - ping.recorded_at).total_seconds())) if ping else None

    states = {}
    for source, ping in pings.items():
        age = age_seconds(ping)
        states[source] = {
            "label": "Vehicle GPS device" if source == "vehicle_device" else "Driver Android app",
            "state": "live" if age is not None and age <= 90 else (
                "delayed" if age is not None and age <= 300 else "offline"
            ),
            "last_seen_at": ping.recorded_at.isoformat() if ping else None,
            "age_seconds": age,
        }

    device_ping = pings["vehicle_device"]
    phone_ping = pings["driver_phone"]
    # A fresh device signal is primary. The Android/phone signal is a backup.
    selected = device_ping if states["vehicle_device"]["state"] == "live" else (
        phone_ping if states["driver_phone"]["state"] == "live" else None
    )
    if selected is None:
        candidates = [ping for ping in pings.values() if ping is not None]
        selected = max(candidates, key=lambda ping: ping.recorded_at) if candidates else None
    selected_age = age_seconds(selected)
    overall = "live" if selected_age is not None and selected_age <= 90 else (
        "delayed" if selected_age is not None and selected_age <= 300 else "offline"
    )
    latest = None
    if selected:
        latest = {
            "latitude": float(selected.latitude),
            "longitude": float(selected.longitude),
            "accuracy_metres": float(selected.accuracy_metres) if selected.accuracy_metres is not None else None,
            "speed_kph": float(selected.speed_kph) if selected.speed_kph is not None else None,
            "recorded_at": selected.recorded_at.isoformat(),
            "source": selected.get_source_display(),
            "age_seconds": selected_age,
        }
    return {"state": overall, "selected_source": selected.source if selected else None,
            "latest": latest, "sources": states}


@login_required
@require_http_methods(["GET", "POST"])
def tracking_devices(request):
    """Manage vehicle GPS trackers; reveal a newly issued token only once."""
    from .models import TransportTrackingDevice
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    devices = TransportTrackingDevice.objects.filter(
        school=school, campus__in=campuses
    ).select_related("vehicle", "campus")
    new_token = None
    if request.method == "POST":
        vehicle = get_object_or_404(
            TransportVehicle, pk=request.POST.get("vehicle"),
            school=school, campus__in=campuses, status="available",
        )
        name = request.POST.get("name", "").strip()
        if not name or len(name) > 120:
            messages.error(request, "Enter a tracker name (up to 120 characters).")
        else:
            raw_token = secrets.token_urlsafe(32)
            TransportTrackingDevice.objects.create(
                school=school, campus=vehicle.campus, vehicle=vehicle,
                name=name, token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            )
            new_token = raw_token
            devices = TransportTrackingDevice.objects.filter(
                school=school, campus__in=campuses
            ).select_related("vehicle", "campus")
            messages.success(request, "Tracker registered. Copy its token now; it will not be shown again.")
    vehicles = TransportVehicle.objects.filter(
        school=school, campus__in=campuses, status="available"
    ).order_by("registration_number")
    return render(request, "transport/tracking_devices.html", {
        "devices": devices, "vehicles": vehicles, "new_token": new_token,
    })


@login_required
@require_POST
def tracking_device_revoke(request, pk):
    from .models import TransportTrackingDevice
    school = _school(request, "edit")
    campuses = _campuses(request, school)
    device = get_object_or_404(
        TransportTrackingDevice, pk=pk, school=school, campus__in=campuses
    )
    device.is_active = False
    device.save(update_fields=["is_active"])
    messages.success(request, "Vehicle GPS tracker access has been revoked.")
    return redirect("transport:tracking_devices")


@login_required
def run_location_feed(request, pk):
    school = _school(request, "read")
    campuses = _campuses(request, school)
    run = get_object_or_404(TransportRun.objects.select_related("route__vehicle"),
                             pk=pk, school=school, campus__in=campuses)
    tracking = _tracking_snapshot(run)
    return JsonResponse({
        "run_id": run.pk, "status": run.status,
        "vehicle": run.route.vehicle.registration_number if run.route.vehicle_id else None,
        **tracking,
    })


@login_required
def driver_tracking(request):
    """Small mobile-first GPS screen for a driver linked to a TransportDriver profile."""
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    driver = TransportDriver.objects.filter(user=request.user, school=school, is_active=True).first()
    if not driver:
        raise PermissionDenied("Your account is not linked to an active transport driver.")
    run = TransportRun.objects.filter(
        school=school, campus=driver.campus, route__driver=driver, status="in_progress"
    ).select_related("route__vehicle", "campus").order_by("-started_at").first()
    return render(request, "transport/driver_tracking.html", {"driver": driver, "run": run})



def _parent_transport_runs(request):
    from core.services import portal_is_enabled_for_role
    from core.models import SchoolModule
    school = get_default_school()
    membership = SchoolUser.objects.filter(user=request.user, school=school, role="parent", is_active=True).first() if school else None
    if not membership or not portal_is_enabled_for_role(school=school, role="parent"):
        raise PermissionDenied("The school has not enabled your parent portal.")
    transport_installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key="transport", is_installed=True, is_enabled=True,
    ).first()
    if not transport_installation or not transport_installation.has_valid_entitlement:
        raise PermissionDenied("The school's Transport application is not active.")
    linked_ids = ParentStudentLink.objects.filter(
        school=school, parent=membership, student__is_active=True, student__is_deleted=False,
    ).values_list("student_id", flat=True)
    runs = TransportRun.objects.filter(
        school=school, status="in_progress", service_date=timezone.localdate(),
        route__allocations__student_id__in=linked_ids,
        route__allocations__is_active=True,
        route__allocations__start_date__lte=timezone.localdate(),
    ).filter(
        Q(route__allocations__end_date__isnull=True)
        | Q(route__allocations__end_date__gte=timezone.localdate())
    ).select_related("campus", "route__vehicle", "route__driver").distinct()
    return school, membership, runs


@login_required
def parent_tracking(request):
    if request.method != "GET":
        raise PermissionDenied("Parent trip tracking is read-only.")
    school, membership, runs = _parent_transport_runs(request)
    return render(request, "transport/parent_tracking.html", {"runs": runs})


@login_required
def parent_run_location_feed(request, pk):
    if request.method != "GET":
        raise PermissionDenied("Parent trip tracking is read-only.")
    school, membership, runs = _parent_transport_runs(request)
    run = get_object_or_404(runs, pk=pk)
    tracking = _tracking_snapshot(run)
    return JsonResponse({
        "run_id": run.pk, "route": run.route.name,
        "vehicle": run.route.vehicle.registration_number if run.route.vehicle_id else None,
        **tracking,
    })


