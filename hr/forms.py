from decimal import Decimal

from django import forms

from schools.models import SchoolUser
from finance.models import Account, Journal

from .models import Department, Employee, EmploymentContract, JobPosition, SalaryStructure, SalaryStructureLine, LeaveBalanceEntry, LeaveRequest, LeaveType, StaffAttendance, OvertimeRequest, PayrollPeriod, PayrollRun, EmployeePayrollProfile, StatutoryRuleSet, StatutoryRuleItem, PayrollExchangeRate, PayrollAccountingMapping, EmployeeLoan, PayrollWorkCalendarDay, SalaryAdjustmentRequest, SalaryComponent


def _preserve_legacy_currency_choices(form, field_names=("currency", "base_currency", "quote_currency")):
    """Keep historical currency codes editable without offering them for new records."""
    if not form.instance.pk:
        return
    for field_name in field_names:
        field = form.fields.get(field_name)
        value = getattr(form.instance, field_name, None)
        if field is None or not value:
            continue
        existing_values = {choice[0] for choice in field.choices}
        if value not in existing_values:
            field.choices = list(field.choices) + [(value, value)]


class SchoolRecordForm(forms.ModelForm):
    """Form for a school-owned record.

    The school comes from the session, not from the form, so it is set before
    validation: the models compare related records with it and need it for
    their "unique per school" rules.
    """

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.school = school
        _preserve_legacy_currency_choices(self)

    def _get_validation_exclusions(self):
        return super()._get_validation_exclusions() - {"school"}


