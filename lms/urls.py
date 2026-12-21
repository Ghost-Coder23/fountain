from django.urls import path
from . import views
app_name="lms"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("courses/add/",views.course_add,name="course_add"),
 path("courses/<int:pk>/",views.course_detail,name="course_detail"),
 path("courses/<int:pk>/edit/",views.course_edit,name="course_edit"),
 path("lessons/<int:pk>/edit/",views.lesson_edit,name="lesson_edit"),
 path("assignments/<int:pk>/edit/",views.assignment_edit,name="assignment_edit"),
 path("courses/<int:pk>/lessons/add/",views.lesson_add,name="lesson_add"),
 path("lessons/<int:pk>/complete/",views.lesson_complete,name="lesson_mark_done"),
 path("lessons/<int:pk>/progress/",views.lesson_progress_update,name="lesson_progress_update"),
 path("courses/<int:pk>/assignments/add/",views.assignment_add,name="assignment_add"),
 path("assignments/<int:pk>/submit/",views.assignment_submit,name="assignment_submit"),
 path("submissions/<int:pk>/grade/",views.submission_grade,name="submission_grade"),
]

urlpatterns += [
 path("courses/<int:pk>/quizzes/add/",views.quiz_add,name="quiz_add"),
 path("quizzes/<int:pk>/edit/",views.quiz_edit,name="quiz_edit"),
 path("quizzes/<int:pk>/publish/",views.quiz_publish,name="quiz_publish"),
 path("quiz-questions/<int:pk>/edit/",views.quiz_question_edit,name="quiz_question_edit"),
 path("quizzes/<int:pk>/questions/add/",views.quiz_question_add,name="quiz_question_add"),
 path("quizzes/<int:pk>/",views.quiz_detail,name="quiz_detail"),
 path("quizzes/<int:pk>/begin/",views.quiz_begin,name="quiz_start_attempt"),
 path("quizzes/<int:pk>/start/",views.quiz_start,name="quiz_start"),
 path("quizzes/<int:pk>/submit/",views.quiz_submit,name="quiz_submit"),
 path("quiz-answers/<int:pk>/grade/",views.quiz_answer_grade,name="quiz_answer_grade"),
]
