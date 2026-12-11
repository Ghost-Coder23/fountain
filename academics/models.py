import uuid
"""
Academic models - Classes, Subjects, Students
"""
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db.models import Q
from django.utils import timezone





from django.contrib.auth.models import User
from schools.models import Campus, School, SchoolUser
from core.models import TenantManager, SyncBaseModel


class AcademicYear(SyncBaseModel):
    """Academic year for a school"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='academic_years')
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name='academic_years')
    EDUCATION_STAGE_CHOICES = [
        ("early_years", "Early Years"), ("primary", "Primary"),
        ("secondary", "Secondary"), ("other", "Other"),
    ]
    education_stage = models.CharField(max_length=20, choices=EDUCATION_STAGE_CHOICES, default="other")
    name = models.CharField(max_length=50)  # e.g., "2024-2025"
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-start_date']
        constraints = [
            models.UniqueConstraint(
                fields=['campus', 'education_stage'], condition=Q(is_current=True),
                name='one_current_academic_year_per_campus_stage',
            ),
        ]

    def clean(self):
        super().clean()
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("The academic year campus must belong to this school.")
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValidationError("The academic year end date must be after its start date.")
        if self.campus_id and self.start_date and self.end_date:
            overlapping = AcademicYear.objects.filter(
                campus_id=self.campus_id,
                education_stage=self.education_stage,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    "Academic year dates cannot overlap another year for the same education stage and campus."
                )
        if self.campus_id and self.name:
            duplicates = AcademicYear.objects.filter(
                campus_id=self.campus_id, education_stage=self.education_stage, name__iexact=self.name
            )
            if self.pk:
                duplicates = duplicates.exclude(pk=self.pk)
            if duplicates.exists():
                raise ValidationError("An academic year with this name already exists at this campus.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.campus.name}"


class ClassLevel(SyncBaseModel):
    """Class/Grade level (e.g., Grade 1, Grade 2)"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='class_levels')
    name = models.CharField(max_length=50)  # e.g., "Grade 1", "Form 1"
    EDUCATION_STAGE_CHOICES = [
        ("early_years", "Early Years"),
        ("primary", "Primary"),
        ("secondary", "Secondary"),
        ("other", "Other"),
    ]
    education_stage = models.CharField(max_length=20, choices=EDUCATION_STAGE_CHOICES, default="other")
    order = models.IntegerField(default=0)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['order', 'name']

    def __str__(self):
        return f"{self.name} - {self.school.name}"


