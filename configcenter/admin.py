from django.contrib import admin
from .models import SettingDefinition, SettingValue


@admin.register(SettingDefinition)
class SettingDefinitionAdmin(admin.ModelAdmin):
    list_display = ("label", "key", "category", "value_type", "is_active", "sort_order")
    list_filter = ("category", "value_type", "is_active")
    search_fields = ("key", "label", "description")
    ordering = ("category", "sort_order")


@admin.register(SettingValue)
class SettingValueAdmin(admin.ModelAdmin):
    list_display = ("school", "definition", "campus", "user", "updated_by", "updated_at")
    list_filter = ("school", "definition__category")
    search_fields = ("school__name", "definition__label", "reason")
    readonly_fields = tuple(field.name for field in SettingValue._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
