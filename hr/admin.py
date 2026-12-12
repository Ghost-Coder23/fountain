from django.contrib import admin

from .models import (Department, Employee, EmployeeCampusAssignment, EmployeePayItem, EmploymentContract, JobPosition, PayrollExchangeRate, SalaryComponent, SalaryStructure, SalaryStructureLine, StatutoryRuleItem, StatutoryRuleSet)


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


@admin.register(SalaryComponent)
class SalaryComponentAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "category", "school", "taxable", "pensionable", "active")
    list_filter = ("school", "category", "taxable", "pensionable", "active")
    search_fields = ("code", "name")


class SalaryStructureLineInline(admin.TabularInline):
    model = SalaryStructureLine
    extra = 0


@admin.register(SalaryStructure)
class SalaryStructureAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "school", "pay_frequency", "active")
    list_filter = ("school", "pay_frequency", "active")
    search_fields = ("code", "name")
    inlines = (SalaryStructureLineInline,)


@admin.register(SalaryStructureLine)
class SalaryStructureLineAdmin(admin.ModelAdmin):
    list_display = ("structure", "component", "sequence", "amount_type", "amount", "currency", "effective_from", "effective_to", "active")
    list_filter = ("currency", "amount_type", "active")
    search_fields = ("structure__name", "component__name")


@admin.register(EmployeePayItem)
class EmployeePayItemAdmin(admin.ModelAdmin):
    list_display = ("employee", "component", "amount", "currency", "start_date", "end_date", "is_recurring", "active")
    list_filter = ("currency", "is_recurring", "active")
    search_fields = ("employee__employee_number", "employee__first_name", "employee__last_name", "component__name")


class StatutoryRuleItemInline(admin.TabularInline):
    model = StatutoryRuleItem
    extra = 0


@admin.register(StatutoryRuleSet)
class StatutoryRuleSetAdmin(admin.ModelAdmin):
    list_display = ("authority", "code", "name", "version", "currency_scope", "effective_from", "effective_to", "status")
    list_filter = ("school", "authority", "currency_scope", "status")
    search_fields = ("code", "name", "source_title", "source_reference")
    inlines = (StatutoryRuleItemInline,)


@admin.register(PayrollExchangeRate)
class PayrollExchangeRateAdmin(admin.ModelAdmin):
    list_display = ("school", "base_currency", "quote_currency", "effective_date", "rate", "source", "status")
    list_filter = ("school", "base_currency", "quote_currency", "status")
