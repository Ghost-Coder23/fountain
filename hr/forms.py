from django import forms

from academics.models import Student
from schools.models import Campus, SchoolUser

from .models import Department, Employee, EmploymentContract, JobPosition, SalaryStructure


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ("code", "name", "campus", "parent", "description", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["parent"].queryset = Department.objects.filter(school=school).order_by("name")


class JobPositionForm(forms.ModelForm):
    class Meta:
        model = JobPosition
        fields = ("code", "title", "department", "campus", "grade", "approved_headcount", "description", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["department"].queryset = Department.objects.filter(school=school, is_active=True)


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = (
            "school_user", "employee_number", "first_name", "last_name", "preferred_name",
            "work_email", "personal_email", "phone", "date_of_birth", "hire_date",
            "primary_campus", "department", "position", "reports_to", "status", "notes",
        )
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "hire_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["school_user"].queryset = SchoolUser.objects.filter(school=school, is_active=True).select_related("user").order_by("user__last_name", "user__first_name")
        self.fields["primary_campus"].queryset = campuses
        self.fields["department"].queryset = Department.objects.filter(school=school, is_active=True)
        self.fields["position"].queryset = JobPosition.objects.filter(school=school, is_active=True)
        self.fields["reports_to"].queryset = Employee.objects.filter(school=school, status="active").exclude(pk=self.instance.pk)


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
        self.fields["employee"].queryset = employees
        self.fields["salary_structure"].queryset = SalaryStructure.objects.filter(school=school, active=True).order_by("name")
