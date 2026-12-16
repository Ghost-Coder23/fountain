"""Schools URL configuration"""
from django.urls import path
from django.views.generic.base import RedirectView
from . import views
from . import campus_views

urlpatterns = [
    path('campuses/', campus_views.campus_list, name='campuses'),
    path('campuses/add/', campus_views.campus_create, name='campus_create'),
    path('campuses/<int:campus_id>/update/', campus_views.campus_update, name='campus_update'),
    path('campuses/<int:campus_id>/assign/', campus_views.campus_assign_user, name='campus_assign_user'),
    path('campus-assignments/<int:assignment_id>/deactivate/', campus_views.campus_assignment_deactivate, name='campus_assignment_deactivate'),
    path('dashboard/', RedirectView.as_view(url='/workspace/', permanent=False), name='dashboard'),
    path('settings/', views.SchoolSettingsView.as_view(), name='school_settings'),
    path('users/', views.UserManagementView.as_view(), name='user_management'),
    path('access-control/', views.access_control, name='access_control'),
    path('roles/', views.school_roles, name='school_roles'),
    path('roles/new/', views.school_role_edit, name='school_role_create'),
    path('roles/<uuid:pk>/edit/', views.school_role_edit, name='school_role_edit'),
    path('roles/<uuid:pk>/toggle/', views.school_role_toggle, name='school_role_toggle'),
    path('users/add/', views.add_school_user, name='add_school_user'),
    path('user/<uuid:pk>/edit/', views.school_user_edit, name='user_edit'),
    path('user/<uuid:pk>/deactivate/', views.school_user_deactivate, name='user_deactivate'),
    path('user/<uuid:pk>/password-link/', views.school_user_password_link, name='user_password_link'),
    path('parent/register/', views.ParentRegistrationView.as_view(), name='parent_register'),
    path('parent/registration-qr/', views.registration_qr_code, name='registration_qr_code'),
    path('parent/toggle-registration/', views.toggle_registration, name='toggle_registration'),
    path('parent/regenerate-token/', views.regenerate_registration_token, name='regenerate_registration_token'),
    path('upload-signature/', views.upload_signature, name='upload_signature'),
    path('offline-sync/', views.offline_sync_page, name='offline_sync'),
    path('backup/', views.data_backup, name='data_backup'),
]
