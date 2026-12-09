from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from core.utils import get_default_school
from core.services import user_can_access_module
from schools.models import Campus
from .models import TransportDriver, TransportVehicle, TransportRoute, RouteStop, StudentTransportAllocation
from .forms import DriverForm, VehicleForm, RouteForm, RouteStopForm, AllocationForm


def _school(request):
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    if not user_can_access_module(user=request.user, school=school, module_key="transport"):
        raise PermissionDenied("Transport is not active for this school or your role cannot access it.")
    return school


@login_required
def dashboard(request):
    school = _school(request)
    context = {
        "school": school,
        "vehicle_count": TransportVehicle.objects.filter(school=school).count(),
        "driver_count": TransportDriver.objects.filter(school=school, is_active=True).count(),
        "route_count": TransportRoute.objects.filter(school=school, is_active=True).count(),
        "allocation_count": StudentTransportAllocation.objects.filter(school=school, is_active=True).count(),
        "routes": TransportRoute.objects.filter(school=school, is_active=True).select_related("campus", "vehicle", "driver").annotate(student_count=Count("allocations", filter=__import__("django.db.models", fromlist=["Q"]).Q(allocations__is_active=True))),
    }
    return render(request, "transport/dashboard.html", context)


@login_required
def drivers(request):
    school = _school(request)
    return render(request, "transport/list.html", {"title": "Drivers", "items": TransportDriver.objects.filter(school=school).select_related("campus"), "add_url": "transport:driver_add", "columns": ["name", "phone", "campus", "licence_number", "is_active"]})


@login_required
def driver_add(request):
    school = _school(request)
    form = DriverForm(request.POST or None)
    form.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school; obj.save()
        messages.success(request, "Driver added."); return redirect("transport:drivers")
    return render(request, "transport/form.html", {"form": form, "title": "Add driver", "back_url": "transport:drivers"})


@login_required
def vehicles(request):
    school = _school(request)
    return render(request, "transport/list.html", {"title": "Vehicles", "items": TransportVehicle.objects.filter(school=school).select_related("campus"), "add_url": "transport:vehicle_add", "columns": ["registration_number", "make_model", "capacity", "status", "campus"]})


@login_required
def vehicle_add(request):
    school = _school(request)
    form = VehicleForm(request.POST or None)
    form.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school; obj.save()
        messages.success(request, "Vehicle added."); return redirect("transport:vehicles")
    return render(request, "transport/form.html", {"form": form, "title": "Add vehicle", "back_url": "transport:vehicles"})


@login_required
def routes(request):
    school = _school(request)
    items = TransportRoute.objects.filter(school=school).select_related("campus", "vehicle", "driver").annotate(student_count=Count("allocations", filter=__import__("django.db.models", fromlist=["Q"]).Q(allocations__is_active=True)))
    return render(request, "transport/routes.html", {"routes": items})


@login_required
def route_add(request):
    school = _school(request)
    form = RouteForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school; obj.save()
        messages.success(request, "Route created."); return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": "Create route", "back_url": "transport:routes"})


@login_required
def stop_add(request, pk):
    school = _school(request)
    route = get_object_or_404(TransportRoute, pk=pk, school=school)
    form = RouteStopForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        stop = form.save(commit=False); stop.route = route; stop.save()
        messages.success(request, "Route stop added."); return redirect("transport:routes")
    return render(request, "transport/form.html", {"form": form, "title": f"Add stop · {route.name}", "back_url": "transport:routes"})


@login_required
def allocations(request):
    school = _school(request)
    items = StudentTransportAllocation.objects.filter(school=school).select_related("student__user", "route", "pickup_stop", "dropoff_stop", "campus")
    return render(request, "transport/allocations.html", {"allocations": items})


@login_required
def allocation_add(request):
    school = _school(request)
    form = AllocationForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False); obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Student allocated to the transport route."); return redirect("transport:allocations")
    return render(request, "transport/form.html", {"form": form, "title": "Allocate student", "back_url": "transport:allocations"})
