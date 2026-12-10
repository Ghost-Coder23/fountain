"""
Attendance models - Daily attendance tracking
"""
from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from academics.models import Student, ClassSection
from schools.models import School, SchoolUser
from core.models import TenantManager, SyncBaseModel


class AttendanceSession(SyncBaseModel):
    """A single attendance-taking session for a class on a given date"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='attendance_sessions')
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE, related_name='attendance_sessions')
    date = models.DateField(default=timezone.now)
    marked_by = models.ForeignKey(SchoolUser, on_delete=models.SET_NULL, null=True, related_name='attendance_sessions')
    is_finalized = models.BooleanField(default=False)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ['class_section', 'date']
        ordering = ['-date']

    def clean(self):
        super().clean()
        if self.class_section_id and self.school_id and self.class_section.school_id != self.school_id:
            raise ValidationError({"class_section": "Class must belong to this school."})
        if self.marked_by_id and self.school_id and self.marked_by.school_id != self.school_id:
            raise ValidationError({"marked_by": "Attendance marker must belong to this school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.class_section} - {self.date}"

    def get_summary(self):
        records = self.records.all()
        total = records.count()
        present = records.filter(status='present').count()
        absent = records.filter(status='absent').count()
        late = records.filter(status='late').count()
        excused = records.filter(status='excused').count()
        pct = round(((present + late) / total) * 100, 1) if total > 0 else 0
        return {
            'total': total, 'present': present, 'absent': absent,
            'late': late, 'excused': excused, 'percentage': pct,
        }


class AttendanceRecord(SyncBaseModel):
    STATUS_CHOICES = [
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('late', 'Late'),
        ('excused', 'Excused'),
    ]

    session = models.ForeignKey(AttendanceSession, on_delete=models.CASCADE, related_name='records')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendance_records')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='present')
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = ['session', 'student']
        ordering = ['student__user__last_name']

    def clean(self):
        super().clean()
        if self.session_id and self.student_id:
            if self.session.school_id != self.student.school_id:
                raise ValidationError({"student": "Student and attendance register must belong to the same school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student} - {self.session.date} - {self.status}"
