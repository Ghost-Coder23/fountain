from django.urls import path
from . import views
app_name="library"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("books/",views.books,name="books"),
 path("books/add/",views.book_add,name="book_add"),
 path("books/<int:pk>/edit/",views.book_edit,name="book_edit"),
 path("books/<int:book_pk>/copies/add/",views.copy_add,name="copy_add"),
 path("loans/",views.loans,name="loans"),
 path("loans/issue/",views.loan_add,name="loan_add"),
 path("loans/<int:pk>/return/",views.loan_return,name="loan_return"),
 path("loans/<int:pk>/renew/",views.loan_renew,name="loan_renew"),
 path("policy/",views.policy,name="policy"),
 path("reservations/",views.reservations,name="reservations"),
 path("reservations/add/",views.reservation_add,name="reservation_add"),
 path("reservations/<int:pk>/cancel/",views.reservation_cancel,name="reservation_cancel"),
 path("reservations/<int:pk>/fulfil/",views.reservation_fulfill,name="reservation_fulfill"),
]