class Subject(SyncBaseModel):
    """Subject offered by a school"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='subjects')
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, blank=True)
    description = models.TextField(blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} - {self.school.name}"


class ClassSection(SyncBaseModel):
    """Specific class section (e.g., Grade 1A, Grade 1B)"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='class_sections')
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='sections')
    section_name = models.CharField(max_length=20)  # e.g., "A", "B", "Science"
    class_teacher = models.ForeignKey(
        SchoolUser, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        limit_choices_to={'role': 'teacher'},
        related_name='homeroom_classes'
    )
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='sections')
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name='class_sections')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ['class_level', 'section_name', 'academic_year', 'campus']
        ordering = ['class_level__order', 'section_name']

    def clean(self):
        super().clean()
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("The campus must belong to this school.")
        if self.class_level_id and self.school_id and self.class_level.school_id != self.school_id:
            raise ValidationError("The class level must belong to this school.")
        if self.academic_year_id and self.school_id and self.academic_year.school_id != self.school_id:
            raise ValidationError("The academic year must belong to this school.")
        if self.class_level_id and self.academic_year_id:
            level_stage = self.class_level.education_stage
            year_stage = self.academic_year.education_stage
            if level_stage != "other" and year_stage != "other" and level_stage != year_stage:
                raise ValidationError("The class level and academic year must use the same education stage.")
        if self.academic_year_id and self.campus_id and self.academic_year.campus_id != self.campus_id:
            raise ValidationError("The academic year must belong to the selected campus.")
        if self.class_teacher_id and self.school_id and self.class_teacher.school_id != self.school_id:
            raise ValidationError("The class teacher must belong to this school.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.class_level.name} {self.section_name} - {self.academic_year.name}"


class Student(SyncBaseModel):
    """Student model linked to User and School"""
    GENDER_CHOICES = [
        ('M', 'Male'),
        ('F', 'Female'),
        ('O', 'Other'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='student_profile')
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='students', db_index=True)
    school_user = models.OneToOneField(SchoolUser, on_delete=models.CASCADE, related_name='student_details')

    admission_number = models.CharField(max_length=50, unique=True, db_index=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    address = models.TextField()
    phone = models.CharField(max_length=20, blank=True)
    photo = models.ImageField(upload_to='student_photos/', blank=True, null=True)

    current_class = models.ForeignKey(
        ClassSection, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True,
        related_name='students'
    )

    parent_name = models.CharField(max_length=200, blank=True)
    parent_phone = models.CharField(max_length=20, blank=True)
    parent_email = models.EmailField(blank=True)

    date_joined = models.DateField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['admission_number']

    def __str__(self):
        return f"{self.user.get_full_name()} ({self.admission_number})"


class ParentStudentLink(SyncBaseModel):
    """Explicit link between a parent account and one or more students."""
    RELATIONSHIP_CHOICES = [
        ('parent', 'Parent'),
        ('guardian', 'Guardian'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='parent_student_links', null=True, blank=True)
    parent = models.ForeignKey(
        SchoolUser,
        on_delete=models.CASCADE,
        related_name='child_links',
        limit_choices_to={'role': 'parent'},
    )
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='parent_links')
    relationship = models.CharField(max_length=20, choices=RELATIONSHIP_CHOICES, default='parent')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ['parent', 'student']
        ordering = ['student__admission_number']

    def __str__(self):
        return f"{self.parent.user.get_full_name()} -> {self.student}"

    def clean(self):
        super().clean()
        if self.student_id and self.parent_id:
            if self.parent.school_id != self.student.school_id:
                raise ValidationError("The parent and student must belong to the same school.")
            if self.parent.role != "parent":
                raise ValidationError("Only a parent account can be linked to a student.")
            if self.school_id and self.school_id != self.student.school_id:
                raise ValidationError("The parent-student link must belong to the student's school.")

    def save(self, *args, **kwargs):
        if self.student_id and not self.school_id:
            self.school = self.student.school
        self.full_clean()
        super().save(*args, **kwargs)


class TeacherSubjectAssignment(SyncBaseModel):
    """Assign teachers to subjects in specific classes"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='teacher_subject_assignments', null=True, blank=True)
    teacher = models.ForeignKey(
        SchoolUser, 
        on_delete=models.CASCADE, 
        limit_choices_to={'role': 'teacher'},
        related_name='subject_assignments'
    )
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='teacher_assignments')
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE, related_name='teacher_subjects')
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='teacher_assignments')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ['teacher', 'subject', 'class_section', 'academic_year']

    def clean(self):
        super().clean()
        if self.class_section_id:
            class_school_id = self.class_section.school_id
            if self.school_id and self.school_id != class_school_id:
                raise ValidationError("The class must belong to this school.")
            if self.subject_id and self.subject.school_id != class_school_id:
                raise ValidationError("The subject must belong to this school.")
            if self.teacher_id and self.teacher.school_id != class_school_id:
                raise ValidationError("The teacher must belong to this school.")
            if self.academic_year_id and self.academic_year.school_id != class_school_id:
                raise ValidationError("The academic year must belong to this school.")
            if self.academic_year_id and self.academic_year.campus_id != self.class_section.campus_id:
                raise ValidationError("The assignment academic year must belong to the class campus.")
            if self.academic_year_id and self.class_section.academic_year_id != self.academic_year_id:
                raise ValidationError("The assignment academic year must match the class section.")

    def __str__(self):
        return f"{self.teacher.user.get_full_name()} - {self.subject.name} ({self.class_section})"

    def save(self, *args, **kwargs):
        if self.class_section_id and not self.school_id:
            self.school = self.class_section.school
        super().save(*args, **kwargs)

class StudentCampusEnrollment(SyncBaseModel):
    """Historical record of the campus where a student is enrolled."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='student_campus_enrollments')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='campus_enrollments')
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name='student_enrollments')
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=True)
    transfer_reason = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_student_campus_enrollments')
    objects = TenantManager()
    all_objects = models.Manager()
    class Meta:
        ordering = ['-start_date', '-created_at']
        constraints = [models.UniqueConstraint(fields=['student'], condition=Q(is_current=True), name='one_current_campus_per_student')]
    def clean(self):
        super().clean()
        if self.student_id and self.school_id and self.student.school_id != self.school_id:
            raise ValidationError('The student and enrollment must belong to the same school.')
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError('The campus and enrollment must belong to the same school.')
        if self.is_current and self.end_date:
            raise ValidationError('A current campus enrollment cannot have an end date.')
        if not self.is_current and not self.end_date:
            raise ValidationError('A closed campus enrollment must have an end date.')
    def save(self, *args, **kwargs):
        if self.student_id and not self.school_id:
            self.school_id = self.student.school_id
        self.full_clean()
        super().save(*args, **kwargs)
    def __str__(self):
        return '{} · {}'.format(self.student, self.campus.name)


