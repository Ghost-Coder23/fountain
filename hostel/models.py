from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from schools.models import Campus, School
from academics.models import Student


class HostelBuilding(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_buildings")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_buildings")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=24)
    gender_policy = models.CharField(max_length=12, choices=[("boys", "Boys"), ("girls", "Girls"), ("mixed", "Mixed")], default="mixed")
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("campus__name", "name")
        constraints = [models.UniqueConstraint(fields=("school", "campus", "code"), name="unique_hostel_building_code")]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.pk:
            previous = type(self).objects.only("campus_id").get(pk=self.pk)
            if previous.campus_id != self.campus_id and self.rooms.exists():
                raise ValidationError({"campus": "A building with rooms cannot be moved to another campus."})
            if not self.is_active and self.rooms.filter(is_active=True).exists():
                raise ValidationError("Deactivate active rooms before deactivating this building.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class HostelRoom(models.Model):
    building = models.ForeignKey(HostelBuilding, on_delete=models.PROTECT, related_name="rooms")
    name = models.CharField(max_length=80)
    room_type = models.CharField(max_length=20, choices=[("dormitory", "Dormitory"), ("shared", "Shared room"), ("private", "Private room"), ("sickbay", "Sick bay")], default="dormitory")
    floor = models.CharField(max_length=40, blank=True)
    capacity = models.PositiveSmallIntegerField(default=1)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("building__name", "name")
        constraints = [models.UniqueConstraint(fields=("building", "name"), name="unique_hostel_room_name")]

    def clean(self):
        if self.capacity is not None and self.capacity < 1:
            raise ValidationError({"capacity": "Room capacity must be at least one."})
        if self.pk:
            previous = type(self).objects.only("building_id").get(pk=self.pk)
            if previous.building_id != self.building_id and self.beds.exists():
                raise ValidationError({"building": "A room with configured beds cannot be moved to another building."})
            existing_beds = self.beds.count()
            if self.capacity < existing_beds:
                raise ValidationError({"capacity": "Room capacity cannot be lower than the number of configured beds."})
            if not self.is_active and self.beds.filter(is_active=True).exists():
                raise ValidationError("Deactivate the beds before deactivating this room.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.building.name} · {self.name}"


class HostelBed(models.Model):
    room = models.ForeignKey(HostelRoom, on_delete=models.PROTECT, related_name="beds")
    bed_number = models.CharField(max_length=24)
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ("room__building__name", "room__name", "bed_number")
        constraints = [models.UniqueConstraint(fields=("room", "bed_number"), name="unique_hostel_bed_number")]

    def clean(self):
        if self.room_id and self.is_active:
            active_beds = self.room.beds.filter(is_active=True)
            if self.pk:
                previous = type(self).objects.only("room_id", "is_active").get(pk=self.pk)
                if previous.room_id != self.room_id and previous.is_active:
                    active_beds = active_beds.exclude(pk=self.pk)
                elif previous.room_id == self.room_id and previous.is_active:
                    active_beds = active_beds.exclude(pk=self.pk)
            if active_beds.count() >= self.room.capacity:
                raise ValidationError({"room": "This room has reached its configured bed capacity."})
        if self.pk:
            previous = type(self).objects.only("room_id").get(pk=self.pk)
            if previous.room_id != self.room_id and self.allocations.filter(is_active=True).exists():
                raise ValidationError({"room": "A bed with an active resident cannot be moved."})
            if not self.is_active and self.allocations.filter(is_active=True).exists():
                raise ValidationError("End the active student allocation before deactivating this bed.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.room} · Bed {self.bed_number}"


class BoardingAllocation(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="boarding_allocations")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="boarding_allocations")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="boarding_allocations")
    bed = models.ForeignKey(HostelBed, on_delete=models.PROTECT, related_name="allocations")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "student__admission_number")
        constraints = [
            models.UniqueConstraint(fields=("student",), condition=Q(is_active=True), name="one_active_boarding_allocation_per_student"),
            models.UniqueConstraint(fields=("bed",), condition=Q(is_active=True), name="one_active_student_per_hostel_bed"),
        ]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.student_id and self.school_id and self.student.school_id != self.school_id:
            raise ValidationError({"student": "Student must belong to this school."})
        if self.bed_id:
            room = self.bed.room
            building = room.building
            if building.school_id != self.school_id or building.campus_id != self.campus_id:
                raise ValidationError({"bed": "Bed must belong to the selected school and campus."})
            if not building.is_active or not room.is_active or not self.bed.is_active:
                raise ValidationError({"bed": "Only beds in active buildings and rooms can be allocated."})
        if self.is_active:
            others = BoardingAllocation.objects.filter(is_active=True).exclude(pk=self.pk)
            if self.bed_id and others.filter(bed_id=self.bed_id).exists():
                raise ValidationError({"bed": "This bed is already occupied. Choose another bed or end the current stay first."})
            if self.student_id and others.filter(student_id=self.student_id).exists():
                raise ValidationError({"student": "This student already has a bed. Edit or end the current stay first."})
        if self.bed_id:
            building = self.bed.room.building
            if self.is_active and self.student_id and building.gender_policy == "boys" and self.student.gender != "M":
                raise ValidationError({"student": "This boarding house is restricted to male students."})
            if self.is_active and self.student_id and building.gender_policy == "girls" and self.student.gender != "F":
                raise ValidationError({"student": "This boarding house is restricted to female students."})
            if self.is_active and self.end_date:
                raise ValidationError({"end_date": "An active boarding allocation cannot have an end date."})
        if self.is_active and self.end_date:
            raise ValidationError({"end_date": "An active boarding allocation cannot have an end date."})
        if not self.is_active and not self.end_date:
            raise ValidationError({"end_date": "An ended allocation must have an end date."})
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before the start date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student} · {self.bed}"


