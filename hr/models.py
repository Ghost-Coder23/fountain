from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q, Sum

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
    salary_structure = models.ForeignKey("SalaryStructure", null=True, blank=True, on_delete=models.PROTECT, related_name="contracts")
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
        if self.probation_end_date and self.start_date and self.probation_end_date < self.start_date:
            raise ValidationError({"probation_end_date": "Probation end date cannot be before contract start."})
        if self.base_salary is not None and self.base_salary < 0:
            raise ValidationError({"base_salary": "Base salary cannot be negative."})
        if self.employee_id and self.salary_structure_id and self.salary_structure.school_id != self.employee.school_id:
            raise ValidationError({"salary_structure": "Salary structure must belong to the employee school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.contract_number} · {self.employee}"


class SalaryComponent(models.Model):
    """Reusable, school-owned earning, deduction or employer-cost definition."""
    CATEGORIES = [("earning", "Earning"), ("deduction", "Employee deduction"), ("employer", "Employer contribution")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_salary_components")
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=12, choices=CATEGORIES)
    taxable = models.BooleanField(default=True)
    pensionable = models.BooleanField(default=False)
    recurring_default = models.BooleanField(default=True)
    active = models.BooleanField(default=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("category", "name")
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="hr_unique_salary_component_code")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class SalaryStructure(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_salary_structures")
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=120)
    pay_frequency = models.CharField(max_length=12, choices=EmploymentContract.PAY_FREQUENCIES, default="monthly")
    description = models.TextField(blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="hr_unique_salary_structure_code")]

    def __str__(self):
        return self.name


class SalaryStructureLine(models.Model):
    AMOUNT_TYPES = [("fixed", "Fixed amount"), ("percent_basic", "Percentage of basic salary")]
    structure = models.ForeignKey(SalaryStructure, on_delete=models.CASCADE, related_name="lines")
    component = models.ForeignKey(SalaryComponent, on_delete=models.PROTECT, related_name="structure_lines")
    sequence = models.PositiveSmallIntegerField(default=10)
    amount_type = models.CharField(max_length=16, choices=AMOUNT_TYPES, default="fixed")
    amount = models.DecimalField(max_digits=16, decimal_places=4, default=Decimal("0.0000"), validators=[MinValueValidator(Decimal("0"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES, default="USD")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("sequence", "id")
        constraints = [models.UniqueConstraint(fields=("structure", "component", "effective_from"), name="hr_unique_structure_component_date")]

    def clean(self):
        if self.structure_id and self.component_id and self.structure.school_id != self.component.school_id:
            raise ValidationError("Salary structure and component must belong to the same school.")
        if self.effective_to and self.effective_from and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "End date cannot be before start date."})
        if self.active and self.structure_id and self.component_id and self.effective_from:
            overlap = SalaryStructureLine.objects.filter(
                structure_id=self.structure_id, component_id=self.component_id, active=True,
                effective_from__lte=self.effective_to or date.max,
            ).exclude(pk=self.pk).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from))
            if overlap.exists():
                raise ValidationError("Active dates for the same salary component in a structure cannot overlap.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.component} · {self.get_amount_type_display()}"


class EmployeePayItem(models.Model):
    """Employee-specific recurring or one-off amount; never executable code."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="pay_items")
    component = models.ForeignKey(SalaryComponent, on_delete=models.PROTECT, related_name="employee_items")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_recurring = models.BooleanField(default=True)
    active = models.BooleanField(default=True)
    reference = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_hr_pay_items")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "component__name")
        indexes = [models.Index(fields=("employee", "active", "start_date"), name="hr_employee_pay_item_idx")]

    def clean(self):
        if self.employee_id and self.component_id and self.employee.school_id != self.component.school_id:
            raise ValidationError("Employee and salary component must belong to the same school.")
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before start date."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class SalaryAdjustmentRequest(models.Model):
    """Maker-checker request for an employee-specific payroll amount.

    Approved requests create a linked EmployeePayItem. Requests are retained as
    an immutable audit record; corrections require a new request.
    """
    STATUSES = [
        ("pending", "Pending approval"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
        ("cancelled", "Cancelled"),
    ]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="salary_adjustment_requests")
    component = models.ForeignKey(SalaryComponent, on_delete=models.PROTECT, related_name="adjustment_requests")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_recurring = models.BooleanField(default=True)
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=STATUSES, default="pending", db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_salary_adjustments")
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="decided_salary_adjustments")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    pay_item = models.OneToOneField("EmployeePayItem", null=True, blank=True, on_delete=models.PROTECT, related_name="adjustment_request")

    class Meta:
        ordering = ("-requested_at", "-id")
        indexes = [models.Index(fields=("employee", "status", "effective_from"), name="hr_salary_adj_employee_idx")]

    def clean(self):
        if self.employee_id and self.component_id and self.employee.school_id != self.component.school_id:
            raise ValidationError("Employee and salary component must belong to the same school.")
        if self.effective_to and self.effective_from and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "End date cannot be before effective date."})
        if not (self.reason or "").strip():
            raise ValidationError({"reason": "A business reason is required."})
        if self.status == "pending" and (self.decided_by_id or self.decided_at or self.pay_item_id):
            raise ValidationError("Pending requests cannot contain approval metadata or a payroll item.")
        if self.status == "approved" and not (self.decided_by_id and self.decided_at and self.pay_item_id):
            raise ValidationError("Approved requests require decision metadata and a linked payroll item.")
        if self.status in {"rejected", "cancelled"} and not (self.decided_by_id and self.decided_at):
            raise ValidationError("Decided requests require decision metadata.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.get(pk=self.pk)
            if previous.status != "pending":
                raise ValidationError("A decided salary adjustment is immutable. Submit a new request for corrections.")
            if previous.requested_by_id != self.requested_by_id:
                raise ValidationError("The original requester cannot be changed.")
        self.full_clean()
        return super().save(*args, **kwargs)


class StatutoryRuleSet(models.Model):
    AUTHORITIES = [("zimra", "ZIMRA"), ("nssa", "NSSA"), ("nec", "NEC"), ("apwcs", "APWCS"), ("other", "Other")]
    CURRENCIES = [("USD", "USD"), ("ZWG", "ZiG"), ("BOTH", "Both"), ("ANY", "Not currency-specific")]
    REMITTANCE_FREQUENCIES = [("monthly", "Monthly"), ("quarterly", "Quarterly"), ("annual", "Annual"), ("manual", "Manual / ad hoc")]
    STATUSES = [("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_statutory_rule_sets")
    authority = models.CharField(max_length=12, choices=AUTHORITIES)
    code = models.CharField(max_length=48)
    name = models.CharField(max_length=160)
    version = models.CharField(max_length=40)
    currency_scope = models.CharField(max_length=8, choices=CURRENCIES, default="ANY")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    source_title = models.CharField(max_length=200)
    source_reference = models.CharField(max_length=120, blank=True)
    source_url = models.URLField(blank=True)
    publication_date = models.DateField(null=True, blank=True)
    remittance_frequency = models.CharField(max_length=12, choices=REMITTANCE_FREQUENCIES, default="monthly")
    remittance_due_day = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(31)])
    remittance_month_offset = models.PositiveSmallIntegerField(default=1, validators=[MaxValueValidator(12)])
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="approved_hr_rule_sets")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-effective_from", "authority", "code")
        constraints = [models.UniqueConstraint(fields=("school", "authority", "code", "version", "currency_scope"), name="hr_unique_statutory_rule_version")]

    def clean(self):
        if self.effective_to and self.effective_from and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "End date cannot be before start date."})
        if self.status == "approved" and (not self.approved_by_id or not self.approved_at):
            raise ValidationError("Approved rule sets require an approver and approval timestamp.")
        if self.status == "approved":
            overlapping = StatutoryRuleSet.objects.filter(
                school_id=self.school_id, authority=self.authority, code=self.code,
                currency_scope=self.currency_scope, status="approved",
                effective_from__lte=self.effective_to or date.max,
            ).exclude(pk=self.pk).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from))
            if overlapping.exists():
                raise ValidationError("Approved rule periods for this authority, code and currency cannot overlap.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = StatutoryRuleSet.objects.get(pk=self.pk)
            if previous.status == "approved":
                protected = ("school_id", "authority", "code", "name", "version", "currency_scope", "effective_from", "effective_to", "source_title", "source_reference", "source_url", "publication_date")
                if any(getattr(previous, field) != getattr(self, field) for field in protected):
                    raise ValidationError("Approved statutory rule versions are immutable. Create a new version instead.")
                if self.status not in ("approved", "retired"):
                    raise ValidationError("An approved statutory rule set cannot return to draft.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.authority.upper()} · {self.name} · {self.version}"


class StatutoryRuleItem(models.Model):
    RULE_TYPES = [("tax_band", "Tax band"), ("contribution", "Contribution"), ("levy", "Levy"), ("credit", "Tax credit"), ("ceiling", "Insurable earnings ceiling"), ("minimum_wage", "Minimum wage"), ("fixed", "Fixed amount")]
    rule_set = models.ForeignKey(StatutoryRuleSet, on_delete=models.CASCADE, related_name="items")
    code = models.CharField(max_length=48)
    label = models.CharField(max_length=160)
    rule_type = models.CharField(max_length=16, choices=RULE_TYPES)
    currency = models.CharField(max_length=8, choices=[("USD", "USD"), ("ZWG", "ZiG"), ("BOTH", "Both")], default="USD")
    threshold_from = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    threshold_to = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    rate_percent = models.DecimalField(max_digits=9, decimal_places=5, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    employee_rate_percent = models.DecimalField(max_digits=9, decimal_places=5, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    employer_rate_percent = models.DecimalField(max_digits=9, decimal_places=5, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    fixed_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    ceiling_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    institution_classification = models.CharField(max_length=100, blank=True)
    grade = models.CharField(max_length=32, blank=True)
    sequence = models.PositiveSmallIntegerField(default=10)
    taxable = models.BooleanField(default=True)
    pensionable = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("sequence", "threshold_from", "id")
        constraints = [models.UniqueConstraint(fields=("rule_set", "code", "currency", "institution_classification", "grade"), name="hr_unique_statutory_rule_item")]

    def clean(self):
        if self.threshold_from is not None and self.threshold_to is not None and self.threshold_to <= self.threshold_from:
            raise ValidationError({"threshold_to": "Upper threshold must be greater than the lower threshold."})
        if self.rule_type == "tax_band":
            if self.threshold_from is None or self.rate_percent is None:
                raise ValidationError("PAYE tax bands require a lower threshold and marginal rate.")
        if self.rule_type in {"contribution", "levy"}:
            rates = (self.rate_percent, self.employee_rate_percent, self.employer_rate_percent)
            if all(value is None for value in rates):
                raise ValidationError("Contribution and levy rules require at least one configured rate.")
            if any(value is not None and value > Decimal("100") for value in rates):
                raise ValidationError("Statutory rates cannot exceed 100 percent.")
        if self.rule_type == "credit" and self.fixed_amount is None:
            raise ValidationError("Tax credit rules require a fixed amount.")
        if self.rule_type == "minimum_wage" and (not self.institution_classification or not self.grade):
            raise ValidationError("Minimum-wage rules require an institution classification and grade.")
        if self.rule_set_id and self.rule_set.status != "draft":
            if self.pk:
                original = StatutoryRuleItem.objects.get(pk=self.pk)
                if any(getattr(original, f.attname) != getattr(self, f.attname) for f in self._meta.fields if f.name != "id"):
                    raise ValidationError("Items in approved or retired statutory rule sets are immutable.")
            else:
                raise ValidationError("Items cannot be added after a statutory rule set is approved.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} · {self.label}"


class PayrollExchangeRate(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_exchange_rates")
    base_currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    quote_currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    effective_date = models.DateField()
    rate = models.DecimalField(max_digits=20, decimal_places=8, validators=[MinValueValidator(Decimal("0.00000001"))], help_text="Quote currency units for one unit of base currency.")
    source = models.CharField(max_length=160)
    source_url = models.URLField(blank=True)
    status = models.CharField(max_length=12, choices=[("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")], default="draft")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="approved_hr_exchange_rates")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-effective_date",)
        constraints = [models.UniqueConstraint(fields=("school", "base_currency", "quote_currency", "effective_date"), name="hr_unique_exchange_rate_date")]

    def clean(self):
        if self.base_currency == self.quote_currency:
            raise ValidationError("Base and quote currencies must be different.")
        if self.status == "approved" and (not self.approved_by_id or not self.approved_at):
            raise ValidationError("Approved exchange rates require an approver and timestamp.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = PayrollExchangeRate.objects.get(pk=self.pk)
            if previous.status == "approved" and any(getattr(previous, f) != getattr(self, f) for f in ("school_id", "base_currency", "quote_currency", "effective_date", "rate", "source", "source_url")):
                raise ValidationError("Approved exchange rates are immutable. Add a new effective-dated rate.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"1 {self.base_currency} = {self.rate.normalize():f} {self.quote_currency}"



class EmployeeLoanQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if self.filter(status__in=("approved", "settled")).exists():
            raise ValidationError("Approved loan terms cannot be changed through bulk updates.")
        return super().update(**kwargs)

    def delete(self):
        if self.filter(status__in=("approved", "settled")).exists():
            raise ValidationError("Approved or settled loans cannot be deleted.")
        return super().delete()


class EmployeeLoan(models.Model):
    STATUSES = [("draft", "Draft"), ("approved", "Approved"), ("settled", "Settled"), ("cancelled", "Cancelled")]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="loans")
    reference = models.CharField(max_length=48)
    description = models.CharField(max_length=180)
    principal_amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    installment_amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="created_hr_loans")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="approved_hr_loans")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = EmployeeLoanQuerySet.as_manager()

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("employee", "reference"), name="hr_unique_employee_loan_reference"),
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")), name="hr_loan_valid_dates"),
        ]

    @property
    def outstanding_balance(self):
        repaid = self.repayments.exclude(payroll_run__status="void").aggregate(
            total=Sum("amount"),
        )["total"] or Decimal("0.00")
        return max(Decimal("0.00"), self.principal_amount - repaid)

    def __str__(self):
        return f"{self.reference} · {self.employee.display_name}"

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Loan end date cannot precede its start date."})
        if self.status == "approved" and (not self.approved_by_id or not self.approved_at):
            raise ValidationError("Approved loans require an approver and approval timestamp.")
        if self.status == "settled" and self.outstanding_balance > 0:
            raise ValidationError("A loan cannot be settled while a balance remains.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.get(pk=self.pk)
            if previous.status in ("approved", "settled"):
                immutable = ("employee_id", "reference", "description", "principal_amount", "installment_amount", "currency", "start_date", "end_date", "created_by_id")
                if any(getattr(previous, field) != getattr(self, field) for field in immutable):
                    raise ValidationError("Approved loan terms are immutable; use a separate adjustment workflow.")
                if previous.status == "approved" and self.status not in ("approved", "settled"):
                    raise ValidationError("An approved loan cannot be cancelled or reopened in place.")
                if previous.status == "settled" and self.status != "settled":
                    raise ValidationError("A settled loan cannot be reopened in place.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status in ("approved", "settled") or self.repayments.exists():
            raise ValidationError("Approved or repaid loans cannot be deleted.")
        return super().delete(*args, **kwargs)


class EmployeeLoanRepaymentQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Loan repayment ledger entries are immutable.")

    def delete(self):
        raise ValidationError("Loan repayment ledger entries are immutable.")


class EmployeeLoanRepayment(models.Model):
    loan = models.ForeignKey(EmployeeLoan, on_delete=models.PROTECT, related_name="repayments")
    payroll_run = models.ForeignKey("PayrollRun", on_delete=models.PROTECT, related_name="loan_repayments")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = EmployeeLoanRepaymentQuerySet.as_manager()

    class Meta:
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(fields=("loan", "payroll_run"), name="hr_unique_loan_payroll_repayment"),
        ]

    def clean(self):
        if self.loan_id and self.payroll_run_id and self.loan.employee.school_id != self.payroll_run.school_id:
            raise ValidationError("Loan and payroll run must belong to the same school.")
        if self.loan_id and self.payroll_run_id and self.loan.employee_id not in self.payroll_run.lines.values_list("employee_id", flat=True):
            raise ValidationError("The payroll run must contain a line for the loan employee.")
        if self.loan_id and self.currency != self.loan.currency:
            raise ValidationError("Loan repayment currency must match the loan currency.")
        if self.loan_id and self.amount > self.loan.outstanding_balance:
            raise ValidationError("Loan repayment cannot exceed the outstanding balance.")

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Loan repayment ledger entries are immutable.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Loan repayment ledger entries are immutable.")


class EmployeePayrollProfile(models.Model):
    """Restricted payroll identifiers and payment metadata; no bank credentials are stored."""
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name="payroll_profile")
    tax_identifier = models.CharField(max_length=80, blank=True)
    nssa_number = models.CharField(max_length=80, blank=True)
    apwcs_category = models.CharField(max_length=80, blank=True)
    union_name = models.CharField(max_length=120, blank=True)
    union_member = models.BooleanField(default=False)
    union_stop_order_authorised = models.BooleanField(default=False)
    tax_credit_codes = models.JSONField(
        default=list, blank=True,
        help_text="Approved tax-credit rule codes for which this employee is eligible.",
    )
    bank_name = models.CharField(max_length=120, blank=True)
    bank_branch = models.CharField(max_length=120, blank=True)
    account_name = models.CharField(max_length=160, blank=True)
    masked_account_reference = models.CharField(max_length=40, blank=True, help_text="Store only a masked account reference, never the full account number.")
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.union_stop_order_authorised and not self.union_member:
            raise ValidationError({"union_stop_order_authorised": "A union stop order requires active union membership."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class LeaveType(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_leave_types")
    code = models.CharField(max_length=24)
    name = models.CharField(max_length=100)
    paid = models.BooleanField(default=True)
    requires_document = models.BooleanField(default=False)
    annual_entitlement_days = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [models.UniqueConstraint(fields=("school", "code"), name="hr_unique_leave_type_code")]

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    STATUSES = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="requests")
    start_date = models.DateField()
    end_date = models.DateField()
    requested_days = models.DecimalField(max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="pending", db_index=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="reviewed_hr_leave_requests")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    class Meta:
        ordering = ("-submitted_at",)

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Leave end date cannot be before its start date."})
        if self.employee_id and self.leave_type_id and self.employee.school_id != self.leave_type.school_id:
            raise ValidationError("Employee and leave type must belong to the same school.")
        if self.start_date and self.end_date and self.status == "pending":
            if self.requested_days is not None and self.requested_days > (self.end_date - self.start_date).days + 1:
                raise ValidationError({"requested_days": "Requested days cannot exceed the number of days between the start and end dates."})
            if self.employee_id and LeaveRequest.objects.filter(
                employee_id=self.employee_id, status__in=("pending", "approved"),
                start_date__lte=self.end_date, end_date__gte=self.start_date,
            ).exclude(pk=self.pk).exists():
                raise ValidationError("This employee already has a leave request covering some of these dates.")
        if self.status in ("approved", "rejected") and (not self.reviewed_by_id or not self.reviewed_at):
            raise ValidationError("Reviewed leave requests require reviewer and review timestamp.")

    def __str__(self):
        return f"{self.employee.display_name} · {self.leave_type} · {self.requested_days} day(s)"


class LeaveBalanceEntry(models.Model):
    """Append-only leave ledger: positive days accrue, negative days are consumed."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leave_ledger")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="ledger_entries")
    entry_date = models.DateField()
    days = models.DecimalField(max_digits=8, decimal_places=2)
    entry_type = models.CharField(max_length=16, choices=[
        ("opening", "Opening balance"), ("accrual", "Accrual"), ("taken", "Leave taken"),
        ("adjustment", "Adjustment"), ("reversal", "Reversal"),
    ])
    reference = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="created_hr_leave_entries")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("entry_date", "id")
        indexes = [models.Index(fields=("employee", "leave_type", "entry_date"), name="hr_leave_ledger_idx")]

    def clean(self):
        if self.employee_id and self.leave_type_id and self.employee.school_id != self.leave_type.school_id:
            raise ValidationError("Employee and leave type must belong to the same school.")
        if self.days is None:
            return
        if self.entry_type == "taken" and self.days >= 0:
            raise ValidationError({"days": "Leave taken must be recorded as a negative number of days."})
        if self.entry_type in ("opening", "accrual") and self.days < 0:
            raise ValidationError({"days": "Opening balances and accruals must be positive."})

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Leave ledger entries are immutable. Add a reversal or adjustment entry.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Leave ledger entries cannot be deleted. Add a reversal or adjustment entry.")