class AdmissionApplication(SyncBaseModel):
    """A prospective student's application before formal enrolment."""
    STATUS_CHOICES = [
        ("submitted", "Submitted"),
        ("under_review", "Under review"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("enrolled", "Enrolled"),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="admission_applications")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="admission_applications")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="admission_applications")
    class_level = models.ForeignKey(ClassLevel, on_delete=models.PROTECT, null=True, blank=True, related_name="admission_applications")
    application_number = models.CharField(max_length=60, unique=True, blank=True)
    tracking_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=1, choices=Student.GENDER_CHOICES)
    address = models.TextField()
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    guardian_name = models.CharField(max_length=200)
    guardian_phone = models.CharField(max_length=20)
    guardian_email = models.EmailField(blank=True)
    previous_school = models.CharField(max_length=200, blank=True)
    application_date = models.DateField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="submitted", db_index=True)
    review_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_admission_applications")
    reviewed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_admission_applications")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    student = models.ForeignKey(Student, on_delete=models.SET_NULL, null=True, blank=True, related_name="admission_applications")

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-application_date", "-created_at"]
        indexes = [
            models.Index(fields=["school", "status"], name="admission_school_status_idx"),
            models.Index(fields=["school", "application_date"], name="admission_school_date_idx"),
        ]

    def clean(self):
        super().clean()
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError("The application campus must belong to this school.")
        if self.academic_year_id and self.school_id and self.academic_year.school_id != self.school_id:
            raise ValidationError("The application academic year must belong to this school.")
        if self.academic_year_id and self.campus_id and self.academic_year.campus_id != self.campus_id:
            raise ValidationError("The academic year must belong to the selected campus.")
        if self.class_level_id and self.school_id and self.class_level.school_id != self.school_id:
            raise ValidationError("The requested class level must belong to this school.")
        if self.class_level_id and self.academic_year_id:
            level_stage = self.class_level.education_stage
            year_stage = self.academic_year.education_stage
            if level_stage != "other" and year_stage != "other" and level_stage != year_stage:
                raise ValidationError("The requested class level must match the academic year's education stage.")
        if self.student_id and self.student.school_id != self.school_id:
            raise ValidationError("The enrolled student must belong to this school.")
        if self.status == "enrolled" and not self.student_id:
            raise ValidationError("An enrolled application must be linked to a student.")

    def save(self, *args, **kwargs):
        if not self.application_number and self.school_id:
            self.application_number = (
                f"APP-{self.school_id}-{timezone.localdate().year}-{uuid.uuid4().hex[:8].upper()}"
            )
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.application_number} · {self.first_name} {self.last_name}"


# Extended academic planning models are kept in a separate module for clarity.
from .academic_extensions import (  # noqa: E402,F401
    AcademicCalendarEvent,
    ClassSubjectOffering,
    StudentAcademicHistory,
    SubjectCombination,
    SubjectCombinationSubject,
)



def admission_document_upload_path(instance, filename):
    return f"admissions/{instance.application.school_id}/{instance.application_id}/{filename}"


class AdmissionDocument(SyncBaseModel):
    """Private supporting document attached to an admission application."""

    application = models.ForeignKey(
        AdmissionApplication, on_delete=models.CASCADE, related_name="documents"
    )
    file = models.FileField(
        upload_to=admission_document_upload_path,
        validators=[FileExtensionValidator(allowed_extensions=["pdf", "jpg", "jpeg", "png"])],
    )
    original_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["uploaded_at", "pk"]

    def clean(self):
        super().clean()
        if self.file and self.file.size > 5 * 1024 * 1024:
            raise ValidationError("Each admission document must be 5 MB or smaller.")
        if self.application_id and self.application.is_deleted:
            raise ValidationError("Documents cannot be added to a deleted application.")

    def save(self, *args, **kwargs):
        if self.file and not self.original_name:
            self.original_name = self.file.name.rsplit("/", 1)[-1][:255]
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.original_name} — {self.application.application_number}"
