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
]
