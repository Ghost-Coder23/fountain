from django.urls import path

from . import views

app_name = "hr"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("employees/", views.employee_list, name="employee_list"),
    path("employees/add/", views.employee_create, name="employee_create"),
    path("employees/<int:pk>/edit/", views.employee_edit, name="employee_edit"),
    path("employees/<int:pk>/payroll-profile/", views.employee_payroll_profile, name="employee_payroll_profile"),
    path("departments/", views.department_list, name="department_list"),
    path("departments/add/", views.department_create, name="department_create"),
    path("positions/", views.position_list, name="position_list"),
    path("positions/add/", views.position_create, name="position_create"),
    path("contracts/", views.contract_list, name="contract_list"),
    path("contracts/add/", views.contract_create, name="contract_create"),
    path("leave/", views.leave_list, name="leave_list"),
    path("leave/add/", views.leave_create, name="leave_create"),
    path("leave/<int:pk>/review/", views.leave_review, name="leave_review"),
    path("staff-attendance/", views.staff_attendance_list, name="staff_attendance_list"),
    path("staff-attendance/add/", views.staff_attendance_create, name="staff_attendance_create"),
    path("overtime/", views.overtime_list, name="overtime_list"),
    path("overtime/add/", views.overtime_create, name="overtime_create"),
    path("overtime/<int:pk>/review/", views.overtime_review, name="overtime_review"),
    path("payroll/periods/", views.payroll_period_list, name="payroll_period_list"),
    path("payroll/periods/add/", views.payroll_period_create, name="payroll_period_create"),
    path("payroll/runs/", views.payroll_run_list, name="payroll_run_list"),
    path("payroll/runs/<int:pk>/", views.payroll_run_detail, name="payroll_run_detail"),
    path("payroll/runs/add/", views.payroll_run_create, name="payroll_run_create"),
    path("payroll/runs/<int:pk>/calculate/", views.payroll_run_calculate, name="payroll_run_calculate"),
    path("payroll/runs/<int:pk>/review/", views.payroll_run_review, name="payroll_run_review"),
    path("payroll/runs/<int:pk>/approve/", views.payroll_run_approve, name="payroll_run_approve"),
    path("payroll/slips/<int:pk>/", views.payroll_slip_detail, name="payroll_slip_detail"),
    path("payroll/statutory-rules/", views.statutory_rule_list, name="statutory_rule_list"),
    path("payroll/statutory-rules/add/", views.statutory_rule_create, name="statutory_rule_create"),
    path("payroll/statutory-rules/<int:pk>/items/add/", views.statutory_rule_item_create, name="statutory_rule_item_create"),
    path("payroll/statutory-rules/<int:pk>/approve/", views.statutory_rule_approve, name="statutory_rule_approve"),
    path("payroll/exchange-rates/", views.payroll_exchange_rate_list, name="exchange_rate_list"),
    path("payroll/exchange-rates/add/", views.exchange_rate_create, name="exchange_rate_create"),
    path("payroll/exchange-rates/<int:pk>/approve/", views.exchange_rate_approve, name="exchange_rate_approve"),
]
