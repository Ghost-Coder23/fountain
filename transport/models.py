from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from schools.models import Campus, School, SchoolUser
from academics.models import Student


class TransportDriver(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="transport_drivers")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="transport_drivers")
    name = models.CharField(max_length=160)
    phone = models.CharField(max_length=30)
    licence_number = models.CharField(max_length=80, blank=True)
    licence_expiry = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "licence_number"), condition=~Q(licence_number=""), name="unique_transport_driver_licence_school")]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Driver campus must belong to this school.")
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

    class Meta:
        ordering = ("sequence",)
        constraints = [models.UniqueConstraint(fields=("route", "sequence"), name="unique_transport_stop_sequence"), models.UniqueConstraint(fields=("route", "name"), name="unique_transport_stop_name")]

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
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("Campus must belong to this school.")
        if self.route_id and (self.route.school_id != self.school_id or self.route.campus_id != self.campus_id):
            raise ValidationError("Route must belong to the selected school and campus.")
        for stop in (self.pickup_stop, self.dropoff_stop):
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
