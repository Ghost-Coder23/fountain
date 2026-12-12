from django.contrib import admin

from .models import Department, Employee, EmployeeCampusAssignment, EmploymentContract, JobPosition


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "school", "campus", "is_active")
    list_filter = ("school", "campus", "is_active")
    search_fields = ("code", "name", "school__name")


@admin.register(JobPosition)
class JobPositionAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "department", "grade", "approved_headcount", "is_active")
    list_filter = ("school", "department", "campus", "is_active")
    search_fields = ("code", "title", "department__name")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("employee_number", "first_name", "last_name", "school", "primary_campus", "department", "position", "status")
    list_filter = ("school", "primary_campus", "department", "status")
    search_fields = ("employee_number", "first_name", "last_name", "work_email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(EmployeeCampusAssignment)
class EmployeeCampusAssignmentAdmin(admin.ModelAdmin):
    list_display = ("employee", "campus", "assignment_type", "start_date", "end_date", "is_active")
    list_filter = ("campus", "assignment_type", "is_active")
    search_fields = ("employee__employee_number", "employee__first_name", "employee__last_name")


@admin.register(EmploymentContract)
class EmploymentContractAdmin(admin.ModelAdmin):
    list_display = ("contract_number", "employee", "contract_type", "status", "start_date", "end_date", "base_salary", "currency")
    list_filter = ("status", "contract_type", "currency", "employee__school")
    search_fields = ("contract_number", "employee__employee_number", "employee__first_name", "employee__last_name")
    readonly_fields = ("created_at", "updated_at")
