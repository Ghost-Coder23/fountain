from django.contrib import admin
from .models import (
    TransportDriver, TransportVehicle, TransportRoute, RouteStop,
    StudentTransportAllocation, TransportRun, TransportRunAttendance,
    VehicleMaintenance, TransportIncident, TransportFeeSchedule,
    TransportFeeCharge,
)


@admin.register(TransportFeeSchedule)
class TransportFeeScheduleAdmin(admin.ModelAdmin):
    list_display = ("route", "amount", "currency", "effective_from", "effective_to", "is_active")
    list_filter = ("currency", "is_active")
    search_fields = ("route__name", "route__code")
    readonly_fields = ("created_at",)


@admin.register(TransportFeeCharge)
class TransportFeeChargeAdmin(admin.ModelAdmin):
    list_display = ("allocation", "period_start", "amount", "currency", "invoice")
    list_filter = ("currency", "period_start")
    search_fields = ("allocation__student__admission_number", "invoice__invoice_number")
    readonly_fields = ("school", "schedule", "allocation", "invoice", "period_start", "period_end", "amount", "currency", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (
    TransportDriver, TransportVehicle, TransportRoute, RouteStop,
    StudentTransportAllocation, TransportRun, TransportRunAttendance,
    VehicleMaintenance, TransportIncident,
):
    admin.site.register(model)
