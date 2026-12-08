from django.urls import path

from . import platform_views

app_name = "core"

urlpatterns = [
    path("", platform_views.apps_catalogue, name="apps"),
    path("order/", platform_views.save_app_order, name="save_app_order"),
    path("developer-studio/", platform_views.developer_studio, name="developer_studio"),
    path("<slug:module_key>/", platform_views.app_detail, name="app_detail"),
    path("<slug:module_key>/install/", platform_views.install_school_module, name="install_module"),
    path("<slug:module_key>/activate/", platform_views.activate_school_module, name="activate_module"),
    path("<slug:module_key>/deactivate/", platform_views.deactivate_school_module, name="deactivate_module"),
    path("<slug:module_key>/uninstall/", platform_views.uninstall_school_module, name="uninstall_module"),
    path("<slug:module_key>/roles/", platform_views.update_module_roles, name="update_module_roles"),
]
