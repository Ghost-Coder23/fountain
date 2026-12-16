from django.urls import path
from . import views
app_name="discipline"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("cases/add/",views.case_add,name="case_add"),
 path("cases/<int:pk>/",views.case_detail,name="case_detail"),
 path("cases/<int:pk>/resolve/",views.case_resolve,name="case_resolve"),
 path("cases/<int:pk>/guardian-contact/",views.guardian_contact_record,name="guardian_contact_record"),
 path("cases/<int:pk>/interventions/add/",views.intervention_add,name="intervention_add"),
 path("interventions/<int:pk>/complete/",views.intervention_complete,name="intervention_complete"),
]
