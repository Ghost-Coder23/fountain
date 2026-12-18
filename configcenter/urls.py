from django.urls import path
from . import views

app_name = "configcenter"

urlpatterns = [
    path("", views.configuration_dashboard, name="dashboard"),
    path("demo-data/", views.configuration_dashboard, name="demo_data"),
    path("modules/<slug:module_key>/", views.configuration_dashboard, name="module_settings"),
]
