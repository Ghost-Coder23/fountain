from django.urls import path
from . import views, mobile_views

app_name = 'api'

urlpatterns = [
    path('mobile/csrf/', mobile_views.mobile_csrf, name='mobile_csrf'),
    path('mobile/session/', mobile_views.mobile_session_login, name='mobile_session_login'),
    path('mobile/session/logout/', mobile_views.mobile_session_logout, name='mobile_session_logout'),
    path('mobile/bootstrap/', mobile_views.mobile_bootstrap, name='mobile_bootstrap'),
    path('mobile/initial-sync/', mobile_views.mobile_initial_sync, name='mobile_initial_sync'),
    path('mobile/driver/active-trips/', mobile_views.mobile_driver_active_trips, name='mobile_driver_active_trips'),
    path('mobile/driver/trips/<int:run_id>/location/', mobile_views.mobile_driver_location, name='mobile_driver_location'),
    path('initial-sync/', views.InitialSyncView.as_view(), name='initial_sync'),
    path('sync/', views.BatchSyncView.as_view(), name='batch_sync'),
    path('csrf-refresh/', views.CsrfRefreshView.as_view(), name='csrf_refresh'),
]
