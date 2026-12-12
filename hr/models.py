from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from schools.models import Campus, School, SchoolUser


class Department(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_departments")
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name="hr_departments")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("school", "code"), name="hr_unique_department_code"),
            models.CheckConstraint(condition=~Q(parent=models.F("id")), name="hr_department_not_own_parent"),
        ]

    def clean(self):
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.parent_id:
            if self.parent.school_id != self.school_id:
                raise ValidationError({"parent": "Parent department must belong to this school."})
            if self.parent_id == self.pk:
                raise ValidationError({"parent": "A department cannot be its own parent."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class JobPosition(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_positions")
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name="hr_positions")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="positions")
    code = models.CharField(max_length=24)
    title = models.CharField(max_length=140)
    grade = models.CharField(max_length=40, blank=True)
    description = models.TextField(blank=True)
    approved_headcount = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("department__name", "title")
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="hr_unique_position_code")]

    def clean(self):
        if self.department_id and self.department.school_id != self.school_id:
            raise ValidationError({"department": "Department must belong to this school."})
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to this school."})
        if self.department_id and self.campus_id and self.department.campus_id not in (None, self.campus_id):
            raise ValidationError({"department": "Department is assigned to a different campus."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} ({self.code})"


class Employee(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("on_leave", "On leave"),
        ("suspended", "Suspended"),
        ("terminated", "Terminated"),
        ("resigned", "Resigned"),
        ("retired", "Retired"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="employees")
    school_user = models.OneToOneField(SchoolUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="employee_record")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="hr_employee_records")
    employee_number = models.CharField(max_length=40)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    preferred_name = models.CharField(max_length=100, blank=True)
    work_email = models.EmailField(blank=True)
    personal_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    hire_date = models.DateField()
    termination_date = models.DateField(null=True, blank=True)
    primary_campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name="primary_hr_employees")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.PROTECT, related_name="employees")
    position = models.ForeignKey(JobPosition, null=True, blank=True, on_delete=models.PROTECT, related_name="employees")
    reports_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="direct_reports")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active", db_index=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_hr_employees")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("last_name", "first_name")
        constraints = [
            models.UniqueConstraint(fields=("school", "employee_number"), name="hr_unique_employee_number"),
            models.CheckConstraint(
                condition=Q(termination_date__isnull=True) | Q(termination_date__gte=models.F("hire_date")),
                name="hr_termination_after_hire",
            ),
        ]
        indexes = [models.Index(fields=("school", "status", "last_name"), name="hr_employee_directory_idx")]

    def clean(self):
        if self.school_user_id:
            if self.school_user.school_id != self.school_id:
                raise ValidationError({"school_user": "Staff account must belong to this school."})
            if self.user_id and self.school_user.user_id != self.user_id:
                raise ValidationError({"user": "Linked user must match the selected school membership."})
            if not self.user_id:
                self.user_id = self.school_user.user_id
        if self.primary_campus_id and self.primary_campus.school_id != self.school_id:
            raise ValidationError({"primary_campus": "Campus must belong to this school."})
        if self.department_id and self.department.school_id != self.school_id:
            raise ValidationError({"department": "Department must belong to this school."})
        if self.position_id and self.position.school_id != self.school_id:
            raise ValidationError({"position": "Position must belong to this school."})
        if self.position_id and self.department_id and self.position.department_id != self.department_id:
            raise ValidationError({"position": "Position must belong to the employee's department."})
        if self.reports_to_id:
            if self.reports_to.school_id != self.school_id:
                raise ValidationError({"reports_to": "Reporting manager must belong to this school."})
            if self.reports_to_id == self.pk:
                raise ValidationError({"reports_to": "An employee cannot report to themselves."})
        if self.termination_date and self.hire_date and self.termination_date < self.hire_date:
            raise ValidationError({"termination_date": "Termination date cannot be before hire date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.preferred_name or f"{self.first_name} {self.last_name}"

    def __str__(self):
        return f"{self.employee_number} · {self.first_name} {self.last_name}"


class EmployeeCampusAssignment(models.Model):
    ASSIGNMENT_TYPES = [
        ("primary", "Primary"),
        ("secondary", "Secondary"),
        ("temporary", "Temporary"),
    ]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="campus_assignments")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="employee_assignments")
    assignment_type = models.CharField(max_length=12, choices=ASSIGNMENT_TYPES, default="primary")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "campus__name")
        constraints = [
            models.UniqueConstraint(fields=("employee", "campus", "start_date"), name="hr_unique_employee_campus_start"),
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")), name="hr_campus_assignment_valid_dates"),
        ]

    def clean(self):
        if self.employee_id and self.campus_id and self.employee.school_id != self.campus.school_id:
            raise ValidationError("Employee and campus must belong to the same school.")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Assignment end date cannot be before its start date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class EmploymentContract(models.Model):
    CONTRACT_TYPES = [
        ("permanent", "Permanent"),
        ("fixed_term", "Fixed term"),
        ("temporary", "Temporary"),
        ("probation", "Probationary"),
        ("casual", "Casual"),
        ("part_time", "Part time"),
    ]
    STATUSES = [("draft", "Draft"), ("active", "Active"), ("ended", "Ended"), ("terminated", "Terminated")]
    PAY_FREQUENCIES = [
        ("monthly", "Monthly"), ("fortnightly", "Fortnightly"),
        ("weekly", "Weekly"), ("daily", "Daily"), ("hourly", "Hourly"),
    ]
    CURRENCIES = [("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")]

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="contracts")
    contract_number = models.CharField(max_length=50)
    contract_type = models.CharField(max_length=16, choices=CONTRACT_TYPES, default="permanent")
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    probation_end_date = models.DateField(null=True, blank=True)
    pay_frequency = models.CharField(max_length=12, choices=PAY_FREQUENCIES, default="monthly")
    base_salary = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="USD")
    nec_classification = models.CharField(max_length=80, blank=True, help_text="Applicable education-sector NEC employer classification.")
    nec_grade = models.CharField(max_length=24, blank=True)
    signed_on = models.DateField(null=True, blank=True)
    document = models.FileField(upload_to="hr/contracts/", blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_employment_contracts")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-start_date", "-id")
        constraints = [
            models.UniqueConstraint(fields=("employee", "contract_number"), name="hr_unique_contract_number"),
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")), name="hr_contract_valid_dates"),
            models.CheckConstraint(condition=Q(probation_end_date__isnull=True) | Q(probation_end_date__gte=models.F("start_date")), name="hr_probation_valid_dates"),
        ]

    @property
    def school_id(self):
        return self.employee.school_id

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Contract end date cannot be before its start date."})
        if self.probation_end_date and self.probation_end_date < self.start_date:
            raise ValidationError({"probation_end_date": "Probation end date cannot be before contract start."})
        if self.base_salary is not None and self.base_salary < 0:
            raise ValidationError({"base_salary": "Base salary cannot be negative."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.contract_number} · {self.employee}"
