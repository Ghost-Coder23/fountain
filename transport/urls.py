from django.urls import path
from . import views

app_name = "transport"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("drivers/", views.drivers, name="drivers"),
    path("drivers/add/", views.driver_add, name="driver_add"),
    path("vehicles/", views.vehicles, name="vehicles"),
    path("vehicles/add/", views.vehicle_add, name="vehicle_add"),
    path("routes/", views.routes, name="routes"),
    path("routes/add/", views.route_add, name="route_add"),
    path("routes/<int:pk>/stops/add/", views.stop_add, name="stop_add"),
    path("allocations/", views.allocations, name="allocations"),
    path("allocations/add/", views.allocation_add, name="allocation_add"),
]
