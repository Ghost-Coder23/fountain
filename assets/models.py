from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from schools.models import Campus, School


class Asset(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "In service"
        MAINTENANCE = "maintenance", "Under maintenance"
        RETIRED = "retired", "Retired"
        DISPOSED = "disposed", "Disposed"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="managed_assets")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="managed_assets")
    asset_tag = models.CharField(max_length=60)
    name = models.CharField(max_length=180)
    category = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    serial_number = models.CharField(max_length=120, blank=True)
    location = models.CharField(max_length=180, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="assigned_school_assets",
    )
    purchase_date = models.DateField(null=True, blank=True)
    purchase_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=8, default="USD")
    warranty_expires_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("campus__name", "category", "name")
        constraints = [
            models.UniqueConstraint(fields=("school", "asset_tag"), name="unique_school_asset_tag"),
        ]
        indexes = [
            models.Index(fields=("school", "campus", "status"), name="asset_school_campus_status_idx"),
        ]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "The selected campus must belong to this school."})
        if self.assigned_to_id and self.school_id:
            from schools.models import SchoolUser
            if not SchoolUser.objects.filter(
                user_id=self.assigned_to_id, school_id=self.school_id, is_active=True
            ).exists():
                raise ValidationError({"assigned_to": "The assignee must be an active user of this school."})
        if self.purchase_date and self.warranty_expires_on and self.warranty_expires_on < self.purchase_date:
            raise ValidationError({"warranty_expires_on": "Warranty expiry cannot be before the purchase date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.asset_tag} · {self.name}"


class MaintenanceWorkOrder(models.Model):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        APPROVED = "approved", "Approved"
        SCHEDULED = "scheduled", "Scheduled"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="maintenance_work_orders")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="maintenance_work_orders")
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="work_orders")
    title = models.CharField(max_length=180)
    description = models.TextField()
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="maintenance_requests"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="assigned_maintenance_orders",
    )
    scheduled_for = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cost = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=8, default="USD")
    resolution_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("school", "campus", "status"), name="maint_school_campus_status_idx"),
        ]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "The selected campus must belong to this school."})
        if self.asset_id and (self.asset.school_id != self.school_id or self.asset.campus_id != self.campus_id):
            raise ValidationError({"asset": "The asset must belong to the selected school and campus."})
        if self.assigned_to_id and self.school_id:
            from schools.models import SchoolUser
            if not SchoolUser.objects.filter(
                user_id=self.assigned_to_id, school_id=self.school_id, is_active=True
            ).exists():
                raise ValidationError({"assigned_to": "The assignee must be an active user of this school."})
        if self.status == self.Status.COMPLETED and not self.completed_at:
            self.completed_at = timezone.now()
        elif self.status != self.Status.COMPLETED:
            self.completed_at = None

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"WO-{self.pk or 'new'} · {self.title}"


class MaintenanceSchedule(models.Model):
    class Frequency(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Every 3 months"
        SEMIANNUAL = "semiannual", "Every 6 months"
        ANNUAL = "annual", "Annually"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="maintenance_schedules")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="maintenance_schedules")
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="maintenance_schedules")
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    frequency = models.CharField(max_length=16, choices=Frequency.choices, default=Frequency.QUARTERLY)
    next_due_date = models.DateField()
    last_generated_for = models.DateField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="assigned_maintenance_schedules",
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("next_due_date", "title")
        indexes = [
            models.Index(fields=("school", "campus", "is_active", "next_due_date"), name="maint_sched_due_idx"),
        ]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "The campus must belong to this school."})
        if self.asset_id and (self.asset.school_id != self.school_id or self.asset.campus_id != self.campus_id):
            raise ValidationError({"asset": "The asset must belong to the selected school and campus."})
        if self.assigned_to_id and self.school_id:
            from schools.models import SchoolUser
            if not SchoolUser.objects.filter(
                user_id=self.assigned_to_id, school_id=self.school_id, is_active=True
            ).exists():
                raise ValidationError({"assigned_to": "The assignee must be an active user of this school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.asset.asset_tag} · {self.title}"
