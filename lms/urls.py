from django.urls import path
from . import views
app_name="lms"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("courses/add/",views.course_add,name="course_add"),
 path("courses/<int:pk>/",views.course_detail,name="course_detail"),
 path("courses/<int:pk>/lessons/add/",views.lesson_add,name="lesson_add"),
 path("lessons/<int:pk>/complete/",views.lesson_complete,name="lesson_complete"),
 path("courses/<int:pk>/assignments/add/",views.assignment_add,name="assignment_add"),
 path("assignments/<int:pk>/submit/",views.assignment_submit,name="assignment_submit"),
 path("submissions/<int:pk>/grade/",views.submission_grade,name="submission_grade"),
]

urlpatterns += [
 path("courses/<int:pk>/quizzes/add/",views.quiz_add,name="quiz_add"),
 path("quizzes/<int:pk>/questions/add/",views.quiz_question_add,name="quiz_question_add"),
 path("quizzes/<int:pk>/",views.quiz_detail,name="quiz_detail"),
 path("quizzes/<int:pk>/begin/",views.quiz_begin,name="quiz_start_attempt"),
 path("quizzes/<int:pk>/start/",views.quiz_start,name="quiz_start"),
 path("quizzes/<int:pk>/submit/",views.quiz_submit,name="quiz_submit"),
 path("quiz-answers/<int:pk>/grade/",views.quiz_answer_grade,name="quiz_answer_grade"),
]