class HostelRollCall(models.Model):
    SESSION_CHOICES = [("morning", "Morning roll call"), ("evening", "Evening roll call")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_roll_calls")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_roll_calls")
    date = models.DateField()
    session = models.CharField(max_length=12, choices=SESSION_CHOICES)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-date", "session")
        constraints = [models.UniqueConstraint(fields=("school", "campus", "date", "session"), name="unique_hostel_roll_call_session")]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.campus.name} · {self.date} · {self.get_session_display()}"


class HostelRollCallEntry(models.Model):
    STATUS_CHOICES = [("unmarked", "Not marked"), ("present", "Present"), ("absent", "Absent"), ("late", "Late"), ("excused", "Excused")]
    roll_call = models.ForeignKey(HostelRollCall, on_delete=models.CASCADE, related_name="entries")
    allocation = models.ForeignKey(BoardingAllocation, on_delete=models.PROTECT, related_name="roll_call_entries")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="unmarked")
    notes = models.CharField(max_length=240, blank=True)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("allocation__student__admission_number",)
        constraints = [models.UniqueConstraint(fields=("roll_call", "allocation"), name="unique_hostel_roll_call_entry")]

    def clean(self):
        if self.roll_call_id and self.allocation_id:
            allocation = self.allocation
            if allocation.school_id != self.roll_call.school_id or allocation.campus_id != self.roll_call.campus_id:
                raise ValidationError({"allocation": "Resident must belong to this roll call's school and campus."})
            if allocation.start_date > self.roll_call.date or (allocation.end_date and allocation.end_date < self.roll_call.date):
                raise ValidationError({"allocation": "Student was not boarding on the roll-call date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HostelLeavePass(models.Model):
    STATUS_CHOICES = [("pending", "Pending approval"), ("approved", "Approved"), ("rejected", "Rejected"), ("out", "Checked out"), ("returned", "Returned")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_leave_passes")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_leave_passes")
    allocation = models.ForeignKey(BoardingAllocation, on_delete=models.PROTECT, related_name="leave_passes")
    requested_at = models.DateTimeField(auto_now_add=True)
    expected_return_at = models.DateTimeField()
    actual_return_at = models.DateTimeField(null=True, blank=True)
    destination = models.CharField(max_length=160)
    reason = models.CharField(max_length=240)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="pending")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_hostel_passes")
    processed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="processed_hostel_passes")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-requested_at",)

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.allocation_id and (self.allocation.school_id != self.school_id or self.allocation.campus_id != self.campus_id):
            raise ValidationError({"allocation": "Resident allocation must match this school and campus."})
        request_time = self.requested_at or timezone.now()
        if self.expected_return_at and self.expected_return_at <= request_time:
            raise ValidationError({"expected_return_at": "Expected return must be in the future."})
        if self.status == "returned" and not self.actual_return_at:
            raise ValidationError({"actual_return_at": "A returned pass needs an actual return time."})
        if self.actual_return_at and self.requested_at and self.actual_return_at < self.requested_at:
            raise ValidationError({"actual_return_at": "Return cannot be before the pass request."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HostelVisitorLog(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_visitors")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_visitors")
    visitor_name = models.CharField(max_length=160)
    phone = models.CharField(max_length=30, blank=True)
    identity_reference = models.CharField(max_length=80, blank=True)
    visiting_student = models.ForeignKey(Student, null=True, blank=True, on_delete=models.SET_NULL, related_name="hostel_visits")
    purpose = models.CharField(max_length=240)
    checked_in_at = models.DateTimeField()
    checked_out_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-checked_in_at",)

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.visiting_student_id and self.visiting_student.school_id != self.school_id:
            raise ValidationError({"visiting_student": "Student must belong to this school."})
        if self.checked_out_at and self.checked_in_at and self.checked_out_at < self.checked_in_at:
            raise ValidationError({"checked_out_at": "Check-out cannot be before check-in."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

class HostelInspection(models.Model):
    STATUS_CHOICES = [("good", "Satisfactory"), ("attention", "Needs attention"), ("urgent", "Urgent action")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_inspections")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_inspections")
    building = models.ForeignKey(HostelBuilding, on_delete=models.PROTECT, related_name="inspections")
    room = models.ForeignKey(HostelRoom, null=True, blank=True, on_delete=models.PROTECT, related_name="inspections")
    inspection_date = models.DateField(default=timezone.localdate)
    overall_status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="good")
    cleanliness = models.CharField(max_length=12, choices=STATUS_CHOICES, default="good")
    safety = models.CharField(max_length=12, choices=STATUS_CHOICES, default="good")
    maintenance = models.CharField(max_length=12, choices=STATUS_CHOICES, default="good")
    notes = models.TextField(blank=True)
    follow_up_required = models.BooleanField(default=False)
    follow_up_due = models.DateField(null=True, blank=True)
    inspected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="hostel_inspections")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-inspection_date", "-created_at")

    def clean(self):
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.building_id and (self.building.school_id != self.school_id or self.building.campus_id != self.campus_id):
            raise ValidationError({"building": "Building must belong to the selected school and campus."})
        if self.room_id and self.room.building_id != self.building_id:
            raise ValidationError({"room": "Room must belong to the selected building."})
        if self.follow_up_required and not self.follow_up_due:
            raise ValidationError({"follow_up_due": "Set a due date for the required follow-up."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class HostelIncident(models.Model):
    CATEGORY_CHOICES = [
        ("medical", "Medical"), ("injury", "Injury"), ("behaviour", "Behaviour"),
        ("safeguarding", "Safeguarding"), ("property", "Property / Damage"), ("other", "Other"),
    ]
    SEVERITY_CHOICES = [("low", "Low"), ("medium", "Medium"), ("high", "High"), ("critical", "Critical")]
    STATUS_CHOICES = [("open", "Open"), ("in_review", "Under review"), ("resolved", "Resolved")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hostel_incidents")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="hostel_incidents")
    allocation = models.ForeignKey(BoardingAllocation, null=True, blank=True, on_delete=models.PROTECT, related_name="incidents")
    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES)
    severity = models.CharField(max_length=12, choices=SEVERITY_CHOICES, default="low")
    occurred_at = models.DateTimeField()
    location = models.CharField(max_length=160, blank=True)
    description = models.TextField()
    immediate_action = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="open")
    restricted = models.BooleanField(default=False)
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reported_hostel_incidents")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-occurred_at",)

    def clean(self):
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.allocation_id and (self.allocation.school_id != self.school_id or self.allocation.campus_id != self.campus_id):
            raise ValidationError({"allocation": "Resident allocation must match this school and campus."})
        if self.status == "resolved" and not self.resolved_at:
            raise ValidationError({"resolved_at": "Resolved incidents need a resolution timestamp."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
