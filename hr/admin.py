from django.contrib import admin

from .models import (Department, Employee, EmployeeCampusAssignment, EmployeePayItem, EmploymentContract, JobPosition, PayrollExchangeRate, SalaryComponent, SalaryStructure, SalaryStructureLine, StatutoryRuleItem, StatutoryRuleSet, EmployeePayrollProfile, LeaveType, LeaveRequest, LeaveBalanceEntry, PayrollPeriod, PayrollRun, PayrollLine, PayrollSlip, PayrollAccountingMapping, EmployeeLoan, EmployeeLoanRepayment, PayrollWorkCalendarDay, PayrollPaymentBatch, PayrollPayment, StaffAttendance, OvertimeRequest, WorkEntry)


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


@admin.register(EmployeePayrollProfile)
class EmployeePayrollProfileAdmin(admin.ModelAdmin):
    list_display = ("employee", "nssa_number", "union_member", "bank_name")
    search_fields = ("employee__employee_number", "employee__first_name", "employee__last_name", "nssa_number")
    readonly_fields = ("updated_at",)


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ("school", "code", "name", "paid", "annual_entitlement_days", "active")
    list_filter = ("school", "paid", "active")


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "start_date", "end_date", "requested_days", "status")
    list_filter = ("status", "leave_type", "employee__school")
    readonly_fields = ("submitted_at",)


@admin.register(LeaveBalanceEntry)
class LeaveBalanceEntryAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "entry_date", "days", "entry_type", "reference")
    list_filter = ("entry_type", "leave_type", "employee__school")
    readonly_fields = ("employee", "leave_type", "entry_date", "days", "entry_type", "reference", "note", "created_by", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PayrollPeriod)
class PayrollPeriodAdmin(admin.ModelAdmin):
    list_display = ("school", "name", "start_date", "end_date", "payment_date", "status")
    list_filter = ("school", "status")


@admin.register(PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    list_display = ("run_number", "school", "period", "status", "calculated_at", "approved_at")
    list_filter = ("school", "status")
    readonly_fields = ("calculated_at", "reviewed_at", "approved_at", "posted_at")


@admin.register(PayrollLine)
class PayrollLineAdmin(admin.ModelAdmin):
    list_display = ("run", "employee", "component_code", "category", "amount", "currency")
    list_filter = ("category", "currency", "run__school")
    readonly_fields = ("created_at",)


@admin.register(PayrollPaymentBatch)
class PayrollPaymentBatchAdmin(admin.ModelAdmin):
    list_display = ("run", "currency", "payment_method", "status", "created_at")
    list_filter = ("currency", "status", "payment_method")


@admin.register(PayrollPayment)
class PayrollPaymentAdmin(admin.ModelAdmin):
    list_display = ("batch", "employee", "amount", "currency", "status", "payment_reference")
    list_filter = ("currency", "status")


@admin.register(StaffAttendance)
class StaffAttendanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "attendance_date", "campus", "status", "hours_worked")
    list_filter = ("status", "campus", "employee__school")
    date_hierarchy = "attendance_date"


@admin.register(OvertimeRequest)
class OvertimeRequestAdmin(admin.ModelAdmin):
    list_display = ("employee", "work_date", "hours", "status", "reviewed_by")
    list_filter = ("status", "employee__school")


@admin.register(WorkEntry)
class WorkEntryAdmin(admin.ModelAdmin):
    list_display = ("employee", "work_date", "source", "regular_hours", "overtime_hours", "paid_days", "approved")
    list_filter = ("source", "approved", "employee__school")



@admin.register(PayrollSlip)
class PayrollSlipAdmin(admin.ModelAdmin):
    list_display = ("employee", "run", "generated_at")
    list_filter = ("run__school", "run__period")
    search_fields = ("employee__employee_number", "employee__first_name", "employee__last_name")
    readonly_fields = ("run", "employee", "lines_snapshot", "totals_snapshot", "generated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



@admin.register(PayrollAccountingMapping)
class PayrollAccountingMappingAdmin(admin.ModelAdmin):
    list_display = ("school", "journal", "salary_expense_account", "payroll_payable_account", "statutory_payable_account")
    readonly_fields = ("updated_at",)



@admin.register(EmployeeLoan)
class EmployeeLoanAdmin(admin.ModelAdmin):
    list_display = ("reference", "employee", "principal_amount", "installment_amount", "currency", "status", "approved_by")
    list_filter = ("status", "currency", "employee__school")
    search_fields = ("reference", "employee__employee_number", "employee__first_name", "employee__last_name")
    readonly_fields = ("approved_at", "approved_by", "created_at")


@admin.register(EmployeeLoanRepayment)
class EmployeeLoanRepaymentAdmin(admin.ModelAdmin):
    list_display = ("loan", "payroll_run", "amount", "currency", "created_at")
    list_filter = ("currency", "payroll_run__school")
    readonly_fields = ("loan", "payroll_run", "amount", "currency", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



@admin.register(PayrollWorkCalendarDay)
class PayrollWorkCalendarDayAdmin(admin.ModelAdmin):
    list_display = ("school", "calendar_date", "day_type", "standard_hours", "description")
    list_filter = ("school", "day_type")
    date_hierarchy = "calendar_date"
    search_fields = ("description",)
