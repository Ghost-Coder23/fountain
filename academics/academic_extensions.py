"""Extended academic planning models for primary and secondary schools."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import SyncBaseModel, TenantManager
from schools.models import School, Campus
from academics.models import AcademicYear, ClassLevel, Subject, ClassSection, Student


class SubjectCombination(SyncBaseModel):
    STAGE_CHOICES = [
        ("primary", "Primary"),
        ("secondary", "Secondary"),
        ("both", "Primary and Secondary"),
        ("other", "Other"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="subject_combinations")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=30, blank=True)
    education_stage = models.CharField(max_length=20, choices=STAGE_CHOICES, default="secondary")
    description = models.TextField(blank=True)
    subjects = models.ManyToManyField(Subject, through="SubjectCombinationSubject", related_name="combinations")
    is_active = models.BooleanField(default=True)
    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["education_stage", "name"]
        constraints = [
            models.UniqueConstraint(fields=["school", "name"], name="unique_subject_combination_name"),
        ]

    def clean(self):
        super().clean()
        if self.pk and self.subjects.exclude(school_id=self.school_id).exists():
            raise ValidationError("All subjects in a combination must belong to this school.")

    def __str__(self):
        return self.name


class SubjectCombinationSubject(SyncBaseModel):
    combination = models.ForeignKey(SubjectCombination, on_delete=models.CASCADE, related_name="subject_links")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="combination_links")
    is_compulsory = models.BooleanField(default=True)
    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["combination", "subject"], name="unique_subject_in_combination"),
        ]

    def clean(self):
        super().clean()
        if self.combination_id and self.subject_id and self.combination.school_id != self.subject.school_id:
            raise ValidationError("The subject and combination must belong to the same school.")

    def __str__(self):
        return f"{self.combination.name}: {self.subject.name}"


class ClassSubjectOffering(SyncBaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="class_subject_offerings")
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE, related_name="subject_offerings")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="class_offerings")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="subject_offerings")
    combination = models.ForeignKey(SubjectCombination, on_delete=models.SET_NULL, null=True, blank=True, related_name="class_offerings")
    is_compulsory = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["class_section__class_level__order", "subject__name"]
        constraints = [
            models.UniqueConstraint(fields=["class_section", "subject", "academic_year"], name="unique_class_subject_offering"),
        ]

    def clean(self):
        super().clean()
        if self.class_section_id:
            if self.class_section.school_id != self.school_id:
                raise ValidationError("The class must belong to this school.")
            if self.class_section.academic_year_id != self.academic_year_id:
                raise ValidationError("The offering year must match the class year.")
            if self.academic_year_id and self.class_section.campus_id != self.academic_year.campus_id:
                raise ValidationError("The class and academic year must belong to the same campus.")
        if self.subject_id and self.subject.school_id != self.school_id:
            raise ValidationError("The subject must belong to this school.")
        if self.combination_id and self.combination.school_id != self.school_id:
            raise ValidationError("The combination must belong to this school.")

    def __str__(self):
        return f"{self.class_section} · {self.subject.name}"


class StudentAcademicHistory(SyncBaseModel):
    OUTCOME_CHOICES = [
        ("promoted", "Promoted"),
        ("repeated", "Repeated"),
        ("completed", "Completed"),
        ("transferred", "Transferred"),
        ("withdrawn", "Withdrawn"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="student_academic_history")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="academic_history")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name="student_history")
    class_section = models.ForeignKey(ClassSection, on_delete=models.PROTECT, related_name="student_history")
    outcome = models.CharField(max_length=20, choices=OUTCOME_CHOICES)
    effective_date = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="recorded_student_progressions")
    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-effective_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["student", "academic_year"], name="unique_student_academic_year_history"),
        ]

    def clean(self):
        super().clean()
        if self.student_id and self.student.school_id != self.school_id:
            raise ValidationError("The student must belong to this school.")
        if self.class_section_id and self.class_section.school_id != self.school_id:
            raise ValidationError("The historical class must belong to this school.")
        if self.academic_year_id and self.class_section_id and self.class_section.academic_year_id != self.academic_year_id:
            raise ValidationError("The history year must match the historical class year.")

    def __str__(self):
        return f"{self.student} · {self.academic_year.name} · {self.get_outcome_display()}"


class AcademicCalendarEvent(SyncBaseModel):
    EVENT_CHOICES = [
        ("holiday", "Holiday"),
        ("exam", "Examination"),
        ("meeting", "Meeting"),
        ("school_event", "School event"),
        ("deadline", "Deadline"),
        ("other", "Other"),
    ]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="academic_calendar_events")
    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, null=True, blank=True, related_name="academic_calendar_events")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="calendar_events")
    title = models.CharField(max_length=160)
    event_type = models.CharField(max_length=20, choices=EVENT_CHOICES, default="school_event")
    start_date = models.DateField()
    end_date = models.DateField()
    description = models.TextField(blank=True)
    all_day = models.BooleanField(default=True)
    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["start_date", "title"]

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError("The event end date cannot be before its start date.")
        if self.academic_year_id and self.school_id != self.academic_year.school_id:
            raise ValidationError("The academic year must belong to this school.")
        if self.campus_id and self.academic_year_id and self.campus_id != self.academic_year.campus_id:
            raise ValidationError("The event campus must match the academic year campus.")

    def __str__(self):
        return self.title
