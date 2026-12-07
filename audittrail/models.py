import uuid

from django.conf import settings
from django.db import models


class ImmutableAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("Audit events are immutable and cannot be updated.")

    def delete(self):
        raise ValueError("Audit events are immutable and cannot be deleted.")


class AuditEvent(models.Model):
    """Append-only record of a meaningful action inside a school's workspace."""

    ACTION_CHOICES = [
        ("create", "Created"),
        ("update", "Updated"),
        ("delete", "Deleted"),
        ("install", "Installed"),
        ("activate", "Activated"),
        ("deactivate", "Deactivated"),
        ("login", "Signed in"),
        ("access", "Access change"),
        ("export", "Exported"),
        ("other", "Other"),
    ]

    objects = ImmutableAuditQuerySet.as_manager()

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    school = models.ForeignKey(
        "schools.School", on_delete=models.PROTECT, related_name="audit_events"
    )
    campus = models.ForeignKey(
        "schools.Campus", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    action = models.CharField(max_length=16, choices=ACTION_CHOICES, default="other")
    module = models.CharField(max_length=80, db_index=True)
    object_type = models.CharField(max_length=120, blank=True)
    object_id = models.CharField(max_length=120, blank=True)
    summary = models.CharField(max_length=500)
    changes = models.JSONField(default=dict, blank=True)
    reason = models.CharField(max_length=500, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("school", "-created_at"), name="audit_school_date_idx"),
            models.Index(fields=("school", "module", "-created_at"), name="audit_school_mod_idx"),
            models.Index(fields=("school", "action", "-created_at"), name="audit_school_act_idx"),
        ]

    def __str__(self):
        return f"{self.get_action_display()} · {self.summary}"

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValueError("Audit events are immutable and cannot be edited.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit events are immutable and cannot be deleted.")
