from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from core.utils import get_default_school
from core.services import user_can_access_module
from schools.models import Campus, CampusUserAssignment, SchoolUser
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation, HostelRollCall, HostelRollCallEntry, HostelLeavePass, HostelVisitorLog, HostelInspection, HostelIncident
from .forms import BuildingForm, RoomForm, BedForm, AllocationForm, HostelRollCallForm, HostelLeavePassForm, HostelVisitorForm, HostelRollCallEntryForm, HostelInspectionForm, HostelIncidentForm


def _school(request):
    school = get_default_school()
    if not school:
        raise PermissionDenied("No school is selected.")
    if not user_can_access_module(user=request.user, school=school, module_key="hostel"):
        raise PermissionDenied("Hostel & Boarding is not active for this school or your role cannot access it.")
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
    campuses = _campuses(request, school)
    buildings = HostelBuilding.objects.filter(school=school, campus__in=campuses).select_related("campus").annotate(
        room_count=Count("rooms", filter=Q(rooms__is_active=True), distinct=True),
        bed_count=Count("rooms__beds", filter=Q(rooms__beds__is_active=True), distinct=True),
        occupied_count=Count("rooms__beds__allocations", filter=Q(rooms__beds__allocations__is_active=True), distinct=True),
    )
    total_beds = HostelBed.objects.filter(room__building__school=school, room__building__campus__in=campuses, is_active=True).count()
    occupied = BoardingAllocation.objects.filter(school=school, campus__in=campuses, is_active=True).count()
    context = {
        "school": school,
        "buildings": buildings,
        "metrics": [
            ("Buildings", HostelBuilding.objects.filter(school=school, campus__in=campuses, is_active=True).count()),
            ("Rooms", HostelRoom.objects.filter(building__school=school, building__campus__in=campuses, is_active=True).count()),
            ("Available beds", max(total_beds - occupied, 0)),
            ("Students boarding", occupied),
            ("On leave", HostelLeavePass.objects.filter(school=school, campus__in=campuses, status="out").count()),
            ("Visitors on site", HostelVisitorLog.objects.filter(school=school, campus__in=campuses, checked_out_at__isnull=True).count()),
        ],
    }
    return render(request, "hostel/dashboard.html", context)


@login_required
def buildings(request):
    school = _school(request)
    campuses = _campuses(request, school)
    items = HostelBuilding.objects.filter(school=school, campus__in=campuses).select_related("campus")
    return render(request, "hostel/buildings.html", {"buildings": items})


@login_required
def building_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = BuildingForm(request.POST or None)
    form.fields["campus"].queryset = campuses
    return _save_form(request, form, "Hostel building", "hostel:buildings", "hostel:buildings", school=school)


@login_required
def rooms(request):
    school = _school(request)
    campuses = _campuses(request, school)
    items = HostelRoom.objects.filter(building__school=school, building__campus__in=campuses).select_related("building", "building__campus").annotate(
        occupied=Count("beds__allocations", filter=Q(beds__allocations__is_active=True), distinct=True)
    )
    return render(request, "hostel/rooms.html", {"rooms": items})


@login_required
def room_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = RoomForm(request.POST or None)
    form.fields["building"].queryset = HostelBuilding.objects.filter(school=school, campus__in=campuses, is_active=True)
    return _save_form(request, form, "Hostel room", "hostel:rooms", "hostel:rooms")


@login_required
def bed_add(request, room_pk):
    school = _school(request)
    campuses = _campuses(request, school)
    room = get_object_or_404(HostelRoom, pk=room_pk, building__school=school, building__campus__in=campuses, is_active=True)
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
    campuses = _campuses(request, school)
    items = BoardingAllocation.objects.filter(school=school, campus__in=campuses).select_related("student__user", "bed__room__building", "campus")
    return render(request, "hostel/allocations.html", {"allocations": items})


@login_required
def allocation_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = AllocationForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["student"].queryset = form.fields["student"].queryset.filter(
        Q(current_class__campus__in=campuses)
        | Q(campus_enrollments__is_current=True, campus_enrollments__campus__in=campuses)
    ).distinct()
    form.fields["bed"].queryset = form.fields["bed"].queryset.filter(
        room__building__campus__in=campuses
    )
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
    campuses = _campuses(request, school)
    obj = get_object_or_404(BoardingAllocation, pk=pk, school=school, campus__in=campuses, is_active=True)
    obj.is_active = False
    obj.end_date = max(timezone.localdate(), obj.start_date)
    obj.save()
    messages.success(request, "Boarding allocation ended. The record remains in history.")
    return redirect("hostel:allocations")



