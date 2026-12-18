from django.db import models
from django.db.models.signals import m2m_changed
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
from core.models import TenantManager, SyncBaseModel
from schools.models import School, Campus


class Subject(SyncBaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_subjects')
    academic_subject = models.OneToOneField(
        'academics.Subject', null=True, blank=True, on_delete=models.PROTECT,
        related_name='timetable_subject',
    )
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20)
    periods_per_week = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    color = models.CharField(max_length=7, default='#6366f1')  # hex color

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['name']
        unique_together = ['school', 'code']

    def clean(self):
        super().clean()
        if self.academic_subject_id and self.academic_subject.school_id != self.school_id:
            raise ValidationError({'academic_subject': 'The subject must belong to this school.'})
        if self.periods_per_week < 1:
            raise ValidationError({'periods_per_week': 'At least one period per week is required.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Teacher(SyncBaseModel):
    DAY_CHOICES = [
        (1, 'Monday'), (2, 'Tuesday'), (3, 'Wednesday'),
        (4, 'Thursday'), (5, 'Friday'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_teachers')
    name = models.CharField(max_length=100)
    email = models.EmailField()
    available_days = models.JSONField(default=list, blank=True)  # list of ints 1-5
    max_periods_per_day = models.PositiveIntegerField(default=6)
    subjects = models.ManyToManyField(Subject, blank=True, related_name='teachers')

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['name']
        unique_together = ['school', 'email']

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if not self.available_days:
            self.available_days = [1, 2, 3, 4, 5]
        if not isinstance(self.available_days, list) or any(day not in [1, 2, 3, 4, 5] for day in self.available_days):
            raise ValidationError({'available_days': 'Select valid weekdays (Monday to Friday).'})
        if self.max_periods_per_day < 1:
            raise ValidationError({'max_periods_per_day': 'Maximum periods per day must be at least one.'})
        if self.pk and self.subjects.exclude(school_id=self.school_id).exists():
            raise ValidationError({'subjects': 'A teacher can only be assigned subjects from the same school.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Classroom(SyncBaseModel):
    ROOM_TYPES = [
        ('standard', 'Standard'),
        ('lab', 'Laboratory'),
        ('computer', 'Computer Room'),
        ('hall', 'Assembly Hall'),
        ('library', 'Library'),
        ('gym', 'Gymnasium'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_classrooms')
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name='timetable_classrooms')
    room_name = models.CharField(max_length=100)
    capacity = models.PositiveIntegerField(default=30)
    room_type = models.CharField(max_length=20, choices=ROOM_TYPES, default='standard')

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['room_name']

    def clean(self):
        super().clean()
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({'campus': 'Classroom campus must belong to this school.'})
        if self.capacity < 1:
            raise ValidationError({'capacity': 'Classroom capacity must be at least one.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.room_name} ({self.get_room_type_display()})"


class SchoolClass(SyncBaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_classes')
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.PROTECT, related_name='timetable_classes')
    class_name = models.CharField(max_length=100)
    grade_level = models.PositiveIntegerField()
    section = models.CharField(max_length=10)
    class_teacher = models.ForeignKey(
        Teacher, null=True, blank=True, on_delete=models.SET_NULL, related_name='homeroom_classes'
    )

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['grade_level', 'section']
        verbose_name_plural = 'School Classes'

    def clean(self):
        super().clean()
        if self.campus_id and self.campus.school_id != self.school_id:
            raise ValidationError({'campus': 'Class campus must belong to this school.'})
        if self.class_teacher_id and self.class_teacher.school_id != self.school_id:
            raise ValidationError({'class_teacher': 'Class teacher must belong to this school.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.class_name


class Period(SyncBaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_periods')
    start_time = models.TimeField()
    end_time = models.TimeField()
    label = models.CharField(max_length=50)
    is_break = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['order', 'start_time']

    def clean(self):
        super().clean()
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': 'Period end time must be later than its start time.'})
        if self.school_id and self.start_time and self.end_time:
            overlapping = Period.objects.filter(
                school_id=self.school_id,
                start_time__lt=self.end_time,
                end_time__gt=self.start_time,
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError({
                    'start_time': 'This period overlaps another period or break. Timetable periods must not overlap.'
                })

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.label} ({self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')})"


class Timetable(SyncBaseModel):
    TERM_CHOICES = [
        ('term1', 'Term 1'), ('term2', 'Term 2'), ('term3', 'Term 3'),
        ('semester1', 'Semester 1'), ('semester2', 'Semester 2'),
        ('full_year', 'Full Year'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetables')
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name='timetables')
    academic_year = models.CharField(max_length=20)  # e.g. "2024/2025"
    term = models.CharField(max_length=20, choices=TERM_CHOICES)
    generated_by = models.CharField(max_length=50, null=True, blank=True)
    published = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.school_class} - {self.academic_year} {self.get_term_display()}"

    def clean(self):
        super().clean()
        if self.school_class_id and self.school_class.school_id != self.school_id:
            raise ValidationError({'school_class': 'Class must belong to this school.'})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def entry_count(self):
        return self.entries.count()


class TimetableEntry(SyncBaseModel):
    DAY_CHOICES = [
        (1, 'Monday'), (2, 'Tuesday'), (3, 'Wednesday'),
        (4, 'Thursday'), (5, 'Friday'),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='timetable_entries')
    timetable = models.ForeignKey(Timetable, on_delete=models.CASCADE, related_name='entries')
    day_of_week = models.IntegerField(choices=DAY_CHOICES)
    period = models.ForeignKey(Period, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    teacher = models.ForeignKey(Teacher, on_delete=models.CASCADE)
    classroom = models.ForeignKey(Classroom, on_delete=models.CASCADE)

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ['day_of_week', 'period__order']

    def clean(self):
        super().clean()
        if self.timetable_id and self.school_id and self.timetable.school_id != self.school_id:
            raise ValidationError({'timetable': 'Timetable must belong to this school.'})
        for field in ('period', 'subject', 'teacher', 'classroom'):
            related_id = getattr(self, f'{field}_id', None)
            if related_id and getattr(self, field).school_id != self.school_id:
                raise ValidationError({field: f'{field.title()} must belong to this school.'})
        if self.timetable_id and self.classroom_id:
            class_campus_id = self.timetable.school_class.campus_id
            if class_campus_id and self.classroom.campus_id != class_campus_id:
                raise ValidationError({'classroom': 'Classroom must belong to the timetable class campus.'})
        if self.timetable_id and self.day_of_week and self.period_id:
            duplicate = TimetableEntry.objects.filter(
                school_id=self.school_id, timetable_id=self.timetable_id,
                day_of_week=self.day_of_week, period_id=self.period_id,
            ).exclude(pk=self.pk)
            if duplicate.exists():
                raise ValidationError('This class already has an entry in that day and period.')

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return (
            f"{self.get_day_of_week_display()} | {self.period.label} | "
            f"{self.subject.name} - {self.teacher.name}"
        )


def validate_teacher_subject_school(sender, instance, action, pk_set, **kwargs):
    if action == 'pre_add' and pk_set:
        if Subject.objects.filter(pk__in=pk_set).exclude(school_id=instance.school_id).exists():
            raise ValidationError('A teacher can only be assigned subjects from the same school.')


m2m_changed.connect(
    validate_teacher_subject_school,
    sender=Teacher.subjects.through,
    dispatch_uid='timetable_validate_teacher_subject_school',
)


class TimetableGenerationRun(SyncBaseModel):
    """Auditable record of one coordinated timetable generation."""
    REVIEW_MODE_CHOICES = [
        ("manual", "Manual review"),
        ("ai", "AI-assisted review"),
        ("skip", "Skip review"),
    ]
    REVIEW_STATUS_CHOICES = [
        ("awaiting_choice", "Awaiting review choice"),
        ("manual_pending", "Manual review in progress"),
        ("completed", "Review completed"),
        ("skipped", "Review skipped"),
        ("failed", "Review failed"),
    ]

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="timetable_generation_runs")
    campus = models.ForeignKey(Campus, null=True, blank=True, on_delete=models.SET_NULL, related_name="timetable_generation_runs")
    academic_year = models.CharField(max_length=20)
    term = models.CharField(max_length=20, choices=Timetable.TERM_CHOICES)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="timetable_generation_runs")
    solver_backend = models.CharField(max_length=40, blank=True)
    solver_status = models.CharField(max_length=40, blank=True)
    solver_wall_time_seconds = models.FloatField(default=0)
    lessons_requested = models.PositiveIntegerField(default=0)
    entries_created = models.PositiveIntegerField(default=0)
    classes_scheduled = models.PositiveIntegerField(default=0)
    candidate_variables = models.PositiveIntegerField(default=0)
    validation_passed = models.BooleanField(default=False)
    validation_report = models.JSONField(default=list, blank=True)
    review_mode = models.CharField(max_length=12, choices=REVIEW_MODE_CHOICES, blank=True)
    review_status = models.CharField(max_length=20, choices=REVIEW_STATUS_CHOICES, default="awaiting_choice")
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="timetable_generation_reviews")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.school} {self.academic_year} {self.term} timetable generation"


class TimetableGenerationReview(SyncBaseModel):
    """Append-only review history for a generation run."""
    MODE_CHOICES = TimetableGenerationRun.REVIEW_MODE_CHOICES
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("completed", "Completed"),
        ("skipped", "Skipped"),
        ("failed", "Failed"),
    ]

    generation_run = models.ForeignKey(TimetableGenerationRun, on_delete=models.CASCADE, related_name="review_history")
    mode = models.CharField(max_length=12, choices=MODE_CHOICES)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES)
    summary = models.TextField(blank=True)
    findings = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="timetable_review_history")

    objects = TenantManager()
    tenant_objects = TenantManager()

    class Meta:
        ordering = ["created_at", "pk"]
