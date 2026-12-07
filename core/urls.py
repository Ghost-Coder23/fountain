from django.urls import path

from . import platform_views

app_name = "core"

urlpatterns = [
    path("workspace/", platform_views.workspace_dashboard, name="workspace"),
    path("", platform_views.apps_catalogue, name="apps"),
    path("<slug:module_key>/install/", platform_views.install_school_module, name="install_module"),
    path("<slug:module_key>/activate/", platform_views.activate_school_module, name="activate_module"),
    path("<slug:module_key>/deactivate/", platform_views.deactivate_school_module, name="deactivate_module"),
]