class PayrollPeriod(models.Model):
    STATUSES = [("open", "Open"), ("processing", "Processing"), ("closed", "Closed")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_payroll_periods")
    name = models.CharField(max_length=100)
    start_date = models.DateField()
    end_date = models.DateField()
    payment_date = models.DateField()
    scheduled_working_days = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Configured working-day divisor for this payroll period; set from the school's approved calendar.",
    )
    standard_hours_per_day = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Configured normal hours per working day, required when approved overtime is paid.",
    )
    status = models.CharField(max_length=12, choices=STATUSES, default="open", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date",)
        constraints = [
            models.UniqueConstraint(fields=("school", "name"), name="hr_unique_payroll_period_name"),
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="hr_payroll_period_valid_dates"),
            models.CheckConstraint(condition=Q(payment_date__gte=models.F("start_date")), name="hr_payroll_payment_not_before_period"),
        ]

    def clean(self):
        if self.scheduled_working_days is not None and self.scheduled_working_days <= 0:
            raise ValidationError({"scheduled_working_days": "Scheduled working days must be greater than zero."})
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Payroll period end cannot precede its start."})
        if self.school_id and self.start_date and self.end_date:
            overlap = PayrollPeriod.objects.filter(
                school_id=self.school_id, start_date__lte=self.end_date, end_date__gte=self.start_date,
            ).exclude(pk=self.pk)
            if overlap.exists():
                raise ValidationError("Payroll periods for this school cannot overlap.")
        if self.payment_date and self.start_date and self.payment_date < self.start_date:
            raise ValidationError({"payment_date": "Payment date cannot be before the period starts."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class PayrollRunQuerySet(models.QuerySet):
    def delete(self):
        if self.exclude(status="draft").exists():
            raise ValidationError("Only draft payroll runs can be deleted.")
        return super().delete()


class PayrollWorkCalendarDayQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Use the validated payroll calendar editor; bulk updates are disabled.")

    def delete(self):
        raise ValidationError("Payroll calendar entries must be retained for audit history.")


class PayrollWorkCalendarDay(models.Model):
    DAY_TYPES = [
        ("working", "Working day"),
        ("weekend", "Weekend"),
        ("holiday", "Public holiday"),
        ("closure", "School closure"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="payroll_calendar_days")
    calendar_date = models.DateField()
    day_type = models.CharField(max_length=12, choices=DAY_TYPES, default="working")
    standard_hours = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    description = models.CharField(max_length=160, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)
    objects = PayrollWorkCalendarDayQuerySet.as_manager()

    class Meta:
        ordering = ("calendar_date",)
        constraints = [
            models.UniqueConstraint(fields=("school", "calendar_date"), name="hr_unique_school_payroll_calendar_date"),
        ]

    def clean(self):
        if self.school_id and self.calendar_date and PayrollRun.objects.filter(
            school_id=self.school_id,
            period__start_date__lte=self.calendar_date,
            period__end_date__gte=self.calendar_date,
            status__in=("approved", "posted", "paid"),
        ).exists():
            raise ValidationError("Calendar dates used by an approved payroll run are locked.")
        if self.day_type != "working" and self.standard_hours:
            raise ValidationError({"standard_hours": "Only working days may have scheduled hours."})
        if self.standard_hours is not None and self.standard_hours <= 0:
            raise ValidationError({"standard_hours": "Standard hours must be greater than zero."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payroll calendar entries are retained as audit history.")

    def __str__(self):
        return f"{self.calendar_date} · {self.get_day_type_display()}"


class PayrollRun(models.Model):
    STATUSES = [
        ("draft", "Draft"), ("calculated", "Calculated"), ("reviewed", "Reviewed"),
        ("approved", "Approved"), ("posted", "Posted"), ("paid", "Paid"), ("void", "Void"),
    ]
    objects = PayrollRunQuerySet.as_manager()
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="hr_payroll_runs")
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="runs")
    run_number = models.CharField(max_length=48)
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    calculation_version = models.CharField(max_length=40, default="academialink-prestatutory-v1")
    calculated_at = models.DateTimeField(null=True, blank=True)
    calculated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="calculated_hr_payroll_runs")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="reviewed_hr_payroll_runs")
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="approved_hr_payroll_runs")
    posted_at = models.DateTimeField(null=True, blank=True)
    journal_reference = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("school", "run_number"), name="hr_unique_payroll_run_number"),
        ]

    def clean(self):
        if self.period_id and self.period.school_id != self.school_id:
            raise ValidationError({"period": "Payroll period must belong to this school."})
        if self.status == "reviewed" and (not self.reviewed_by_id or not self.reviewed_at):
            raise ValidationError("Reviewed payroll runs require a reviewer and review timestamp.")
        if self.status in ("approved", "posted", "paid") and (not self.approved_by_id or not self.approved_at):
            raise ValidationError("Approved payroll runs require an approver and approval timestamp.")
        if self.status in ("posted", "paid") and not self.posted_at:
            raise ValidationError("Posted payroll runs require a posting timestamp.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).first()
            if previous and previous.status != self.status:
                allowed = {
                    "draft": {"calculated", "void"},
                    "calculated": {"reviewed", "void"},
                    "reviewed": {"approved", "void"},
                    "approved": {"posted", "void"},
                    "posted": {"paid", "void"},
                    "paid": set(),
                    "void": set(),
                }
                if self.status not in allowed.get(previous.status, set()):
                    raise ValidationError(
                        f"Payroll run cannot transition from {previous.status} to {self.status}."
                    )
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status != "draft":
            raise ValidationError("Only draft payroll runs can be deleted.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.run_number} · {self.period}"


class PayrollJournalReversalRequest(models.Model):
    """Maker-checker request to reverse a posted payroll accrual journal."""

    STATUSES = [
        ("pending", "Pending approval"),
        ("approved", "Approved and reversed"),
        ("rejected", "Rejected"),
    ]
    payroll_run = models.ForeignKey(
        PayrollRun, on_delete=models.PROTECT, related_name="journal_reversal_requests",
    )
    journal_entry = models.OneToOneField(
        "finance.JournalEntry", on_delete=models.PROTECT,
        related_name="payroll_reversal_request",
    )
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=STATUSES, default="pending", db_index=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="requested_payroll_journal_reversals",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
        related_name="decided_payroll_journal_reversals",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    reversal_entry = models.OneToOneField(
        "finance.JournalEntry", null=True, blank=True, on_delete=models.PROTECT,
        related_name="payroll_reversal_origin",
    )

    class Meta:
        ordering = ("-requested_at", "-id")

    def clean(self):
        if self.payroll_run_id and self.journal_entry_id:
            entry = self.journal_entry
            if entry.school_id != self.payroll_run.school_id:
                raise ValidationError("Payroll run and journal entry must belong to the same school.")
            if entry.source != "hr_payroll" or not entry.source_object_id.startswith(f"{self.payroll_run_id}:"):
                raise ValidationError("Only a journal created by this payroll run can be reversed here.")
            if self.payroll_run.status != "posted" or self.payroll_run.payment_batches.filter(status="paid").exists():
                raise ValidationError("Only posted payroll runs with no completed employee payments can request an accrual reversal.")
            if self.status == "pending" and (entry.status != "posted" or entry.reversal_entries.exists()):
                raise ValidationError("This payroll journal is not eligible for reversal.")
            if self.status == "approved" and (
                entry.status != "reversed" or not self.reversal_entry_id
                or self.reversal_entry.reversed_entry_id != entry.pk
            ):
                raise ValidationError("Approved reversal requests must reference the posted journal's reversal.")
        if not (self.reason or "").strip():
            raise ValidationError({"reason": "A clear reversal reason is required."})
        if self.status == "pending" and (self.decided_by_id or self.decided_at or self.reversal_entry_id):
            raise ValidationError("Pending reversal requests cannot contain decision metadata.")
        if self.status == "approved" and (not self.decided_by_id or not self.decided_at or not self.reversal_entry_id):
            raise ValidationError("Approved reversal requests require decision and reversal metadata.")
        if self.status == "rejected" and (not self.decided_by_id or not self.decided_at):
            raise ValidationError("Rejected reversal requests require decision metadata.")

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).first()
            if previous and previous.status != "pending":
                raise ValidationError("Decided payroll reversal requests are immutable.")
            if previous and previous.journal_entry_id != self.journal_entry_id:
                raise ValidationError("The journal entry on a reversal request cannot be changed.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payroll reversal requests are retained for audit history.")


class PayrollLineQuerySet(models.QuerySet):
    LOCKED_RUN_STATUSES = ("reviewed", "approved", "posted", "paid", "void")

    def update(self, **kwargs):
        if self.filter(run__status__in=self.LOCKED_RUN_STATUSES).exists():
            raise ValidationError("Payroll lines are locked after review.")
        return super().update(**kwargs)

    def delete(self):
        if self.filter(run__status__in=self.LOCKED_RUN_STATUSES).exists():
            raise ValidationError("Payroll lines are locked after review.")
        return super().delete()


class PayrollLine(models.Model):
    CATEGORIES = [("earning", "Earning"), ("deduction", "Employee deduction"), ("employer", "Employer contribution")]
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="lines")
    objects = PayrollLineQuerySet.as_manager()
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payroll_lines")
    component_code = models.CharField(max_length=48)
    component_label = models.CharField(max_length=160)
    category = models.CharField(max_length=12, choices=CATEGORIES)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    taxable = models.BooleanField(default=True)
    pensionable = models.BooleanField(default=False)
    source = models.CharField(max_length=32)
    source_reference = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("employee__last_name", "employee__first_name", "category", "component_code")
        indexes = [models.Index(fields=("run", "employee", "currency"), name="hr_payroll_line_lookup_idx")]

    def clean(self):
        if self.run_id and self.employee_id and self.run.school_id != self.employee.school_id:
            raise ValidationError("Payroll run and employee must belong to the same school.")
        if self.amount < 0:
            raise ValidationError({"amount": "Payroll line amounts cannot be negative; use the deduction category."})

    def save(self, *args, **kwargs):
        if self.run_id and self.run.status not in ("draft", "calculated"):
            raise ValidationError("Payroll lines are locked after review.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.run_id and self.run.status not in ("draft", "calculated"):
            raise ValidationError("Payroll lines are locked after review.")
        return super().delete(*args, **kwargs)


class PayrollSlipQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Payslip snapshots are immutable.")

    def delete(self):
        raise ValidationError("Payslip snapshots are immutable and retained as the payroll audit record.")


class PayrollSlip(models.Model):
    """Immutable employee payslip snapshot created only at payroll approval."""
    run = models.ForeignKey(PayrollRun, on_delete=models.PROTECT, related_name="payslips")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    lines_snapshot = models.JSONField(default=list)
    totals_snapshot = models.JSONField(default=dict)
    generated_at = models.DateTimeField(auto_now_add=True)
    objects = PayrollSlipQuerySet.as_manager()

    class Meta:
        ordering = ("employee__last_name", "employee__first_name")
        constraints = [
            models.UniqueConstraint(fields=("run", "employee"), name="hr_unique_payslip_run_employee"),
        ]

    def clean(self):
        if self.run_id and self.employee_id and self.run.school_id != self.employee.school_id:
            raise ValidationError("Payslip run and employee must belong to the same school.")
        if self.run_id and self.run.status not in ("reviewed", "approved", "posted", "paid"):
            raise ValidationError("Payslips can only be generated from a reviewed payroll run.")

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Payslip snapshots are immutable.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payslip snapshots are immutable and retained as the payroll audit record.")


class PayrollAccountingMapping(models.Model):
    """School-owned account mapping for balanced payroll journals."""
    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="hr_payroll_accounting_mapping")
    journal = models.ForeignKey("finance.Journal", on_delete=models.PROTECT, related_name="hr_payroll_mappings")
    salary_expense_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="hr_salary_expense_mappings")
    employer_contribution_expense_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="hr_employer_expense_mappings")
    payroll_payable_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="hr_payroll_payable_mappings")
    statutory_payable_account = models.ForeignKey("finance.Account", on_delete=models.PROTECT, related_name="hr_statutory_payable_mappings")
    other_deduction_payable_account = models.ForeignKey("finance.Account", null=True, blank=True, on_delete=models.PROTECT, related_name="hr_other_deduction_payable_mappings")
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.journal_id and self.school_id and self.journal.school_id != self.school_id:
            raise ValidationError({"journal": "Payroll journal must belong to this school."})
        for field_name in (
            "salary_expense_account", "employer_contribution_expense_account",
            "payroll_payable_account", "statutory_payable_account",
            "other_deduction_payable_account",
        ):
            account = getattr(self, field_name) if getattr(self, f"{field_name}_id") else None
            if account and account.school_id != self.school_id:
                raise ValidationError({field_name: "Payroll accounts must belong to this school."})
        if self.salary_expense_account_id and self.salary_expense_account.account_type != "expense":
            raise ValidationError({"salary_expense_account": "Choose an expense account."})
        if self.employer_contribution_expense_account_id and self.employer_contribution_expense_account.account_type != "expense":
            raise ValidationError({"employer_contribution_expense_account": "Choose an expense account."})
        if self.payroll_payable_account_id and self.payroll_payable_account.account_type != "liability":
            raise ValidationError({"payroll_payable_account": "Choose a liability account."})
        if self.statutory_payable_account_id and self.statutory_payable_account.account_type != "liability":
            raise ValidationError({"statutory_payable_account": "Choose a liability account."})
        if self.other_deduction_payable_account_id and self.other_deduction_payable_account.account_type != "liability":
            raise ValidationError({"other_deduction_payable_account": "Choose a liability account."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class PayrollPaymentBatch(models.Model):
    STATUSES = [("draft", "Draft"), ("ready", "Ready for payment"), ("exported", "Exported"), ("paid", "Paid"), ("cancelled", "Cancelled")]
    run = models.ForeignKey(PayrollRun, on_delete=models.PROTECT, related_name="payment_batches")
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    payment_method = models.CharField(max_length=20, choices=[("bank", "Bank transfer"), ("cash", "Cash"), ("mobile", "Mobile money"), ("other", "Other")], default="bank")
    status = models.CharField(max_length=12, choices=STATUSES, default="draft")
    reference = models.CharField(max_length=80, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="created_hr_payment_batches")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("run", "currency", "payment_method"), name="hr_unique_payroll_payment_batch")]

    def clean(self):
        if self.run_id and self.run.status not in ("approved", "posted", "paid"):
            raise ValidationError("Payment batches can only be prepared from an approved payroll run.")


