"""
Reports models - PDF generation and report card templates
"""
from django.conf import settings
from django.db import models
from results.models import TermSummary, YearlyResult


class ReportCardTemplate(models.Model):
    """Customizable report card template for a school"""
    school = models.ForeignKey('schools.School', on_delete=models.CASCADE, related_name='report_templates')
    name = models.CharField(max_length=100)
    is_default = models.BooleanField(default=False)
    PAGE_SIZE_CHOICES = [('A4', 'A4'), ('LETTER', 'Letter'), ('LEGAL', 'Legal')]
    ORIENTATION_CHOICES = [('portrait', 'Portrait'), ('landscape', 'Landscape')]
    page_size = models.CharField(max_length=12, choices=PAGE_SIZE_CHOICES, default='A4')
    orientation = models.CharField(max_length=12, choices=ORIENTATION_CHOICES, default='portrait')
    accent_color = models.CharField(max_length=7, default='#2563EB')
    report_heading = models.CharField(max_length=120, default='STUDENT ACADEMIC REPORT')
    footer_text = models.CharField(max_length=240, blank=True, default='Powered by AcademiaLink')
    show_admission_number = models.BooleanField(default=True)
    show_gender = models.BooleanField(default=True)
    show_subject_position = models.BooleanField(default=True)
    show_grade = models.BooleanField(default=True)
    show_teacher_comment_column = models.BooleanField(default=True)
    show_total_marks = models.BooleanField(default=True)
    show_average = models.BooleanField(default=True)
    show_overall_grade = models.BooleanField(default=True)
    show_signatures = models.BooleanField(default=True)

    # Header configuration
    show_logo = models.BooleanField(default=True)
    show_school_name = models.BooleanField(default=True)
    show_motto = models.BooleanField(default=True)
    show_address = models.BooleanField(default=True)

    # Content configuration
    show_attendance = models.BooleanField(default=True)
    show_class_position = models.BooleanField(default=True)
    show_teacher_comments = models.BooleanField(default=True)
    show_headmaster_comment = models.BooleanField(default=True)

    # Signature configuration
    headmaster_signature = models.ImageField(upload_to='signatures/', blank=True, null=True)
    headmaster_name = models.CharField(max_length=200, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} - {self.school.name}"


class GeneratedReport(models.Model):
    """Track generated PDF reports"""
    REPORT_TYPE_CHOICES = [
        ('term', 'Term Report'),
        ('yearly', 'Yearly Report'),
        ('transcript', 'Transcript'),
    ]

    term_summary = models.ForeignKey(TermSummary, on_delete=models.CASCADE, null=True, blank=True)
    yearly_result = models.ForeignKey(YearlyResult, on_delete=models.CASCADE, null=True, blank=True)
    report_type = models.CharField(max_length=20, choices=REPORT_TYPE_CHOICES)

    pdf_file = models.FileField(upload_to='reports/%Y/%m/')
    generated_by = models.ForeignKey('schools.SchoolUser', on_delete=models.SET_NULL, null=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    download_count = models.IntegerField(default=0)

    def __str__(self):
        return f"{self.report_type} - {self.generated_at}"


class ReportDefinition(models.Model):
    """A reusable, school-owned report configuration for the Report Builder."""
    REPORT_TYPES = [
        ('students', 'Student Register'),
        ('attendance', 'Attendance Register'),
        ('fee_invoices', 'Fee Invoice Register'),
        ('results', 'Academic Results Register'),
        ('fee_payments', 'Fee Payments Register'),
        ('transport_allocations', 'Transport Allocation Register'),
        ('hostel_residents', 'Hostel Resident Register'),
        ('inventory_assets', 'Inventory & Assets Register'),
        ('inventory_stocktakes', 'Physical Stocktake Variance Register'),
        ('library_copies', 'Library Copy Register'),
        ('library_loans', 'Library Circulation Register'),
        ('library_reservations', 'Library Reservations Register'),
        ('transport_runs', 'Daily Transport Run Register'),
        ('transport_maintenance', 'Vehicle Maintenance Register'),
        ('canteen_sales', 'Canteen Sales Register'),
        ('hostel_roll_calls', 'Hostel Roll Call Register'),
        ('hostel_leave_passes', 'Hostel Leave Pass Register'),
        ('hostel_visitors', 'Hostel Visitor Register'),
        ('hostel_inspections', 'Hostel Inspection Register'),
        ('lms_submissions', 'LMS Assignment Submissions'),
        ('lms_quiz_attempts', 'LMS Quiz Attempts'),
        ('discipline_cases', 'Restricted Discipline Case Register'),
        ('hr_employees', 'Restricted HR Employee Register'),
        ('hr_contracts', 'Restricted HR Contract Register'),
        ('hr_attendance', 'Restricted Staff Attendance Register'),
        ('hr_leave', 'Restricted Staff Leave Register'),
        ('hr_overtime', 'Restricted Staff Overtime Register'),
        ('hr_payroll', 'Restricted Payroll Component Register'),
        ('hr_loans', 'Restricted Employee Loan & Advance Register'),
    ]
    school = models.ForeignKey('schools.School', on_delete=models.CASCADE, related_name='saved_reports')
    name = models.CharField(max_length=120)
    report_type = models.CharField(max_length=30, choices=REPORT_TYPES)
    columns = models.JSONField(default=list)
    filters = models.JSONField(default=dict, blank=True)
    page_size = models.CharField(max_length=12, choices=[('A4', 'A4'), ('LETTER', 'Letter'), ('LEGAL', 'Legal')], default='A4')
    orientation = models.CharField(max_length=12, choices=[('portrait', 'Portrait'), ('landscape', 'Landscape')], default='landscape')
    accent_color = models.CharField(max_length=7, default='#2563EB')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_saved_report_name_per_school')
        ]

    def __str__(self):
        return f"{self.name} ({self.get_report_type_display()})"
