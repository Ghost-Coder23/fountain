"""
Results models - Marks, Grades, and Report Cards
"""
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from academics.models import Student, Subject, ClassSection, AcademicYear, TeacherSubjectAssignment
from core.models import TenantManager, SyncBaseModel


class Term(SyncBaseModel):
    """Campus-specific academic term with protected historical associations."""
    TERM_CHOICES = [
        (1, 'First Term'),
        (2, 'Second Term'),
        (3, 'Third Term'),
    ]

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='terms')
    term_number = models.IntegerField(choices=TERM_CHOICES)
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ['academic_year', 'term_number']
        unique_together = ['academic_year', 'term_number']

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValidationError("The term end date must be after its start date.")

        if self.academic_year_id and self.start_date and self.start_date < self.academic_year.start_date:
            raise ValidationError("The term cannot start before its academic year.")
        if self.academic_year_id and self.end_date and self.end_date > self.academic_year.end_date:
            raise ValidationError("The term cannot end after its academic year.")

        if self.academic_year_id and self.start_date and self.end_date:
            overlapping = Term.objects.filter(
                academic_year_id=self.academic_year_id,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError("Term dates cannot overlap another term in the same academic year.")

        if self.is_current and self.academic_year_id:
            current_terms = Term.objects.filter(
                academic_year_id=self.academic_year_id,
                is_current=True,
            )
            if self.pk:
                current_terms = current_terms.exclude(pk=self.pk)
            if current_terms.exists():
                raise ValidationError("Only one term can be current in an academic year.")

        if self.pk:
            previous_year_id = Term.objects.filter(pk=self.pk).values_list(
                "academic_year_id", flat=True
            ).first()
            if previous_year_id and previous_year_id != self.academic_year_id:
                has_history = (
                    self.student_results.exists()
                    or self.summaries.exists()
                )
                if has_history:
                    raise ValidationError(
                        "A term containing results or summaries cannot be moved to another academic year."
                    )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.academic_year.name}"


