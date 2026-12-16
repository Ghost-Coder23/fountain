from django.urls import path
from . import views

app_name = "ai"
urlpatterns = [
    path("", views.assistant, name="assistant"),
    path("settings/", views.ai_settings, name="settings"),
    path("settings/save/", views.save_ai_settings, name="save_settings"),
    path("settings/providers/add/", views.add_provider_credential, name="add_provider_credential"),
    path("settings/providers/<int:credential_id>/remove/", views.remove_provider_credential, name="remove_provider_credential"),
    path("usage/", views.usage_dashboard, name="usage"),
    path("imports/<int:batch_id>/confirm/", views.confirm_import, name="confirm_import"),
]
