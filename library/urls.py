from django.urls import path
from . import views
app_name="library"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("books/",views.books,name="books"),
 path("books/add/",views.book_add,name="book_add"),
 path("books/<int:pk>/edit/",views.book_edit,name="book_edit"),
 path("books/<int:book_pk>/copies/add/",views.copy_add,name="copy_add"),
 path("copies/<int:pk>/edit/",views.copy_edit,name="copy_edit"),
 path("loans/",views.loans,name="loans"),
 path("copies/lookup/",views.copy_lookup,name="copy_lookup"),
 path("loans/issue/",views.loan_add,name="loan_add"),
 path("loans/<int:pk>/return/",views.loan_return,name="loan_return"),
 path("loans/<int:pk>/renew/",views.loan_renew,name="loan_renew"),
 path("policy/",views.policy,name="policy"),
 path("reservations/",views.reservations,name="reservations"),
 path("reservations/add/",views.reservation_add,name="reservation_add"),
 path("reservations/<int:pk>/cancel/",views.reservation_cancel,name="reservation_cancel"),
 path("reservations/<int:pk>/fulfil/",views.reservation_fulfill,name="reservation_fulfill"),
]

urlpatterns += [
 path("suppliers/",views.suppliers,name="suppliers"),
 path("suppliers/add/",views.supplier_add,name="supplier_add"),
 path("suppliers/<int:pk>/edit/",views.supplier_edit,name="supplier_edit"),
 path("acquisitions/",views.purchase_orders,name="purchase_orders"),
 path("acquisitions/add/",views.purchase_order_add,name="purchase_order_add"),
 path("acquisitions/<int:pk>/",views.purchase_order_detail,name="purchase_order_detail"),
 path("acquisitions/<int:pk>/lines/add/",views.purchase_order_line_add,name="purchase_order_line_add"),
 path("acquisitions/<int:pk>/lines/<int:line_pk>/remove/",views.purchase_order_line_remove,name="purchase_order_line_remove"),
 path("acquisitions/<int:pk>/cancel/",views.purchase_order_cancel,name="purchase_order_cancel"),
 path("acquisitions/<int:pk>/order/",views.purchase_order_mark_ordered,name="purchase_order_mark_ordered"),
 path("acquisitions/<int:pk>/receive/",views.purchase_order_receive,name="purchase_order_receive"),
]
