from django.urls import path
from . import views

app_name = "hostel"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("buildings/", views.buildings, name="buildings"),
    path("buildings/add/", views.building_add, name="building_add"),
    path("rooms/", views.rooms, name="rooms"),
    path("rooms/add/", views.room_add, name="room_add"),
    path("rooms/<int:room_pk>/beds/add/", views.bed_add, name="bed_add"),
    path("allocations/", views.allocations, name="allocations"),
    path("allocations/add/", views.allocation_add, name="allocation_add"),
    path("allocations/<int:pk>/end/", views.allocation_end, name="allocation_end"),
]
