from django.urls import path

from . import views

app_name = "hr"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("employees/", views.employee_list, name="employee_list"),
    path("employees/add/", views.employee_create, name="employee_create"),
    path("employees/<int:pk>/edit/", views.employee_edit, name="employee_edit"),
    path("departments/", views.department_list, name="department_list"),
    path("departments/add/", views.department_create, name="department_create"),
    path("positions/", views.position_list, name="position_list"),
    path("positions/add/", views.position_create, name="position_create"),
    path("contracts/", views.contract_list, name="contract_list"),
    path("contracts/add/", views.contract_create, name="contract_create"),
    path("leave/", views.leave_list, name="leave_list"),
    path("staff-attendance/", views.staff_attendance_list, name="staff_attendance_list"),
    path("overtime/", views.overtime_list, name="overtime_list"),
    path("payroll/periods/", views.payroll_period_list, name="payroll_period_list"),
    path("payroll/runs/", views.payroll_run_list, name="payroll_run_list"),
]
