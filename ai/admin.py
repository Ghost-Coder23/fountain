from django.contrib import admin
from .models import AIWorkspaceAccess, AIConversation, AIMessage


@admin.register(AIWorkspaceAccess)
class AIWorkspaceAccessAdmin(admin.ModelAdmin):
    list_display = ("school", "status", "requested_by", "requested_at", "approved_by", "approved_at")
    list_filter = ("status",)
    search_fields = ("school__name", "school__subdomain", "requested_by__username")
    readonly_fields = ("requested_at", "approved_at", "updated_at")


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
