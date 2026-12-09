from django.urls import path
from . import views

app_name = "hostel"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("buildings/", views.buildings, name="buildings"),
    path("buildings/add/", views.building_add, name="building_add"),
    path("buildings/<int:pk>/edit/", views.building_edit, name="building_edit"),
    path("rooms/", views.rooms, name="rooms"),
    path("rooms/add/", views.room_add, name="room_add"),
    path("rooms/<int:room_pk>/beds/", views.beds, name="beds"),
    path("rooms/<int:room_pk>/beds/add/", views.bed_add, name="bed_add"),
    path("rooms/<int:pk>/edit/", views.room_edit, name="room_edit"),
    path("beds/<int:pk>/edit/", views.bed_edit, name="bed_edit"),
    path("allocations/", views.allocations, name="allocations"),
    path("allocations/add/", views.allocation_add, name="allocation_add"),
    path("allocations/<int:pk>/edit/", views.allocation_edit, name="allocation_edit"),
    path("allocations/<int:pk>/end/", views.allocation_end, name="allocation_end"),
    path("roll-calls/", views.roll_calls, name="roll_calls"),
    path("roll-calls/add/", views.roll_call_add, name="roll_call_add"),
    path("roll-calls/<int:pk>/", views.roll_call_detail, name="roll_call_detail"),
    path("leave-passes/", views.leave_passes, name="leave_passes"),
    path("leave-passes/add/", views.leave_pass_add, name="leave_pass_add"),
    path("leave-passes/<int:pk>/<str:action>/", views.leave_pass_action, name="leave_pass_action"),
    path("visitors/", views.visitors, name="visitors"),
    path("visitors/add/", views.visitor_add, name="visitor_add"),
    path("visitors/<int:pk>/checkout/", views.visitor_checkout, name="visitor_checkout"),
    path("inspections/", views.inspections, name="inspections"),
    path("inspections/add/", views.inspection_add, name="inspection_add"),
    path("incidents/", views.incidents, name="incidents"),
    path("incidents/add/", views.incident_add, name="incident_add"),
    path("incidents/<int:pk>/resolve/", views.incident_resolve, name="incident_resolve"),
]