@login_required
def building_edit(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    item = get_object_or_404(HostelBuilding, pk=pk, school=school, campus__in=campuses)
    form = BuildingForm(request.POST or None, instance=item)
    form.fields["campus"].queryset = campuses
    return _save_form(request, form, "Hostel building", "hostel:buildings", "hostel:buildings", school=school)


@login_required
def room_edit(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    item = get_object_or_404(HostelRoom, pk=pk, building__school=school, building__campus__in=campuses)
    form = RoomForm(request.POST or None, instance=item)
    form.fields["building"].queryset = HostelBuilding.objects.filter(school=school, campus__in=campuses, is_active=True)
    return _save_form(request, form, "Hostel room", "hostel:rooms", "hostel:rooms")


@login_required
def beds(request, room_pk):
    school = _school(request)
    campuses = _campuses(request, school)
    room = get_object_or_404(HostelRoom, pk=room_pk, building__school=school, building__campus__in=campuses)
    items = room.beds.all().annotate(occupied=Count("allocations", filter=Q(allocations__is_active=True)))
    return render(request, "hostel/beds.html", {"room": room, "beds": items})


@login_required
def bed_edit(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    item = get_object_or_404(HostelBed, pk=pk, room__building__school=school, room__building__campus__in=campuses)
    form = BedForm(request.POST or None, instance=item)
    form.fields["room"].queryset = HostelRoom.objects.filter(building__school=school, building__campus__in=campuses, is_active=True)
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
    campuses = _campuses(request, school)
    item = get_object_or_404(BoardingAllocation, pk=pk, school=school, campus__in=campuses, is_active=True)
    form = AllocationForm(request.POST or None, instance=item, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["student"].queryset = form.fields["student"].queryset.filter(
        current_class__campus__in=campuses
    )
    form.fields["bed"].queryset = form.fields["bed"].queryset.filter(
        room__building__campus__in=campuses
    )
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


@login_required
def roll_calls(request):
    school = _school(request)
    campuses = _campuses(request, school)
    items = HostelRollCall.objects.filter(school=school, campus__in=campuses).select_related("campus", "created_by").annotate(
        present_count=Count("entries", filter=Q(entries__status="present")),
        absent_count=Count("entries", filter=Q(entries__status="absent")),
        late_count=Count("entries", filter=Q(entries__status="late")),
        unmarked_count=Count("entries", filter=Q(entries__status="unmarked")),
    )
    return render(request, "hostel/roll_calls.html", {"roll_calls": items[:100]})


@login_required
def roll_call_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = HostelRollCallForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    if request.method == "POST" and form.is_valid():
        roll_call = form.save(commit=False)
        roll_call.school = school
        roll_call.created_by = request.user
        try:
            roll_call.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            allocations = BoardingAllocation.objects.filter(
                school=school, campus=roll_call.campus, is_active=True,
                start_date__lte=roll_call.date,
            ).filter(Q(end_date__isnull=True) | Q(end_date__gte=roll_call.date))
            HostelRollCallEntry.objects.bulk_create([
                HostelRollCallEntry(roll_call=roll_call, allocation=allocation)
                for allocation in allocations
            ])
            messages.success(request, "Roll call created and current residents added to the register.")
            return redirect("hostel:roll_call_detail", pk=roll_call.pk)
    return render(request, "hostel/form.html", {"form": form, "title": "Create hostel roll call", "back_url": "hostel:roll_calls"})


@login_required
def roll_call_detail(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    roll_call = get_object_or_404(HostelRollCall.objects.select_related("campus"), pk=pk, school=school, campus__in=campuses)
    entries = roll_call.entries.select_related("allocation__student__user", "allocation__bed__room__building", "marked_by")
    if request.method == "POST":
        entry_id = request.POST.get("entry_id")
        entry = get_object_or_404(entries, pk=entry_id)
        form = HostelRollCallEntryForm(request.POST)
        if form.is_valid():
            entry.status = form.cleaned_data["status"]
            entry.notes = form.cleaned_data["notes"]
            entry.marked_by = request.user
            entry.save()
            messages.success(request, "Resident roll-call status updated.")
            return redirect("hostel:roll_call_detail", pk=roll_call.pk)
    else:
        form = None
    return render(request, "hostel/roll_call_detail.html", {"roll_call": roll_call, "entries": entries, "entry_form": form})


@login_required
def leave_passes(request):
    school = _school(request)
    campuses = _campuses(request, school)
    items = HostelLeavePass.objects.filter(school=school, campus__in=campuses).select_related("allocation__student__user", "campus", "approved_by", "processed_by")
    return render(request, "hostel/leave_passes.html", {"passes": items[:200]})


@login_required
def leave_pass_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = HostelLeavePassForm(request.POST or None, school=school)
    form.fields["allocation"].queryset = form.fields["allocation"].queryset.filter(campus__in=campuses)
    if request.method == "POST" and form.is_valid():
        leave_pass = form.save(commit=False)
        leave_pass.school = school
        leave_pass.campus = leave_pass.allocation.campus
        try:
            leave_pass.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Leave pass request recorded and awaiting approval.")
            return redirect("hostel:leave_passes")
    return render(request, "hostel/form.html", {"form": form, "title": "New leave pass", "back_url": "hostel:leave_passes"})


@login_required
@require_POST
def leave_pass_action(request, pk, action):
    school = _school(request)
    campuses = _campuses(request, school)
    leave_pass = get_object_or_404(HostelLeavePass, pk=pk, school=school, campus__in=campuses)
    if action in {"approve", "reject"} and leave_pass.status == "pending":
        leave_pass.status = "approved" if action == "approve" else "rejected"
        leave_pass.approved_by = request.user
    elif action == "checkout" and leave_pass.status == "approved":
        if not leave_pass.allocation.is_active:
            messages.error(request, "This student's boarding stay has ended, so the pass can no longer be used.")
            return redirect("hostel:leave_passes")
        if HostelLeavePass.objects.filter(allocation=leave_pass.allocation, status="out").exists():
            messages.error(request, "This student is already checked out on another pass. Record that return first.")
            return redirect("hostel:leave_passes")
        leave_pass.status = "out"
        leave_pass.processed_by = request.user
    elif action == "return" and leave_pass.status == "out":
        leave_pass.status = "returned"
        leave_pass.actual_return_at = timezone.now()
        leave_pass.processed_by = request.user
    else:
        raise PermissionDenied("This leave-pass action is not valid for its current status.")
    try:
        leave_pass.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"Leave pass updated: {leave_pass.get_status_display()}.")
    return redirect("hostel:leave_passes")


@login_required
def visitors(request):
    school = _school(request)
    campuses = _campuses(request, school)
    items = HostelVisitorLog.objects.filter(school=school, campus__in=campuses).select_related("campus", "visiting_student__user", "recorded_by")
    return render(request, "hostel/visitors.html", {"visitors": items[:200]})


@login_required
def visitor_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    form = HostelVisitorForm(request.POST or None, school=school)
    form.fields["campus"].queryset = campuses
    form.fields["visiting_student"].queryset = form.fields["visiting_student"].queryset.filter(
        current_class__campus__in=campuses
    )
    if request.method == "POST" and form.is_valid():
        visitor = form.save(commit=False)
        visitor.school = school
        visitor.checked_in_at = timezone.now()
        visitor.recorded_by = request.user
        try:
            visitor.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Visitor checked in.")
            return redirect("hostel:visitors")
    return render(request, "hostel/form.html", {"form": form, "title": "Register visitor", "back_url": "hostel:visitors"})


@login_required
@require_POST
def visitor_checkout(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    visitor = get_object_or_404(HostelVisitorLog, pk=pk, school=school, campus__in=campuses, checked_out_at__isnull=True)
    visitor.checked_out_at = timezone.now()
    visitor.save()
    messages.success(request, "Visitor checked out.")
    return redirect("hostel:visitors")


def _require_hostel_admin(request, school):
    if request.user.is_superuser:
        return None
    member = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if not member or member.role not in {"admin", "headmaster"}:
        raise PermissionDenied("Only authorised school administrators can access hostel inspections and incident records.")
    return member


@login_required
def inspections(request):
    school = _school(request)
    campuses = _campuses(request, school)
    _require_hostel_admin(request, school)
    items = HostelInspection.objects.filter(school=school, campus__in=campuses).select_related("campus", "building", "room", "inspected_by")
    return render(request, "hostel/inspections.html", {"inspections": items[:200]})


@login_required
def inspection_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    _require_hostel_admin(request, school)
    form = HostelInspectionForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        inspection = form.save(commit=False)
        inspection.school = school
        inspection.inspected_by = request.user
        try:
            inspection.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Room inspection recorded.")
            return redirect("hostel:inspections")
    return render(request, "hostel/form.html", {"form": form, "title": "Record room inspection", "back_url": "hostel:inspections"})


@login_required
def incidents(request):
    school = _school(request)
    campuses = _campuses(request, school)
    _require_hostel_admin(request, school)
    items = HostelIncident.objects.filter(school=school, campus__in=campuses).select_related("campus", "allocation__student__user", "reported_by")
    return render(request, "hostel/incidents.html", {"incidents": items[:200]})


@login_required
def incident_add(request):
    school = _school(request)
    campuses = _campuses(request, school)
    _require_hostel_admin(request, school)
    form = HostelIncidentForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        incident = form.save(commit=False)
        incident.school = school
        incident.reported_by = request.user
        try:
            incident.save()
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Hostel incident recorded.")
            return redirect("hostel:incidents")
    return render(request, "hostel/form.html", {"form": form, "title": "Record hostel incident", "back_url": "hostel:incidents"})


@login_required
@require_POST
def incident_resolve(request, pk):
    school = _school(request)
    campuses = _campuses(request, school)
    _require_hostel_admin(request, school)
    incident = get_object_or_404(HostelIncident, pk=pk, school=school, campus__in=campuses)
    incident.status = "resolved"
    incident.resolved_at = timezone.now()
    incident.resolution_notes = request.POST.get("resolution_notes", "").strip()
    try:
        incident.save()
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Incident marked as resolved.")
    return redirect("hostel:incidents")
