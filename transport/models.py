from datetime import date
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from schools.models import Campus, School, SchoolUser
from academics.models import Student


class TransportDriver(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_drivers")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_drivers")
    name = models.CharField(max_length=160)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="transport_driver_profiles")
    phone = models.CharField(max_length=30)
    licence_number = models.CharField(max_length=80, blank=True)
    licence_expiry = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("school", "licence_number"), condition=~Q(licence_number=""), name="unique_transport_driver_licence_school"),
            models.UniqueConstraint(fields=("user",), condition=Q(user__isnull=False), name="unique_transport_driver_user"),
        ]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Driver campus must belong to this school.")
        if self.user_id and not SchoolUser.objects.filter(user_id=self.user_id, school_id=self.school_id, is_active=True).exists():
            raise ValidationError({"user": "The driver account must be an active member of this school."})
        if self.user_id and TransportDriver.objects.filter(user_id=self.user_id).exclude(pk=self.pk).exists():
            raise ValidationError({"user": "This account is already linked to another transport driver."})
        if self.licence_number and self.school_id and TransportDriver.objects.filter(
            school_id=self.school_id, licence_number=self.licence_number
        ).exclude(pk=self.pk).exists():
            raise ValidationError({"licence_number": "Another driver already uses this licence number."})
        if self.pk and not self.is_active and self.routes.filter(is_active=True).exists():
            raise ValidationError("Reassign or deactivate this driver's active routes before deactivating the driver.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class TransportVehicle(models.Model):
    STATUS_CHOICES = [("available", "Available"), ("maintenance", "Under maintenance"), ("inactive", "Inactive")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_vehicles")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_vehicles")
    registration_number = models.CharField(max_length=30)
    make_model = models.CharField(max_length=120, blank=True)
    capacity = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="available")
    insurance_expiry = models.DateField(null=True, blank=True)
    licence_expiry = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("registration_number",)
        constraints = [models.UniqueConstraint(fields=("school", "registration_number"), name="unique_transport_vehicle_registration")]

    def clean(self):
        if self.capacity is not None and self.capacity < 1:
            raise ValidationError({"capacity": "Vehicle capacity must be at least one."})
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Vehicle campus must belong to this school.")
        if self.pk and self.status != "available" and self.routes.filter(is_active=True).exists():
            raise ValidationError("Reassign or deactivate this vehicle's active routes before changing its status.")
        if self.pk and self.capacity:
            allocated = StudentTransportAllocation.objects.filter(route__vehicle=self, is_active=True).count()
            if allocated > self.capacity:
                raise ValidationError({"capacity": f"This vehicle currently has {allocated} active student allocations."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.registration_number


class TransportRoute(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_routes")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_routes")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=30)
    description = models.TextField(blank=True)
    vehicle = models.ForeignKey(TransportVehicle, null=True, blank=True, on_delete=models.PROTECT, related_name="routes")
    driver = models.ForeignKey(TransportDriver, null=True, blank=True, on_delete=models.PROTECT, related_name="routes")
    departure_time = models.TimeField(null=True, blank=True)
    return_time = models.TimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="unique_transport_route_code")]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Route campus must belong to this school.")
        if self.vehicle_id and (self.vehicle.school_id != self.school_id or self.vehicle.campus_id != self.campus_id):
            raise ValidationError("Route vehicle must belong to the same school and campus.")
        if self.driver_id and (self.driver.school_id != self.school_id or self.driver.campus_id != self.campus_id):
            raise ValidationError("Route driver must belong to the same school and campus.")
        if self.vehicle_id and self.vehicle.status != "available" and self.is_active:
            raise ValidationError("An active route requires a vehicle marked available.")
        if self.driver_id and not self.driver.is_active and self.is_active:
            raise ValidationError("An active route requires an active driver.")
        if self.vehicle_id and self.is_active:
            other = TransportRoute.objects.filter(vehicle=self.vehicle, is_active=True).exclude(pk=self.pk)
            if other.exists():
                raise ValidationError("This vehicle is already assigned to another active route.")
        if self.driver_id and self.is_active:
            other = TransportRoute.objects.filter(driver=self.driver, is_active=True).exclude(pk=self.pk)
            if other.exists():
                raise ValidationError("This driver is already assigned to another active route.")
        if self.pk and self.allocations.filter(is_active=True).exists():
            active_allocations = self.allocations.filter(is_active=True).count()
            if not self.is_active:
                raise ValidationError("End or reassign active student allocations before deactivating this route.")
            if not self.vehicle_id or not self.driver_id:
                raise ValidationError("An active route with allocated students must retain both a vehicle and a driver.")
            if self.vehicle.capacity < active_allocations:
                raise ValidationError("The assigned vehicle capacity is lower than this route's active student allocations.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class RouteStop(models.Model):
    route = models.ForeignKey(TransportRoute, on_delete=models.CASCADE, related_name="stops")
    name = models.CharField(max_length=120)
    sequence = models.PositiveSmallIntegerField(default=1)
    pickup_time = models.TimeField(null=True, blank=True)
    dropoff_time = models.TimeField(null=True, blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, help_text="Latitude in decimal degrees.")
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, help_text="Longitude in decimal degrees.")

    class Meta:
        ordering = ("sequence",)
        constraints = [models.UniqueConstraint(fields=("route", "sequence"), name="unique_transport_stop_sequence"), models.UniqueConstraint(fields=("route", "name"), name="unique_transport_stop_name")]

    def clean(self):
        if self.latitude is not None and not -90 <= self.latitude <= 90:
            raise ValidationError({"latitude": "Latitude must be between -90 and 90."})
        if self.longitude is not None and not -180 <= self.longitude <= 180:
            raise ValidationError({"longitude": "Longitude must be between -180 and 180."})
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError("Enter both latitude and longitude, or leave both blank.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.route.name} · {self.name}"


class StudentTransportAllocation(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="student_transport_allocations")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="student_transport_allocations")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="transport_allocations")
    route = models.ForeignKey(TransportRoute, on_delete=models.PROTECT, related_name="allocations")
    pickup_stop = models.ForeignKey(RouteStop, on_delete=models.PROTECT, related_name="pickup_allocations")
    dropoff_stop = models.ForeignKey(RouteStop, on_delete=models.PROTECT, related_name="dropoff_allocations")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("student__admission_number",)
        constraints = [models.UniqueConstraint(fields=("student",), condition=Q(is_active=True), name="one_active_transport_allocation_per_student")]

    def clean(self):
        if self.student_id and self.school_id and self.student.school_id != self.school_id:
            raise ValidationError("Student must belong to this school.")
        # Only a live allocation must follow the student: an allocation still has to
        # be closable after the student has moved to another campus.
        if self.is_active and self.student_id and self.student.current_class_id and self.campus_id:
            if self.student.current_class.campus_id != self.campus_id:
                raise ValidationError("Transport allocation campus must match the student's current campus.")
        if self.student_id and not self.student.is_active and self.is_active:
            raise ValidationError("Inactive students cannot receive an active transport allocation.")
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Campus must belong to this school.")
        if self.route_id and (self.route.school_id != self.school_id or self.route.campus_id != self.campus_id):
            raise ValidationError("Route must belong to the selected school and campus.")
        stops = [
            self.pickup_stop if self.pickup_stop_id else None,
            self.dropoff_stop if self.dropoff_stop_id else None,
        ]
        for stop in stops:
            if stop and self.route_id and stop.route_id != self.route_id:
                raise ValidationError("Pickup and drop-off stops must belong to the selected route.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before start date."})
        if self.is_active:
            duplicate = StudentTransportAllocation.objects.filter(student_id=self.student_id, is_active=True).exclude(pk=self.pk)
            if duplicate.exists():
                raise ValidationError("This student already has an active transport allocation.")
        if self.route_id and self.is_active and not self.route.is_active:
            raise ValidationError("Students can only be allocated to an active route.")
        if self.route_id and self.is_active:
            if not self.route.vehicle_id or not self.route.driver_id:
                raise ValidationError("Assign both a vehicle and a driver to the route before allocating students.")
            if self.route.vehicle.status != "available":
                raise ValidationError("The route's vehicle is not available for service.")
            if not self.route.driver.is_active:
                raise ValidationError("The route's driver is inactive.")
        if self.route_id and self.route.vehicle_id and self.is_active:
            active_count = StudentTransportAllocation.objects.filter(route=self.route, is_active=True).exclude(pk=self.pk).count()
            if active_count >= self.route.vehicle.capacity:
                raise ValidationError("This route has reached the assigned vehicle's passenger capacity.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student} · {self.route}"


class TransportRun(models.Model):
    DIRECTION_CHOICES = [("pickup", "Morning pickup"), ("dropoff", "Afternoon drop-off")]
    STATUS_CHOICES = [("planned", "Planned"), ("in_progress", "In progress"), ("completed", "Completed"), ("cancelled", "Cancelled")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_runs")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_runs")
    route = models.ForeignKey(TransportRoute, on_delete=models.PROTECT, related_name="runs")
    service_date = models.DateField()
    direction = models.CharField(max_length=12, choices=DIRECTION_CHOICES)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="planned")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    odometer_start = models.PositiveIntegerField(null=True, blank=True)
    odometer_end = models.PositiveIntegerField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="created_transport_runs")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-service_date", "direction", "route__name")
        constraints = [models.UniqueConstraint(fields=("route", "service_date", "direction"), name="unique_transport_run_per_route_day_direction")]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Run campus must belong to this school."})
        if self.route_id and (self.route.school_id != self.school_id or self.route.campus_id != self.campus_id):
            raise ValidationError({"route": "Run route must belong to the selected school and campus."})
        if self.status in {"in_progress", "completed"} and not self.started_at:
            raise ValidationError({"started_at": "A trip must have a start time before it can be underway or completed."})
        if self.status == "completed" and not self.completed_at:
            raise ValidationError({"completed_at": "A completed trip requires an arrival time."})
        if self.completed_at and self.started_at and self.completed_at < self.started_at:
            raise ValidationError({"completed_at": "Arrival cannot be earlier than departure."})
        if self.odometer_start is not None and self.odometer_end is not None and self.odometer_end < self.odometer_start:
            raise ValidationError({"odometer_end": "Ending odometer cannot be lower than the starting reading."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.route.name} · {self.service_date} · {self.get_direction_display()}"


class TransportRunAttendance(models.Model):
    STATUS_CHOICES = [("pending", "Not marked"), ("picked_up", "Picked up"), ("dropped_off", "Dropped off"), ("absent", "Absent")]
    run = models.ForeignKey(TransportRun, on_delete=models.CASCADE, related_name="attendance")
    allocation = models.ForeignKey(StudentTransportAllocation, on_delete=models.PROTECT, related_name="run_attendance")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    notes = models.CharField(max_length=240, blank=True)
    marked_by = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    marked_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("allocation__student__admission_number",)
        constraints = [models.UniqueConstraint(fields=("run", "allocation"), name="unique_transport_run_student_attendance")]

    def clean(self):
        if self.run_id and self.allocation_id:
            allocation = self.allocation
            if allocation.school_id != self.run.school_id or allocation.campus_id != self.run.campus_id or allocation.route_id != self.run.route_id:
                raise ValidationError({"allocation": "Student allocation must belong to this run's school, campus and route."})
            if allocation.start_date and self.run.service_date < allocation.start_date:
                raise ValidationError({"allocation": "Student was not allocated to this route on the trip date."})
            if allocation.end_date and self.run.service_date > allocation.end_date:
                raise ValidationError({"allocation": "Student allocation had ended before this trip date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.allocation.student} · {self.get_status_display()}"

class VehicleMaintenance(models.Model):
    STATUS_CHOICES = [("scheduled","Scheduled"),("in_progress","In progress"),("completed","Completed"),("cancelled","Cancelled")]
    school = models.ForeignKey(School,on_delete=models.CASCADE,related_name="vehicle_maintenance")
    campus = models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="vehicle_maintenance")
    vehicle = models.ForeignKey(TransportVehicle,on_delete=models.PROTECT,related_name="maintenance_records")
    service_type = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    vendor = models.CharField(max_length=160,blank=True)
    scheduled_date = models.DateField()
    completed_date = models.DateField(null=True,blank=True)
    odometer = models.PositiveIntegerField(null=True,blank=True)
    cost = models.DecimalField(max_digits=12,decimal_places=2,default=0)
    status = models.CharField(max_length=16,choices=STATUS_CHOICES,default="scheduled")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="created_vehicle_maintenance")
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("-scheduled_date","-created_at")
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.vehicle_id and (self.vehicle.school_id!=self.school_id or self.vehicle.campus_id!=self.campus_id): raise ValidationError({"vehicle":"Vehicle must belong to this school and campus."})
        if self.cost is not None and self.cost<0: raise ValidationError({"cost":"Maintenance cost cannot be negative."})
        if self.status=="completed" and not self.completed_date: raise ValidationError({"completed_date":"Completed maintenance needs a completion date."})
        if self.completed_date and self.completed_date<self.scheduled_date: raise ValidationError({"completed_date":"Completion date cannot be before the scheduled date."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)


class TransportIncident(models.Model):
    CATEGORY_CHOICES=[("breakdown","Vehicle breakdown"),("accident","Accident"),("delay","Delay"),("behaviour","Student behaviour"),("medical","Medical"),("other","Other")]
    SEVERITY_CHOICES=[("low","Low"),("medium","Medium"),("high","High"),("critical","Critical")]
    STATUS_CHOICES=[("open","Open"),("in_review","Under review"),("resolved","Resolved")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="transport_incidents")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="transport_incidents")
    route=models.ForeignKey(TransportRoute,on_delete=models.PROTECT,related_name="incidents")
    run=models.ForeignKey("transport.TransportRun",null=True,blank=True,on_delete=models.SET_NULL,related_name="incidents")
    allocation=models.ForeignKey(StudentTransportAllocation,null=True,blank=True,on_delete=models.PROTECT,related_name="incidents")
    category=models.CharField(max_length=16,choices=CATEGORY_CHOICES)
    severity=models.CharField(max_length=12,choices=SEVERITY_CHOICES,default="low")
    occurred_at=models.DateTimeField()
    location=models.CharField(max_length=160,blank=True)
    description=models.TextField()
    immediate_action=models.TextField(blank=True)
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="open")
    reported_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="reported_transport_incidents")
    resolved_at=models.DateTimeField(null=True,blank=True)
    resolution_notes=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("-occurred_at",)
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.route_id and (self.route.school_id!=self.school_id or self.route.campus_id!=self.campus_id): raise ValidationError({"route":"Route must belong to this school and campus."})
        if self.run_id and (self.run.school_id!=self.school_id or self.run.campus_id!=self.campus_id or self.run.route_id!=self.route_id): raise ValidationError({"run":"Trip run must match the selected route, school and campus."})
        if self.allocation_id and (self.allocation.school_id!=self.school_id or self.allocation.campus_id!=self.campus_id or self.allocation.route_id!=self.route_id): raise ValidationError({"allocation":"Student allocation must match the selected route, school and campus."})
        if self.status=="resolved" and not self.resolved_at: raise ValidationError({"resolved_at":"Resolved incidents need a resolution timestamp."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)



class TransportFeeScheduleQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if self.filter(charges__isnull=False).exists():
            raise ValidationError("A transport fee schedule with issued invoices is locked.")
        return super().update(**kwargs)

    def delete(self):
        if self.filter(charges__isnull=False).exists():
            raise ValidationError("A transport fee schedule with issued invoices cannot be deleted.")
        return super().delete()


class TransportFeeSchedule(models.Model):
    objects = TransportFeeScheduleQuerySet.as_manager()
    CURRENCIES = [("USD", "USD"), ("ZWG", "ZiG")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_fee_schedules")
    route = models.ForeignKey(TransportRoute, on_delete=models.PROTECT, related_name="fee_schedules")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="USD")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    due_day = models.PositiveSmallIntegerField(default=5)
    prorate_partial_months = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_transport_fee_schedules")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("route__name", "-effective_from")
        constraints = [
            models.UniqueConstraint(fields=("route", "effective_from"), name="unique_transport_fee_schedule_start"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="transport_fee_amount_positive"),
            models.CheckConstraint(condition=Q(due_day__gte=1) & Q(due_day__lte=28), name="transport_fee_due_day_valid"),
        ]

    def clean(self):
        if self.route_id and self.school_id and self.route.school_id != self.school_id:
            raise ValidationError("Transport fee route must belong to this school.")
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "Fee schedule end date cannot be before its start date."})
        if self.due_day and not 1 <= self.due_day <= 28:
            raise ValidationError({"due_day": "Choose a due day from 1 to 28."})
        if self.route_id and self.is_active:
            overlaps = TransportFeeSchedule.objects.filter(
                route=self.route, is_active=True,
            ).exclude(pk=self.pk).filter(
                effective_from__lte=self.effective_to or date.max,
            ).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from)
            )
            if overlaps.exists():
                raise ValidationError("An active fee schedule already overlaps this route and effective period.")

    def save(self, *args, **kwargs):
        if self.pk and self.charges.exists():
            raise ValidationError("A transport fee schedule with issued invoices is locked; create a new effective-dated schedule instead.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.charges.exists():
            raise ValidationError("A transport fee schedule with issued invoices cannot be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.route.name} · {self.currency} {self.amount} from {self.effective_from}"


class TransportFeeChargeQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Issued transport fee charges are immutable.")

    def delete(self):
        raise ValidationError("Issued transport fee charges cannot be deleted.")


class TransportFeeCharge(models.Model):
    objects = TransportFeeChargeQuerySet.as_manager()
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_fee_charges")
    schedule = models.ForeignKey(TransportFeeSchedule, on_delete=models.PROTECT, related_name="charges")
    allocation = models.ForeignKey(StudentTransportAllocation, on_delete=models.PROTECT, related_name="fee_charges")
    invoice = models.OneToOneField("fees.FeeInvoice", on_delete=models.PROTECT, related_name="transport_fee_charge")
    period_start = models.DateField()
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, choices=TransportFeeSchedule.CURRENCIES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-period_start", "allocation__student__admission_number")
        constraints = [
            models.UniqueConstraint(fields=("schedule", "allocation", "period_start"), name="unique_transport_fee_charge_period"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="transport_fee_charge_positive"),
            models.CheckConstraint(condition=Q(period_end__gte=models.F("period_start")), name="transport_fee_charge_period_valid"),
        ]

    def clean(self):
        if self.schedule_id and self.school_id and self.schedule.school_id != self.school_id:
            raise ValidationError("Transport fee schedule must belong to this school.")
        if self.allocation_id and self.school_id and self.allocation.school_id != self.school_id:
            raise ValidationError("Transport fee allocation must belong to this school.")
        if self.schedule_id and self.allocation_id and self.schedule.route_id != self.allocation.route_id:
            raise ValidationError("Transport fee schedule and student allocation must use the same route.")
        if self.invoice_id and self.school_id and self.invoice.school_id != self.school_id:
            raise ValidationError("Transport fee invoice must belong to this school.")
        if self.invoice_id and self.allocation_id and self.invoice.student_id != self.allocation.student_id:
            raise ValidationError("Transport fee invoice must belong to the allocated student.")
        if self.invoice_id and self.amount is not None:
            if self.invoice.amount != self.amount or self.invoice.currency != self.currency:
                raise ValidationError("Transport fee charge must match its linked invoice amount and currency.")
            if self.invoice.billing_period_start and self.invoice.billing_period_start != self.period_start:
                raise ValidationError("Transport fee invoice billing period must match its charge period.")

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Issued transport fee charges are immutable.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Issued transport fee charges cannot be deleted.")


class TransportTrackingDevice(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_tracking_devices")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_tracking_devices")
    vehicle = models.ForeignKey(TransportVehicle, on_delete=models.CASCADE, related_name="tracking_devices")
    name = models.CharField(max_length=120)
    token_digest = models.CharField(max_length=64, unique=True, editable=False)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("vehicle__registration_number", "name")

    def clean(self):
        if self.vehicle_id and (self.vehicle.school_id != self.school_id or self.vehicle.campus_id != self.campus_id):
            raise ValidationError("Tracking device vehicle must belong to the selected school and campus.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} · {self.vehicle.registration_number}"


class TransportLocationPing(models.Model):
    SOURCE_CHOICES = [("driver_phone", "Driver smartphone"), ("vehicle_device", "Vehicle GPS device")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_location_pings")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_location_pings")
    run = models.ForeignKey(TransportRun, on_delete=models.CASCADE, related_name="location_pings")
    vehicle = models.ForeignKey(TransportVehicle, on_delete=models.PROTECT, related_name="location_pings")
    device = models.ForeignKey(TransportTrackingDevice, null=True, blank=True, on_delete=models.SET_NULL, related_name="location_pings")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy_metres = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    speed_kph = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    heading_degrees = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    recorded_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_at",)
        indexes = [
            models.Index(fields=("run", "-recorded_at"), name="transport_ping_run_time_idx"),
            models.Index(fields=("school", "campus", "-recorded_at"), name="transport_ping_scope_time_idx"),
        ]

    def clean(self):
        if not -90 <= self.latitude <= 90:
            raise ValidationError({"latitude": "Latitude must be between -90 and 90."})
        if not -180 <= self.longitude <= 180:
            raise ValidationError({"longitude": "Longitude must be between -180 and 180."})
        if self.accuracy_metres is not None and self.accuracy_metres < 0:
            raise ValidationError({"accuracy_metres": "GPS accuracy cannot be negative."})
        if self.speed_kph is not None and self.speed_kph < 0:
            raise ValidationError({"speed_kph": "Speed cannot be negative."})
        if self.heading_degrees is not None and not 0 <= self.heading_degrees < 360:
            raise ValidationError({"heading_degrees": "Heading must be between 0 and 360 degrees."})
        if self.run_id and (
            self.run.school_id != self.school_id or self.run.campus_id != self.campus_id
            or self.run.route.vehicle_id != self.vehicle_id
        ):
            raise ValidationError("GPS update must match the trip's school, campus and assigned vehicle.")
        if self.run_id and self.run.status != "in_progress":
            raise ValidationError("GPS updates are accepted only while a trip is in progress.")
        if self.device_id and (
            self.device.vehicle_id != self.vehicle_id or self.device.school_id != self.school_id
            or self.device.campus_id != self.campus_id
        ):
            raise ValidationError("GPS device does not belong to this vehicle and campus.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.vehicle.registration_number} · {self.recorded_at}"
