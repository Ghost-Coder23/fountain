from django.urls import path
from . import views

app_name = "assets"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("register/", views.asset_create, name="asset_create"),
    path("<int:pk>/edit/", views.asset_edit, name="asset_edit"),
    path("maintenance/request/", views.work_order_create, name="work_order_create"),
    path("maintenance/schedules/add/", views.schedule_create, name="schedule_create"),
    path("maintenance/schedules/<int:pk>/edit/", views.schedule_edit, name="schedule_edit"),
    path("maintenance/schedules/<int:pk>/generate/", views.generate_scheduled_work_order, name="schedule_generate"),
    path("maintenance/<int:pk>/update/", views.work_order_update, name="work_order_update"),
    path("maintenance/<int:pk>/manage/", views.work_order_manage, name="work_order_manage"),
]
