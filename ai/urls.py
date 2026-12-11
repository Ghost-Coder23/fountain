from django.urls import path
from . import views

app_name = "ai"
urlpatterns = [
    path("", views.assistant, name="assistant"),
    path("request-access/", views.request_access, name="request_access"),
    path("usage/", views.usage_dashboard, name="usage"),
]
