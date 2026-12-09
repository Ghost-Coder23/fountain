import uuid
from django.conf import settings
from django.db import models


class SyncBaseModel(models.Model):
    """Base model for records that need offline synchronisation."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        abstract = True


class TenantManager(models.Manager):
    """Default manager retained for compatibility with existing single-school deployments."""
    def get_queryset(self):
        return super().get_queryset()


class ModuleDefinition(models.Model):
    """BC Labs-controlled catalogue entry for a module shipped with AcademiaLink."""
    CATEGORY_CHOICES = [
        ("academic", "Academic"),
        ("finance", "Finance"),
        ("administration", "Administration"),
        ("engagement", "Engagement"),
        ("operations", "Operations"),
        ("platform", "Platform"),
    ]

    key = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    app_label = models.CharField(max_length=100)
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, default="academic")
    icon = models.CharField(max_length=60, default="grid")
    version = models.CharField(max_length=30, default="1.0.0")
    AVAILABILITY_CHOICES = [
        ("available", "Available"),
        ("in_development", "In development"),
        ("planned", "Planned"),
    ]
    availability_status = models.CharField(
        max_length=20, choices=AVAILABILITY_CHOICES, default="available",
        help_text="Only available applications can be installed and activated by schools.",
    )
    is_core = models.BooleanField(default=False)
    is_listed = models.BooleanField(default=True)
    is_paid = models.BooleanField(default=False)
    requires_subscription = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=100)
    navigation = models.JSONField(default=list, blank=True)
    tagline = models.CharField(max_length=180, blank=True)
    publisher = models.CharField(max_length=120, default="BC Labs")
    publisher_url = models.URLField(blank=True)
    documentation_url = models.URLField(blank=True)
    support_url = models.URLField(blank=True)
    features = models.JSONField(default=list, blank=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sort_order", "name")

    def __str__(self):
        return self.name


class ModuleDependency(models.Model):
    """A required module dependency; optional integrations are deliberately not implicit."""
    module = models.ForeignKey(
        ModuleDefinition, on_delete=models.CASCADE, related_name="dependency_links"
    )
    dependency = models.ForeignKey(
        ModuleDefinition, on_delete=models.PROTECT, related_name="required_by"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("module", "dependency"), name="unique_module_dependency"
            ),
        ]

    def __str__(self):
        return f"{self.module.key} requires {self.dependency.key}"


class SchoolModule(models.Model):
    """Per-school installation, activation and cached commercial entitlement."""
    ENTITLEMENT_CHOICES = [
        ("not_required", "Not required"),
        ("pending", "Pending verification"),
        ("active", "Active"),
        ("grace", "Grace period"),
        ("expired", "Expired"),
        ("suspended", "Suspended"),
    ]

    school = models.ForeignKey(
        "schools.School", on_delete=models.CASCADE, related_name="module_installations"
    )
    module = models.ForeignKey(
        ModuleDefinition, on_delete=models.PROTECT, related_name="school_installations"
    )
    is_installed = models.BooleanField(default=False)
    is_enabled = models.BooleanField(default=False)
    allowed_roles = models.JSONField(
        default=list,
        blank=True,
        help_text="School roles allowed to open this module. Empty means all active school members.",
    )
    entitlement_status = models.CharField(
        max_length=20, choices=ENTITLEMENT_CHOICES, default="not_required"
    )
    subscription_reference = models.CharField(max_length=120, blank=True)
    subscription_expires_at = models.DateTimeField(null=True, blank=True)
    grace_until = models.DateTimeField(null=True, blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    entitlement_payload = models.JSONField(default=dict, blank=True)
    installed_at = models.DateTimeField(null=True, blank=True)
    enabled_at = models.DateTimeField(null=True, blank=True)
    installed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="installed_school_modules",
    )
    enabled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="enabled_school_modules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("module__sort_order", "module__name")
        constraints = [
            models.UniqueConstraint(
                fields=("school", "module"), name="unique_school_module_installation"
            )
        ]

    def __str__(self):
        return f"{self.school} — {self.module.name}"

    @property
    def has_valid_entitlement(self):
        if not self.module.requires_subscription:
            return True
        from django.utils import timezone

        now = timezone.now()
        if self.entitlement_status == "active":
            return self.subscription_expires_at is None or self.subscription_expires_at >= now
        if self.entitlement_status == "grace":
            return self.grace_until is not None and self.grace_until >= now
        return False


class SchoolAppPreference(models.Model):
    """Per-user ordering of application tiles inside a school's workspace/catalogue."""
    school = models.ForeignKey("schools.School", on_delete=models.CASCADE, related_name="app_preferences")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="school_app_preferences")
    module = models.ForeignKey(ModuleDefinition, on_delete=models.CASCADE, related_name="user_preferences")
    sort_order = models.PositiveIntegerField(default=100)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sort_order", "module__name")
        constraints = [models.UniqueConstraint(fields=("school", "user", "module"), name="unique_user_school_app_preference")]


class ExtensionSubmission(models.Model):
    """A reviewed reference to a public GitHub extension; repository code is never executed here."""
    STATUS_CHOICES = [
        ("draft", "Draft"),
        ("submitted", "Submitted for review"),
        ("approved", "Approved"),
        ("rejected", "Changes requested"),
    ]

    school = models.ForeignKey(
        "schools.School", on_delete=models.CASCADE, related_name="extension_submissions"
    )
    repository_url = models.URLField(max_length=300)
    repository_owner = models.CharField(max_length=100)
    repository_name = models.CharField(max_length=100)
    branch = models.CharField(max_length=120)
    commit_sha = models.CharField(max_length=40)
    manifest = models.JSONField(default=dict)
    validation_results = models.JSONField(default=dict, blank=True)
    ci_status = models.CharField(max_length=30, default="unknown")
    ci_conclusion = models.CharField(max_length=30, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="submitted_extensions",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reviewed_extensions",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)
    version_history = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("school", "repository_owner", "repository_name", "branch"),
                name="unique_school_extension_repository_branch",
            ),
        ]

    def __str__(self):
        return f"{self.repository_owner}/{self.repository_name} ({self.branch})"
