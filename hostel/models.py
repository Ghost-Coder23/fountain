from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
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
            if self.is_active and building.gender_policy == "boys" and self.student.gender != "M":
                raise ValidationError({"student": "This boarding house is restricted to male students."})
            if self.is_active and building.gender_policy == "girls" and self.student.gender != "F":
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
