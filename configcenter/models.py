from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class SettingDefinition(models.Model):
    VALUE_TYPES = [
        ("text", "Text"),
        ("integer", "Whole number"),
        ("decimal", "Decimal"),
        ("boolean", "On / Off"),
        ("choice", "Selection"),
    ]
    key = models.SlugField(max_length=120, unique=True)
    module_key = models.SlugField(max_length=80, blank=True, default="", db_index=True, help_text="Owning application. Empty means platform-wide.")
    category = models.CharField(max_length=60, db_index=True)
    label = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    value_type = models.CharField(max_length=12, choices=VALUE_TYPES, default="text")
    default_value = models.JSONField(default=dict, blank=True)
    choices = models.JSONField(default=list, blank=True)
    allowed_scopes = models.JSONField(default=list)
    allowed_roles = models.JSONField(default=list, blank=True)
    is_sensitive = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ("category", "sort_order", "label")

    def __str__(self):
        return f"{self.category} · {self.label}"


class SettingValue(models.Model):
    definition = models.ForeignKey(
        SettingDefinition, on_delete=models.PROTECT, related_name="values"
    )
    school = models.ForeignKey(
        "schools.School", on_delete=models.CASCADE, related_name="configuration_values"
    )
    campus = models.ForeignKey(
        "schools.Campus", null=True, blank=True, on_delete=models.CASCADE,
        related_name="configuration_values",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
        related_name="configuration_preferences",
    )
    value = models.JSONField()
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="updated_configuration_values",
    )
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("definition__category", "definition__sort_order")
        constraints = [
            models.CheckConstraint(
                condition=~(models.Q(campus__isnull=False) & models.Q(user__isnull=False)),
                name="setting_value_single_scope",
            ),
            models.UniqueConstraint(
                fields=("school", "definition"),
                condition=models.Q(campus__isnull=True, user__isnull=True),
                name="unique_school_setting_value",
            ),
            models.UniqueConstraint(
                fields=("school", "definition", "campus"),
                condition=models.Q(campus__isnull=False, user__isnull=True),
                name="unique_campus_setting_value",
            ),
            models.UniqueConstraint(
                fields=("school", "definition", "user"),
                condition=models.Q(campus__isnull=True, user__isnull=False),
                name="unique_user_setting_value",
            ),
        ]

    def clean(self):
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to the selected school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def scope_label(self):
        if self.user_id:
            return "Personal preference"
        if self.campus_id:
            return f"Campus · {self.campus.name}"
        return "School default"


class DemoDataBatch(models.Model):
    """Tracks records created by the school-scoped demo data loader."""
    school = models.ForeignKey("schools.School", on_delete=models.CASCADE, related_name="demo_data_batches")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    size = models.CharField(max_length=12, choices=[("small", "Small"), ("medium", "Medium"), ("full", "Full")])
    status = models.CharField(max_length=12, choices=[("loaded", "Loaded"), ("cleared", "Cleared")], default="loaded")
    records = models.JSONField(default=list, blank=True)
    counts = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    cleared_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
