from django.contrib import admin
from .models import AIWorkspaceAccess, AIConversation, AIMessage, AIUsageEvent


@admin.register(AIWorkspaceAccess)
class AIWorkspaceAccessAdmin(admin.ModelAdmin):
    list_display = ("school", "provider_is_configured", "provider_model", "monthly_token_limit", "updated_at")
    search_fields = ("school__name", "school__subdomain")
    readonly_fields = ("school", "provider_name", "provider_model", "provider_api_key_encrypted", "updated_at")
    fields = ("school", "provider_name", "provider_model", "provider_api_key_encrypted", "monthly_token_limit", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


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
