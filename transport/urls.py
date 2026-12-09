from django.urls import path
from . import views

app_name = "transport"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("drivers/", views.drivers, name="drivers"),
    path("drivers/add/", views.driver_add, name="driver_add"),
    path("drivers/<int:pk>/edit/", views.driver_edit, name="driver_edit"),
    path("drivers/<int:pk>/edit/", views.driver_edit, name="driver_edit"),
    path("vehicles/", views.vehicles, name="vehicles"),
    path("vehicles/add/", views.vehicle_add, name="vehicle_add"),
    path("vehicles/<int:pk>/edit/", views.vehicle_edit, name="vehicle_edit"),
    path("vehicles/<int:pk>/edit/", views.vehicle_edit, name="vehicle_edit"),
    path("routes/", views.routes, name="routes"),
    path("routes/add/", views.route_add, name="route_add"),
    path("routes/<int:pk>/edit/", views.route_edit, name="route_edit"),
    path("routes/<int:pk>/edit/", views.route_edit, name="route_edit"),
    path("routes/<int:pk>/stops/add/", views.stop_add, name="stop_add"),
    path("stops/<int:pk>/edit/", views.stop_edit, name="stop_edit"),
    path("stops/<int:pk>/edit/", views.stop_edit, name="stop_edit"),
    path("allocations/", views.allocations, name="allocations"),
    path("allocations/add/", views.allocation_add, name="allocation_add"),
    path("allocations/<int:pk>/edit/", views.allocation_edit, name="allocation_edit"),
    path("allocations/<int:pk>/end/", views.allocation_end, name="allocation_end"),
    path("allocations/<int:pk>/edit/", views.allocation_edit, name="allocation_edit"),
    path("allocations/<int:pk>/end/", views.allocation_end, name="allocation_end"),
]
