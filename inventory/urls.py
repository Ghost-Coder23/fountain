from django.urls import path
from . import views

app_name = 'inventory'

urlpatterns = [
    path('', views.inventory_dashboard, name='dashboard'),
    path('add-category/', views.add_asset_category, name='add_category'),
    path('add-item/', views.add_asset_item, name='add_item'),
    path('assets/<int:pk>/edit/', views.edit_asset_item, name='edit_item'),
    path('assets/<int:pk>/movement/', views.record_asset_movement, name='movement'),
    path('assets/<int:pk>/history/', views.asset_movement_history, name='history'),
    path('stocktakes/', views.stocktakes, name='stocktakes'),
    path('stocktakes/start/', views.stocktake_start, name='stocktake_start'),
    path('stocktakes/<int:pk>/', views.stocktake_detail, name='stocktake_detail'),
    path('stocktakes/<int:pk>/post/', views.stocktake_post, name='stocktake_post'),
    path('stocktakes/<int:pk>/cancel/', views.stocktake_cancel, name='stocktake_cancel'),
]
