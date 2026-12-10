from django.urls import path
from . import views
app_name="canteen"
urlpatterns=[
 path("",views.dashboard,name="dashboard"),
 path("menu/",views.menu,name="menu"),
 path("menu/add/",views.menu_add,name="menu_add"),
 path("menu/<int:pk>/edit/",views.menu_edit,name="menu_edit"),
 path("sales/",views.sales,name="sales"),
 path("sales/add/",views.sale_add,name="sale_add"),
]

urlpatterns += [
 path("sales/<int:pk>/refund/",views.sale_refund,name="sale_refund"),
 path("accounts/",views.meal_accounts,name="meal_accounts"),
 path("accounts/top-up/",views.meal_account_top_up,name="meal_account_top_up"),
 path("accounts/<int:pk>/",views.meal_account_detail,name="meal_account_detail"),
]
