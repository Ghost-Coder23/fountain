from django.contrib import admin

from .models import Asset, MaintenanceWorkOrder, MaintenanceSchedule


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("asset_tag", "name", "category", "campus", "status", "warranty_expires_on")
    list_filter = ("school", "campus", "status", "category")
    search_fields = ("asset_tag", "name", "serial_number", "location")
    readonly_fields = ("created_at", "updated_at")


@admin.register(MaintenanceWorkOrder)
class MaintenanceWorkOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "asset", "campus", "priority", "status", "scheduled_for")
    list_filter = ("school", "campus", "priority", "status")
    search_fields = ("title", "asset__asset_tag", "asset__name", "description")
    readonly_fields = ("created_at", "updated_at", "completed_at")


@admin.register(MaintenanceSchedule)
class MaintenanceScheduleAdmin(admin.ModelAdmin):
    list_display = ("title", "asset", "campus", "frequency", "next_due_date", "is_active")
    list_filter = ("school", "campus", "frequency", "is_active")
    search_fields = ("title", "asset__asset_tag", "asset__name", "description")
    readonly_fields = ("created_at", "updated_at", "last_generated_for")