class AssessmentComponent(SyncBaseModel):
    """Assessment component (CA, Exam, Project, etc.) for a school or subject"""
    school = models.ForeignKey('schools.School', on_delete=models.CASCADE, related_name='assessment_components')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='assessment_components', null=True, blank=True, help_text='Leave blank for school-wide component')
    name = models.CharField(max_length=100)
    weight = models.FloatField(validators=[MinValueValidator(0), MaxValueValidator(100)], help_text='Percentage weight')
    order = models.IntegerField(default=0, help_text='Display order')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['order', 'name']
        unique_together = ['school', 'subject', 'name']

    def clean(self):
        super().clean()
        if self.subject_id and self.school_id and self.subject.school_id != self.school_id:
            raise ValidationError("The assessment subject must belong to the selected school.")
        if self.weight is not None and not 0 <= self.weight <= 100:
            raise ValidationError("Assessment component weight must be between 0 and 100.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        if self.subject:
            return f"{self.name} ({self.subject.name} - {self.weight}%)"
        return f"{self.name} ({self.weight}%)"


class GradeScale(SyncBaseModel):
    """Stage-specific grading band for a school."""
    school = models.ForeignKey('schools.School', on_delete=models.CASCADE, related_name='grade_scales')
    EDUCATION_STAGE_CHOICES = [("early_years", "Early Years"), ("primary", "Primary"), ("secondary", "Secondary"), ("other", "Other")]
    education_stage = models.CharField(max_length=20, choices=EDUCATION_STAGE_CHOICES, default="other")
    grade = models.CharField(max_length=5)
    min_score = models.FloatField()
    max_score = models.FloatField()
    description = models.CharField(max_length=50)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-min_score']

    def clean(self):
        super().clean()
        if self.min_score is None or self.max_score is None:
            return
        if self.min_score < 0 or self.max_score > 100:
            raise ValidationError("Grade boundaries must be between 0 and 100.")
        if self.min_score > self.max_score:
            raise ValidationError("The minimum score cannot exceed the maximum score.")
        same_stage = GradeScale.objects.filter(
            school_id=self.school_id,
            education_stage=self.education_stage,
        )
        if self.pk:
            same_stage = same_stage.exclude(pk=self.pk)
        if same_stage.filter(grade__iexact=self.grade).exists():
            raise ValidationError("Each grade label must be unique within its education stage.")
        overlapping = same_stage.filter(
            min_score__lte=self.max_score,
            max_score__gte=self.min_score,
        )
        if overlapping.exists():
            raise ValidationError(
                "This score range overlaps another grade in the same education stage."
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.grade} ({self.min_score}-{self.max_score})"


class StudentResultComponent(SyncBaseModel):
    """Score for a specific assessment component in a student result"""
    student_result = models.ForeignKey('StudentResult', on_delete=models.CASCADE, related_name='components')
    component = models.ForeignKey(AssessmentComponent, on_delete=models.CASCADE, related_name='student_scores')
    score = models.FloatField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ['student_result', 'component']

    def clean(self):
        super().clean()
        if self.student_result_id and self.component_id:
            result = self.student_result
            component = self.component
            if component.school_id != result.class_section.school_id:
                raise ValidationError("The assessment component must belong to the result's school.")
            if component.subject_id and component.subject_id != result.subject_id:
                raise ValidationError("This assessment component is configured for another subject.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student_result} - {self.component.name}: {self.score}"


class StudentResult(SyncBaseModel):
    """Student marks for a specific subject and term"""
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
        ('locked', 'Locked'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='results', db_index=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='student_results', db_index=True)
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name='student_results', db_index=True)
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE, related_name='results', db_index=True)

    # Legacy fields for backward compatibility
    continuous_assessment = models.FloatField(
        default=0, 
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="CA/Classwork score"
    )
    exam_score = models.FloatField(
        default=0, 
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Exam score"
    )

    # Calculated fields
    total_score = models.FloatField(default=0)
    grade = models.CharField(max_length=5, blank=True)
    position = models.IntegerField(null=True, blank=True)  # Position in class for this subject

    # Comments
    teacher_comment = models.TextField(blank=True)

    # Workflow
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    entered_by = models.ForeignKey(
        'schools.SchoolUser', 
        on_delete=models.SET_NULL, 
        null=True,
        related_name='entered_results'
    )
    approved_by = models.ForeignKey(
        'schools.SchoolUser', 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='approved_results'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['student', 'subject', 'term']
        ordering = ['-total_score']

    def __str__(self):
        return f"{self.student} - {self.subject} - {self.term}"

    def get_assessment_components(self):
        """Get the assessment components applicable to this result's subject"""
        school = self.class_section.school
        
        # First check if subject has its own components
        subject_components = AssessmentComponent.objects.filter(school=school, subject=self.subject)
        if subject_components.exists():
            return subject_components
        
        # Otherwise use school-wide components
        return AssessmentComponent.objects.filter(school=school, subject__isnull=True)

    def calculate_total(self):
        """Calculate total score based on school's selected grading system"""
        school = self.class_section.school
        
        if school.grading_system in ['multiple_components', 'subject_specific']:
            # A result must use one complete, unambiguous assessment scheme.
            components = list(self.get_assessment_components())
            if not components:
                raise ValidationError(
                    "No assessment components are configured for this subject or school."
                )
            total_weight = sum(component.weight for component in components)
            if abs(total_weight - 100.0) > 0.01:
                raise ValidationError(
                    f"Assessment component weights must total 100%. Current total: {total_weight:g}%."
                )

            total = 0.0
            for component in components:
                comp_result, _ = StudentResultComponent.objects.get_or_create(
                    student_result=self,
                    component=component,
                    defaults={'score': 0}
                )
                total += comp_result.score * (component.weight / 100.0)

            self.total_score = total
        elif school.grading_system == 'custom_weights':
            # Custom CA/Exam weights must form a complete 100% scheme.
            weight_total = school.ca_weight + school.exam_weight
            if abs(weight_total - 100.0) > 0.01:
                raise ValidationError(
                    f"CA and Exam weights must total 100%. Current total: {weight_total:g}%."
                )
            ca_weight = school.ca_weight / 100.0
            exam_weight = school.exam_weight / 100.0
            self.total_score = (self.continuous_assessment * ca_weight) + (self.exam_score * exam_weight)
        else:
            # System Default: 30% CA, 70% Exam
            ca_weight = 0.3
            exam_weight = 0.7
            self.total_score = (self.continuous_assessment * ca_weight) + (self.exam_score * exam_weight)

        # Two decimals, so equal marks never rank differently over float noise.
        self.total_score = round(self.total_score, 2)
        return self.total_score

    def assign_grade(self, grade_scales):
        """Assign grade based on total score"""
        self.grade = self.grade_for(self.total_score, grade_scales)
        return self.grade

    @staticmethod
    def grade_for(score, grade_scales):
        """Return the highest band whose minimum the score reaches.

        Bands are usually entered as whole numbers (0-39, 40-49), so 39.5 lies
        between two of them and belongs to the lower one. Without any bands the
        school has no grades to award, which is not the same as a fail.
        """
        scales = sorted(grade_scales, key=lambda scale: scale.min_score, reverse=True)
        if not scales:
            return ''
        for scale in scales:
            if scale.min_score <= score:
                return scale.grade
        return 'F'


class TermSummary(models.Model):
    """Summary of student performance for a term"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='term_summaries')
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name='summaries')
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE, related_name='term_summaries')

    total_marks = models.FloatField(default=0)
    average = models.FloatField(default=0)
    class_position = models.IntegerField(null=True, blank=True)
    overall_grade = models.CharField(max_length=5, blank=True)

    headmaster_comment = models.TextField(blank=True)
    attendance_days = models.IntegerField(default=0)

    is_locked = models.BooleanField(default=False)
    locked_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ['student', 'term']
        ordering = ['-average']

    def __str__(self):
        return f"{self.student} - {self.term} Summary"


class YearlyResult(models.Model):
    """Aggregated yearly results from 3 terms"""
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='yearly_results')
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='yearly_results')

    term1_average = models.FloatField(default=0)
    term2_average = models.FloatField(default=0)
    term3_average = models.FloatField(default=0)
    yearly_average = models.FloatField(default=0)

    final_position = models.IntegerField(null=True, blank=True)
    promotion_status = models.CharField(
        max_length=20, 
        choices=[
            ('promoted', 'Promoted'),
            ('repeat', 'Repeat'),
            ('probation', 'Probation'),
        ],
        blank=True
    )

    is_generated = models.BooleanField(default=False)
    generated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ['student', 'academic_year']

    def __str__(self):
        return f"{self.student} - {self.academic_year.name} Yearly Result"

    def calculate_yearly_average(self):
        """Calculate average of 3 terms"""
        self.yearly_average = (self.term1_average + self.term2_average + self.term3_average) / 3
        return self.yearly_average
