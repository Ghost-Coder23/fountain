from django.contrib import admin
from .models import ReportCardTemplate, GeneratedReport, ReportDefinition

admin.site.register(ReportCardTemplate)
admin.site.register(GeneratedReport)
admin.site.register(ReportDefinition)
