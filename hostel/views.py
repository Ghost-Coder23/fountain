from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from core.utils import get_default_school
from core.services import user_can_access_module
from schools.models import Campus
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation
from .forms import BuildingForm, RoomForm, BedForm, AllocationForm


def _school(request):
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    if not user_can_access_module(user=request.user, school=school, module_key="hostel"):
        raise PermissionDenied("Hostel & Boarding is not active for this school or your role cannot access it.")
    return school


def _save_form(request, form, title, back_url, redirect_name, school=None, parent=None):
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if school is not None:
            obj.school = school
        if parent is not None:
            obj = parent(obj)
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"{title} saved.")
            return redirect(redirect_name)
    return render(request, "hostel/form.html", {"form": form, "title": title, "back_url": back_url})


@login_required
def dashboard(request):
    school = _school(request)
    buildings = HostelBuilding.objects.filter(school=school).select_related("campus").annotate(
        room_count=Count("rooms", filter=Q(rooms__is_active=True)),
        bed_count=Count("rooms__beds", filter=Q(rooms__beds__is_active=True), distinct=True),
        occupied_count=Count("rooms__beds__allocations", filter=Q(rooms__beds__allocations__is_active=True), distinct=True),
    )
    total_beds = HostelBed.objects.filter(room__building__school=school, is_active=True).count()
    occupied = BoardingAllocation.objects.filter(school=school, is_active=True).count()
    context = {
        "school": school,
        "buildings": buildings,
        "metrics": [
            ("Buildings", HostelBuilding.objects.filter(school=school, is_active=True).count()),
            ("Rooms", HostelRoom.objects.filter(building__school=school, is_active=True).count()),
            ("Available beds", max(total_beds - occupied, 0)),
            ("Students boarding", occupied),
        ],
    }
    return render(request, "hostel/dashboard.html", context)


@login_required
def buildings(request):
    school = _school(request)
    items = HostelBuilding.objects.filter(school=school).select_related("campus")
    return render(request, "hostel/buildings.html", {"buildings": items})


@login_required
def building_add(request):
    school = _school(request)
    form = BuildingForm(request.POST or None)
    form.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
    return _save_form(request, form, "Hostel building", "hostel:buildings", "hostel:buildings", school=school)


@login_required
def rooms(request):
    school = _school(request)
    items = HostelRoom.objects.filter(building__school=school).select_related("building", "building__campus").annotate(
        occupied=Count("beds__allocations", filter=Q(beds__allocations__is_active=True), distinct=True)
    )
    return render(request, "hostel/rooms.html", {"rooms": items})


@login_required
def room_add(request):
    school = _school(request)
    form = RoomForm(request.POST or None)
    form.fields["building"].queryset = HostelBuilding.objects.filter(school=school, is_active=True)
    return _save_form(request, form, "Hostel room", "hostel:rooms", "hostel:rooms")


@login_required
def bed_add(request, room_pk):
    school = _school(request)
    room = get_object_or_404(HostelRoom, pk=room_pk, building__school=school, is_active=True)
    form = BedForm(request.POST or None)
    form.fields["room"].queryset = HostelRoom.objects.filter(pk=room.pk)
    if request.method == "POST" and form.is_valid():
        bed = form.save()
        messages.success(request, f"Bed {bed.bed_number} added.")
        return redirect("hostel:rooms")
    return render(request, "hostel/form.html", {"form": form, "title": f"Add bed · {room.name}", "back_url": "hostel:rooms"})


@login_required
def allocations(request):
    school = _school(request)
    items = BoardingAllocation.objects.filter(school=school).select_related("student__user", "bed__room__building", "campus")
    return render(request, "hostel/allocations.html", {"allocations": items})


@login_required
def allocation_add(request):
    school = _school(request)
    form = AllocationForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Student assigned to the hostel bed.")
            return redirect("hostel:allocations")
    return render(request, "hostel/form.html", {"form": form, "title": "Allocate student to bed", "back_url": "hostel:allocations"})


@login_required
@require_POST
def allocation_end(request, pk):
    school = _school(request)
    obj = get_object_or_404(BoardingAllocation, pk=pk, school=school, is_active=True)
    obj.is_active = False
    obj.end_date = max(timezone.localdate(), obj.start_date)
    obj.save()
    messages.success(request, "Boarding allocation ended. The record remains in history.")
    return redirect("hostel:allocations")



@login_required
def building_edit(request, pk):
    school = _school(request)
    item = get_object_or_404(HostelBuilding, pk=pk, school=school)
    form = BuildingForm(request.POST or None, instance=item)
    form.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
    return _save_form(request, form, "Hostel building", "hostel:buildings", "hostel:buildings", school=school)


@login_required
def room_edit(request, pk):
    school = _school(request)
    item = get_object_or_404(HostelRoom, pk=pk, building__school=school)
    form = RoomForm(request.POST or None, instance=item)
    form.fields["building"].queryset = HostelBuilding.objects.filter(school=school, is_active=True)
    return _save_form(request, form, "Hostel room", "hostel:rooms", "hostel:rooms")


@login_required
def beds(request, room_pk):
    school = _school(request)
    room = get_object_or_404(HostelRoom, pk=room_pk, building__school=school)
    items = room.beds.all().annotate(occupied=Count("allocations", filter=Q(allocations__is_active=True)))
    return render(request, "hostel/beds.html", {"room": room, "beds": items})


@login_required
def bed_edit(request, pk):
    school = _school(request)
    item = get_object_or_404(HostelBed, pk=pk, room__building__school=school)
    form = BedForm(request.POST or None, instance=item)
    form.fields["room"].queryset = HostelRoom.objects.filter(building__school=school, is_active=True)
    if request.method == "POST" and form.is_valid():
        try:
            bed = form.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, f"Bed {bed.bed_number} updated.")
            return redirect("hostel:beds", room_pk=bed.room_id)
    return render(request, "hostel/form.html", {"form": form, "title": f"Edit bed · {item.bed_number}", "back_url": "hostel:rooms"})


@login_required
def allocation_edit(request, pk):
    school = _school(request)
    item = get_object_or_404(BoardingAllocation, pk=pk, school=school, is_active=True)
    form = AllocationForm(request.POST or None, instance=item, school=school)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Boarding allocation updated.")
            return redirect("hostel:allocations")
    return render(request, "hostel/form.html", {"form": form, "title": "Edit boarding allocation", "back_url": "hostel:allocations"})