class PayrollPayment(models.Model):
    STATUSES = [("pending", "Pending"), ("paid", "Paid"), ("failed", "Failed"), ("reversed", "Reversed")]
    batch = models.ForeignKey(PayrollPaymentBatch, on_delete=models.CASCADE, related_name="payments")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payroll_payments")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, choices=EmploymentContract.CURRENCIES)
    status = models.CharField(max_length=12, choices=STATUSES, default="pending")
    payment_reference = models.CharField(max_length=100, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("batch", "employee"), name="hr_unique_employee_payroll_payment")]

    def clean(self):
        if self.batch_id and self.employee_id and self.batch.run.school_id != self.employee.school_id:
            raise ValidationError("Payment batch and employee must belong to the same school.")
        if self.batch_id and self.currency != self.batch.currency:
            raise ValidationError("Payment currency must match the payment batch currency.")



class StaffAttendance(models.Model):
    STATUSES = [("present", "Present"), ("absent", "Absent"), ("late", "Late"), ("excused", "Excused"), ("remote", "Remote")]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance_entries")
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name="staff_attendance")
    attendance_date = models.DateField()
    status = models.CharField(max_length=12, choices=STATUSES, default="present")
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    hours_worked = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    notes = models.CharField(max_length=240, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="recorded_hr_attendance")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-attendance_date", "employee__last_name")
        constraints = [models.UniqueConstraint(fields=("employee", "attendance_date"), name="hr_unique_staff_attendance_day")]

    def clean(self):
        if self.employee_id and self.campus_id and self.employee.school_id != self.campus.school_id:
            raise ValidationError("Attendance campus must belong to the employee school.")
        if self.check_in and self.check_out and self.check_out <= self.check_in:
            raise ValidationError({"check_out": "Check-out must be later than check-in."})
        if self.status in ("absent", "excused") and self.hours_worked:
            raise ValidationError({"hours_worked": "Absent or excused staff cannot have worked hours."})

    def __str__(self):
        return f"{self.employee.display_name} · {self.hours_worked} hour(s)"


