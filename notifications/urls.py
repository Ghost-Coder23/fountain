"""Notifications URL configuration"""
from django.urls import path
from . import views

app_name = 'notifications'

urlpatterns = [
    path('', views.notification_list, name='list'),
    path('delivery-log/', views.delivery_log, name='delivery_log'),
    path('unread/', views.unread_count, name='unread_count'),
    path('<int:pk>/read/', views.mark_read, name='mark_read'),
    path('announcements/', views.announcements, name='announcements'),
    path('announcements/create/', views.create_announcement, name='create_announcement'),
    path('announcements/<int:pk>/withdraw/', views.withdraw_announcement, name='announcement_withdraw'),
    path('activity/', views.activity_feed, name='activity_feed'),
    path('audit/', views.audit_log, name='audit_log'),
    path('invoice/<int:pk>/undo-void/', views.undo_void_invoice, name='undo_void_invoice'),
]
