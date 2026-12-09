from django.urls import path
from . import views
app_name="lms"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("courses/add/",views.course_add,name="course_add"),
 path("courses/<int:pk>/",views.course_detail,name="course_detail"),
 path("courses/<int:pk>/lessons/add/",views.lesson_add,name="lesson_add"),
 path("courses/<int:pk>/assignments/add/",views.assignment_add,name="assignment_add"),
 path("assignments/<int:pk>/submit/",views.assignment_submit,name="assignment_submit"),
 path("submissions/<int:pk>/grade/",views.submission_grade,name="submission_grade"),
]