class OvertimeRequest(models.Model):
    STATUSES = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("cancelled", "Cancelled")]
    OVERTIME_TYPES = [("weekday", "Weekday"), ("weekend", "Weekend"), ("public_holiday", "Public holiday")]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="overtime_requests")
    work_date = models.DateField()
    overtime_type = models.CharField(max_length=16, choices=OVERTIME_TYPES, default="weekday")
    hours = models.DecimalField(max_digits=6, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    reason = models.TextField()
    status = models.CharField(max_length=12, choices=STATUSES, default="pending")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="requested_hr_overtime")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="reviewed_hr_overtime")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-work_date",)

    def clean(self):
        if self.status in ("approved", "rejected") and (not self.reviewed_by_id or not self.reviewed_at):
            raise ValidationError("Reviewed overtime requests require a reviewer and timestamp.")

    def __str__(self):
        return f"{self.employee.display_name} · {self.get_overtime_type_display()} · {self.hours} hour(s)"


class WorkEntry(models.Model):
    SOURCES = [("attendance", "Staff attendance"), ("overtime", "Approved overtime"), ("manual", "Approved manual entry"), ("leave", "Approved leave")]
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="work_entries")
    work_date = models.DateField()
    source = models.CharField(max_length=16, choices=SOURCES)
    regular_hours = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    overtime_hours = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    paid_days = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    approved = models.BooleanField(default=False)
    reference = models.CharField(max_length=100, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="created_hr_work_entries")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("work_date", "employee__employee_number")
        constraints = [models.UniqueConstraint(fields=("employee", "work_date", "source", "reference"), name="hr_unique_work_entry_source_ref")]

    def clean(self):
        if self.regular_hours < 0 or self.overtime_hours < 0 or self.paid_days < 0:
            raise ValidationError("Work-entry quantities cannot be negative.")
