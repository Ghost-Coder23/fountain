from django.urls import path
from . import views

app_name = "assets"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("register/", views.asset_create, name="asset_create"),
    path("maintenance/request/", views.work_order_create, name="work_order_create"),
    path("maintenance/<int:pk>/update/", views.work_order_update, name="work_order_update"),
]
