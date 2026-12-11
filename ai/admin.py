from django.contrib import admin
from .models import AIWorkspaceAccess, AIConversation, AIMessage, AIUsageEvent


@admin.register(AIWorkspaceAccess)
class AIWorkspaceAccessAdmin(admin.ModelAdmin):
    list_display = ("school", "status", "requested_by", "requested_at", "approved_by", "approved_at")
    list_filter = ("status",)
    search_fields = ("school__name", "school__subdomain", "requested_by__username")
    readonly_fields = ("requested_at", "approved_at", "approved_by", "updated_at")
    fields = ("school", "status", "requested_by", "requested_at", "approved_by", "approved_at", "review_note", "monthly_token_limit", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        from django.utils import timezone
        if obj.status == "approved":
            obj.approved_by = request.user
            obj.approved_at = obj.approved_at or timezone.now()
        else:
            obj.approved_by = None
            obj.approved_at = None
        super().save_model(request, obj, form, change)


class AIMessageInline(admin.TabularInline):
    model = AIMessage
    extra = 0
    readonly_fields = ("role", "content", "metadata", "created_at")
    can_delete = False


@admin.register(AIConversation)
class AIConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "school", "user", "updated_at")
    list_filter = ("school",)
    search_fields = ("title", "school__name", "user__username")
    inlines = (AIMessageInline,)


@admin.register(AIUsageEvent)
class AIUsageEventAdmin(admin.ModelAdmin):
    list_display = ("school", "user", "model", "total_tokens", "provider_cost", "created_at")
    list_filter = ("provider", "model", "created_at")
    search_fields = ("school__name", "user__username", "model")
    readonly_fields = ("school", "user", "conversation", "provider", "model", "prompt_tokens", "completion_tokens", "total_tokens", "provider_cost", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