class DepartmentForm(SchoolRecordForm):
    class Meta:
        model = Department
        fields = ("code", "name", "campus", "parent", "description", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["parent"].queryset = Department.objects.filter(school=school).exclude(pk=self.instance.pk).order_by("name")


class JobPositionForm(SchoolRecordForm):
    class Meta:
        model = JobPosition
        fields = ("code", "title", "department", "campus", "grade", "approved_headcount", "description", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["department"].queryset = Department.objects.filter(school=school, is_active=True)


class EmployeeForm(SchoolRecordForm):
    class Meta:
        model = Employee
        fields = (
            "school_user", "employee_number", "first_name", "last_name", "preferred_name",
            "work_email", "personal_email", "phone", "date_of_birth", "hire_date",
            "primary_campus", "department", "position", "reports_to", "status", "termination_date", "notes",
        )
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "hire_date": forms.DateInput(attrs={"type": "date"}),
            "termination_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        self.fields["school_user"].queryset = SchoolUser.objects.filter(school=school, is_active=True).select_related("user").order_by("user__last_name", "user__first_name")
        self.fields["primary_campus"].queryset = campuses
        self.fields["department"].queryset = Department.objects.filter(school=school, is_active=True)
        self.fields["position"].queryset = JobPosition.objects.filter(school=school, is_active=True)
        self.fields["reports_to"].queryset = Employee.objects.filter(school=school, status="active").exclude(pk=self.instance.pk)

    def clean(self):
        cleaned = super().clean()
        if "school_user" in self.changed_data:
            # The login follows the selected staff account.
            self.instance.user = None
        return cleaned


class EmploymentContractForm(forms.ModelForm):
    class Meta:
        model = EmploymentContract
        fields = (
            "employee", "contract_number", "contract_type", "status", "start_date",
            "end_date", "probation_end_date", "pay_frequency", "base_salary",
            "currency", "salary_structure", "nec_classification", "nec_grade", "signed_on", "document", "notes",
        )
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "probation_end_date": forms.DateInput(attrs={"type": "date"}),
            "signed_on": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, school, employees, **kwargs):
        super().__init__(*args, **kwargs)
        _preserve_legacy_currency_choices(self)
        self.fields["employee"].queryset = employees
        if self.instance.pk:
            self.fields["employee"].disabled = True
        self.fields["salary_structure"].queryset = SalaryStructure.objects.filter(school=school, active=True).order_by("name")
        self.fields["salary_structure"].help_text = "Required before payroll can be calculated. Add structures under HR & Payroll > Salary structures."
        self.fields["status"].help_text = "Only active contracts are paid."



class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ("employee", "leave_type", "start_date", "end_date", "requested_days", "reason")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, employees, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = employees
        self.fields["leave_type"].queryset = LeaveType.objects.filter(school=school, active=True).order_by("name")


class OwnLeaveRequestForm(LeaveRequestForm):
    """Leave form for staff applying for themselves."""

    class Meta(LeaveRequestForm.Meta):
        fields = ("leave_type", "start_date", "end_date", "requested_days", "reason")

    def __init__(self, *args, employee, **kwargs):
        forms.ModelForm.__init__(self, *args, **kwargs)
        self.instance.employee = employee
        self.fields["leave_type"].queryset = LeaveType.objects.filter(
            school_id=employee.school_id, active=True,
        ).order_by("name")


class LeaveTypeForm(SchoolRecordForm):
    class Meta:
        model = LeaveType
        fields = ("code", "name", "paid", "requires_document", "annual_entitlement_days", "active")


class LeaveBalanceEntryForm(forms.ModelForm):
    class Meta:
        model = LeaveBalanceEntry
        fields = ("employee", "leave_type", "entry_type", "entry_date", "days", "note")
        widgets = {"entry_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, employees, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = employees
        self.fields["leave_type"].queryset = LeaveType.objects.filter(school=school, active=True).order_by("name")
        # "Taken" and "reversal" entries are written by leave approval and cancellation.
        self.fields["entry_type"].choices = [
            choice for choice in LeaveBalanceEntry._meta.get_field("entry_type").choices
            if choice[0] in ("opening", "accrual", "adjustment")
        ]
        self.fields["days"].help_text = "Days to add. Use a negative number only for an adjustment that removes days."


class SalaryComponentForm(SchoolRecordForm):
    class Meta:
        model = SalaryComponent
        fields = ("code", "name", "category", "taxable", "pensionable", "description", "active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class SalaryStructureForm(SchoolRecordForm):
    class Meta:
        model = SalaryStructure
        fields = ("code", "name", "pay_frequency", "description", "active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class SalaryStructureLineForm(forms.ModelForm):
    class Meta:
        model = SalaryStructureLine
        fields = ("component", "amount_type", "amount", "currency", "effective_from", "effective_to", "sequence", "active")
        widgets = {
            "effective_from": forms.DateInput(attrs={"type": "date"}),
            "effective_to": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, structure, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.structure = structure
        _preserve_legacy_currency_choices(self)
        self.fields["component"].queryset = SalaryComponent.objects.filter(
            school_id=structure.school_id, active=True,
        ).order_by("name")
        self.fields["amount"].help_text = "Money amount, or the percentage of basic salary."


class StaffAttendanceForm(forms.ModelForm):
    class Meta:
        model = StaffAttendance
        fields = ("employee", "campus", "attendance_date", "status", "check_in", "check_out", "hours_worked", "notes")
        widgets = {
            "attendance_date": forms.DateInput(attrs={"type": "date"}),
            "check_in": forms.TimeInput(attrs={"type": "time"}),
            "check_out": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, employees, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = employees
        self.fields["campus"].queryset = campuses
        self.fields["hours_worked"].required = False
        self.fields["hours_worked"].help_text = "Leave at 0 to use the check-in and check-out times."

    def clean(self):
        cleaned = super().clean()
        hours = cleaned.get("hours_worked") or Decimal("0.00")
        start, end = cleaned.get("check_in"), cleaned.get("check_out")
        if cleaned.get("status") in ("present", "late", "remote") and not hours:
            if start and end and end > start:
                minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
                hours = (Decimal(minutes) / Decimal("60")).quantize(Decimal("0.01"))
            else:
                # A worked day without hours would silently be left out of payroll.
                self.add_error("hours_worked", "Enter the hours worked, or both check-in and check-out times.")
        cleaned["hours_worked"] = hours
        return cleaned


class OvertimeRequestForm(forms.ModelForm):
    class Meta:
        model = OvertimeRequest
        fields = ("employee", "work_date", "overtime_type", "hours", "reason")
        widgets = {
            "work_date": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, employees, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = employees


class PayrollPeriodForm(SchoolRecordForm):
    class Meta:
        model = PayrollPeriod
        fields = ("name", "start_date", "end_date", "payment_date", "scheduled_working_days", "standard_hours_per_day")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "payment_date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_working_days": forms.NumberInput(attrs={"min": "1", "step": "1"}),
            "standard_hours_per_day": forms.NumberInput(attrs={"min": "0.01", "step": "0.25"}),
        }


class PayrollRunForm(SchoolRecordForm):
    class Meta:
        model = PayrollRun
        fields = ("period", "run_number", "notes")
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        self.fields["period"].queryset = PayrollPeriod.objects.filter(school=school, status__in=("open", "processing")).order_by("-start_date")



class EmployeePayrollProfileForm(forms.ModelForm):
    tax_credit_codes = forms.CharField(
        required=False,
        help_text="Comma-separated codes of approved tax credits the employee is eligible to claim.",
    )

    class Meta:
        model = EmployeePayrollProfile
        fields = (
            "tax_identifier", "nssa_number", "apwcs_category", "union_name",
            "union_member", "union_stop_order_authorised", "tax_credit_codes", "bank_name",
            "bank_branch", "account_name", "masked_account_reference",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.initial["tax_credit_codes"] = ", ".join(self.instance.tax_credit_codes or [])

    def clean_tax_credit_codes(self):
        raw = self.cleaned_data.get("tax_credit_codes", "")
        return sorted({code.strip() for code in raw.split(",") if code.strip()})


class StatutoryRuleSetForm(SchoolRecordForm):
    class Meta:
        model = StatutoryRuleSet
        fields = (
            "authority", "code", "name", "version", "currency_scope",
            "effective_from", "effective_to", "source_title",
            "source_reference", "source_url", "publication_date",
            "remittance_frequency", "remittance_due_day", "remittance_month_offset",
        )
        widgets = {
            "effective_from": forms.DateInput(attrs={"type": "date"}),
            "effective_to": forms.DateInput(attrs={"type": "date"}),
            "publication_date": forms.DateInput(attrs={"type": "date"}),
        }


class StatutoryRuleItemForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _preserve_legacy_currency_choices(self)

    class Meta:
        model = StatutoryRuleItem
        fields = (
            "code", "label", "rule_type", "currency", "threshold_from",
            "threshold_to", "rate_percent", "employee_rate_percent",
            "employer_rate_percent", "fixed_amount", "ceiling_amount",
            "institution_classification", "grade", "sequence", "taxable", "pensionable", "notes",
        )
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}


class PayrollExchangeRateForm(SchoolRecordForm):
    class Meta:
        model = PayrollExchangeRate
        fields = (
            "base_currency", "quote_currency", "effective_date", "rate",
            "source", "source_url",
        )
        widgets = {"effective_date": forms.DateInput(attrs={"type": "date"})}



class PayrollAccountingMappingForm(SchoolRecordForm):
    class Meta:
        model = PayrollAccountingMapping
        fields = (
            "journal", "salary_expense_account",
            "employer_contribution_expense_account",
            "payroll_payable_account", "statutory_payable_account",
            "other_deduction_payable_account",
        )

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, school=school, **kwargs)
        self.fields["journal"].queryset = Journal.objects.filter(school=school, is_active=True)
        self.fields["salary_expense_account"].queryset = Account.objects.filter(
            school=school, is_active=True, account_type="expense",
        )
        self.fields["employer_contribution_expense_account"].queryset = Account.objects.filter(
            school=school, is_active=True, account_type="expense",
        )
        self.fields["payroll_payable_account"].queryset = Account.objects.filter(
            school=school, is_active=True, account_type="liability",
        )
        self.fields["statutory_payable_account"].queryset = Account.objects.filter(
            school=school, is_active=True, account_type="liability",
        )
        self.fields["other_deduction_payable_account"].queryset = Account.objects.filter(
            school=school, is_active=True, account_type="liability",
        )
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-select"})



class EmployeeLoanForm(forms.ModelForm):
    class Meta:
        model = EmployeeLoan
        fields = (
            "employee", "reference", "description", "principal_amount",
            "installment_amount", "currency", "start_date", "end_date",
        )
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, employees, **kwargs):
        super().__init__(*args, **kwargs)
        _preserve_legacy_currency_choices(self)
        self.fields["employee"].queryset = employees



class PayrollWorkCalendarDayForm(forms.ModelForm):
    class Meta:
        model = PayrollWorkCalendarDay
        fields = ("calendar_date", "day_type", "standard_hours", "description")
        widgets = {
            "calendar_date": forms.DateInput(attrs={"type": "date"}),
            "standard_hours": forms.NumberInput(attrs={"min": "0.01", "step": "0.25"}),
        }


class PayrollCalendarImportForm(forms.Form):
    file = forms.FileField(
        help_text="CSV columns: date (YYYY-MM-DD), day_type (working/weekend/holiday/closure), standard_hours (optional), description (optional).",
    )



class SalaryAdjustmentRequestForm(forms.ModelForm):
    class Meta:
        model = SalaryAdjustmentRequest
        fields = ("employee", "component", "amount", "currency", "effective_from",
                  "effective_to", "is_recurring", "reason")
        widgets = {
            "effective_from": forms.DateInput(attrs={"type": "date"}),
            "effective_to": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, employees, school, **kwargs):
        super().__init__(*args, **kwargs)
        _preserve_legacy_currency_choices(self)
        self.fields["employee"].queryset = employees
        self.fields["component"].queryset = SalaryComponent.objects.filter(school=school, active=True).order_by("name")
