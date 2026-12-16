import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models


class AIWorkspaceAccess(models.Model):
    STATUS_CHOICES = [
        ("not_requested", "Not requested"),
        ("pending", "Pending platform approval"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("suspended", "Suspended"),
    ]
    school = models.OneToOneField("schools.School", on_delete=models.CASCADE, related_name="ai_workspace_access")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="not_requested")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="ai_access_requests")
    requested_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_ai_workspaces")
    approved_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    monthly_token_limit = models.PositiveIntegerField(default=200000, help_text="Maximum AI tokens for this school per calendar month. Set to 0 for unlimited use.")
    provider_api_key_encrypted = models.TextField(blank=True, editable=False)
    provider_model = models.CharField(max_length=120, default="openai/gpt-4o-mini")
    provider_name = models.CharField(max_length=40, choices=[("openrouter", "OpenRouter"), ("openai", "OpenAI"), ("groq", "Groq"), ("anthropic", "Anthropic"), ("gemini", "Google Gemini"), ("deepseek", "DeepSeek")], default="openrouter")
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def provider_is_configured(self):
        return bool(self.provider_api_key_encrypted)

    @staticmethod
    def _token_cipher():
        secret = str(getattr(settings, "ACADEMIALINK_AI_ENCRYPTION_KEY", settings.SECRET_KEY)).encode("utf-8")
        key = base64.urlsafe_b64encode(hashlib.sha256(secret + b":academialink-ai-provider-token").digest())
        return Fernet(key)

    def set_provider_api_key(self, raw_key):
        raw_key = (raw_key or "").strip()
        if raw_key:
            self.provider_api_key_encrypted = self._token_cipher().encrypt(raw_key.encode("utf-8")).decode("ascii")
        else:
            self.provider_api_key_encrypted = ""

    def get_provider_api_key(self):
        if not self.provider_api_key_encrypted:
            return ""
        try:
            return self._token_cipher().decrypt(self.provider_api_key_encrypted.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            raise ValueError("The saved AI provider token cannot be decrypted. Re-enter the token in AI Settings.") from exc

    class Meta:
        verbose_name = "AI workspace access"
        verbose_name_plural = "AI workspace access"

    def __str__(self):
        return f"{self.school} — {self.get_status_display()}"


class AIProviderCredential(models.Model):
    """One encrypted provider key in a school's ordered AI fallback pool."""
    PROVIDER_CHOICES = [
        ("openrouter", "OpenRouter"), ("openai", "OpenAI"), ("groq", "Groq"),
        ("anthropic", "Anthropic"), ("gemini", "Google Gemini"), ("deepseek", "DeepSeek"),
    ]
    workspace = models.ForeignKey(AIWorkspaceAccess, on_delete=models.CASCADE, related_name="provider_credentials")
    provider = models.CharField(max_length=40, choices=PROVIDER_CHOICES)
    model = models.CharField(max_length=120)
    api_key_encrypted = models.TextField(blank=True, editable=False)
    priority = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def set_api_key(self, raw_key):
        raw_key = (raw_key or "").strip()
        self.api_key_encrypted = AIWorkspaceAccess._token_cipher().encrypt(raw_key.encode("utf-8")).decode("ascii") if raw_key else ""

    def get_api_key(self):
        if not self.api_key_encrypted:
            return ""
        try:
            return AIWorkspaceAccess._token_cipher().decrypt(self.api_key_encrypted.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
            raise ValueError("This saved provider key cannot be decrypted. Remove it and add it again.") from exc

    class Meta:
        ordering = ("priority", "created_at")


class AIConversation(models.Model):
    school = models.ForeignKey("schools.School", on_delete=models.CASCADE, related_name="ai_conversations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_conversations")
    title = models.CharField(max_length=180, default="New conversation")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)

    def __str__(self):
        return self.title


class AIMessage(models.Model):
    ROLE_CHOICES = [("user", "User"), ("assistant", "Assistant")]
    conversation = models.ForeignKey(AIConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=12, choices=ROLE_CHOICES)
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.role}: {self.content[:60]}"

class AIUsageEvent(models.Model):
    school = models.ForeignKey("schools.School", on_delete=models.CASCADE, related_name="ai_usage_events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="ai_usage_events")
    conversation = models.ForeignKey(AIConversation, null=True, blank=True, on_delete=models.SET_NULL, related_name="usage_events")
    provider = models.CharField(max_length=40, default="openrouter")
    model = models.CharField(max_length=120)
    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    total_tokens = models.PositiveIntegerField(default=0)
    provider_cost = models.DecimalField(max_digits=14, decimal_places=8, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.school} · {self.model} · {self.total_tokens} tokens"


class AIImportBatch(models.Model):
    TARGET_CHOICES = [
        ("subjects", "Academic subjects"),
        ("class_levels", "Class / grade levels"),
        ("students", "Student roster"),
        ("staff", "Staff and teacher roster"),
    ]
    STATUS_CHOICES = [("draft", "Awaiting approval"), ("imported", "Imported")]
    school = models.ForeignKey("schools.School", on_delete=models.CASCADE, related_name="ai_import_batches")
    conversation = models.ForeignKey(AIConversation, null=True, blank=True, on_delete=models.SET_NULL, related_name="import_batches")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_import_batches")
    file_name = models.CharField(max_length=255)
    target_module = models.CharField(max_length=30, choices=TARGET_CHOICES)
    records = models.JSONField(default=list)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    imported_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.file_name} · {self.get_target_module_display()} · {self.status}"
