"""Reports URL configuration"""
from django.urls import path
from . import views, export_views

app_name = 'reports'

urlpatterns = [
    path('builder/', __import__('reports.report_builder_views', fromlist=['report_builder']).report_builder, name='builder'),
    path('builder/<int:pk>/excel/', __import__('reports.report_builder_views', fromlist=['report_builder_excel']).report_builder_excel, name='builder_excel'),
    path('builder/<int:pk>/pdf/', __import__('reports.report_builder_views', fromlist=['report_builder_pdf']).report_builder_pdf, name='builder_pdf'),
    path('generate/<uuid:student_id>/<uuid:term_id>/', views.generate_report_card, name='generate'),
    path('download/<uuid:pk>/', views.download_report, name='download'),
    path('class/<uuid:class_id>/<uuid:term_id>/', views.generate_class_reports, name='generate_class'),
    path('excel/student/<uuid:student_id>/<uuid:term_id>/', export_views.export_student_results_excel, name='export_student_excel'),
    path('excel/class/<uuid:class_id>/<uuid:term_id>/', export_views.export_class_results_excel, name='export_class_excel'),
    path('layouts/', export_views.report_layouts, name='layouts'),
    path('layouts/add/', export_views.report_layout_create, name='layout_add'),
    path('layouts/<int:pk>/edit/', export_views.report_layout_edit, name='layout_edit'),
]
