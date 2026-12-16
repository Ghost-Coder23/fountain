from core.utils import get_default_school
"""
Reports views - PDF report card generation
"""
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, FileResponse
from django.conf import settings
from django.contrib import messages
from django.urls import reverse
from django.utils.text import Truncator, get_valid_filename
import os
import io
from xml.sax.saxutils import escape
from datetime import datetime

from reportlab.lib.pagesizes import A4, LETTER, legal, landscape, portrait
from reportlab.lib import colors
from reportlab.lib.units import inch, cm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from academics.models import Student, ClassSection
from results.models import Term, StudentResult
from results.services import PUBLISHED_STATUSES, get_term_summary
from .access import attachment_header, require_learner_report_access
from .models import ReportCardTemplate, GeneratedReport
from schools.models import SchoolUser, School, CampusUserAssignment


def _require_report_access(request, school, campus=None):
    if school is None:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('No school is selected.')
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if not request.user.is_superuser and membership is None:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('You do not have access to this school\'s reports.')
    if not request.user.is_superuser and membership.role not in {'admin', 'headmaster'} and campus is None:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('A campus assignment is required to access this report.')
    if campus is not None and not request.user.is_superuser and membership.role not in {'admin', 'headmaster'}:
        allowed = CampusUserAssignment.objects.filter(school_user=membership, campus=campus, is_active=True).exists()
        if not allowed:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied('You do not have access to this campus\'s reports.')
    return membership


def get_grade_color(grade):
    colors_map = {
        'A': colors.HexColor('#16a34a'),
        'B': colors.HexColor('#2563eb'),
        'C': colors.HexColor('#d97706'),
        'D': colors.HexColor('#dc2626'),
        'F': colors.HexColor('#7f1d1d'),
    }
    return colors_map.get(grade[0] if grade else 'F', colors.gray)


@login_required
def generate_report_card(request, student_id, term_id):
    school = get_default_school()
    student = get_object_or_404(Student, id=student_id, school=school)
    term = get_object_or_404(Term, id=term_id, academic_year__school=school)
    school_user = require_learner_report_access(request, school, student, _require_report_access)
    return build_report_card(school, student, term, school_user)


def build_report_card(school, student, term, school_user):
    """Return one learner's report card as a PDF download. Callers authorise access."""
    results = StudentResult.objects.filter(
        student=student,
        term=term,
        status__in=['approved', 'locked']
    ).select_related(
        'subject', 'class_section__class_level', 'class_section__academic_year', 'class_section__class_teacher',
    ).prefetch_related('components__component').order_by('subject__name')

    summary = get_term_summary(student, term)
    # The class the marks were earned in, which is not the current class once
    # a student has been promoted.
    first_result = results.first()
    class_section = first_result.class_section if first_result else student.current_class

    template = ReportCardTemplate.objects.filter(school=school, is_default=True).first()

    buffer = io.BytesIO()
    page_sizes = {'A4': A4, 'LETTER': LETTER, 'LEGAL': legal}
    page_size = page_sizes.get(template.page_size, A4) if template else A4
    page_size = landscape(page_size) if template and template.orientation == 'landscape' else portrait(page_size)
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        rightMargin=1.5*cm,
        leftMargin=1.5*cm,
        topMargin=1.5*cm,
        bottomMargin=1.5*cm
    )

    story = []
    styles = getSampleStyleSheet()

    # School theme color
    theme_hex = (template.accent_color if template else '') or school.theme_color or '#4F46E5'
    theme_color = colors.HexColor(theme_hex)

    title_style = ParagraphStyle('SchoolTitle', parent=styles['Title'],
        fontSize=18, textColor=theme_color, alignment=TA_CENTER, spaceAfter=2)
    subtitle_style = ParagraphStyle('Subtitle', parent=styles['Normal'],
        fontSize=10, alignment=TA_CENTER, spaceAfter=2, textColor=colors.HexColor('#6b7280'))
    heading_style = ParagraphStyle('Heading', parent=styles['Normal'],
        fontSize=11, fontName='Helvetica-Bold', textColor=theme_color, spaceAfter=4)
    normal_style = ParagraphStyle('Normal2', parent=styles['Normal'], fontSize=9)
    center_style = ParagraphStyle('Center', parent=styles['Normal'], fontSize=9, alignment=TA_CENTER)

    # Header
    if not template or template.show_school_name:
        story.append(Paragraph(escape(school.name.upper()), title_style))
    if (not template or template.show_motto) and school.motto:
        story.append(Paragraph(f'"{escape(school.motto)}"', subtitle_style))
    if (not template or template.show_address) and school.address:
        story.append(Paragraph(escape(school.address), subtitle_style))
    story.append(HRFlowable(width="100%", thickness=2, color=theme_color))
    story.append(Spacer(1, 0.3*cm))

    report_title = ParagraphStyle('ReportTitle', parent=styles['Normal'],
        fontSize=13, fontName='Helvetica-Bold', alignment=TA_CENTER, spaceAfter=6)
    story.append(Paragraph(escape(template.report_heading) if template else 'STUDENT ACADEMIC REPORT CARD', report_title))
    story.append(Paragraph(escape(f'{term.name} — {term.academic_year.name}'), center_style))
    story.append(Spacer(1, 0.4*cm))

    # Student info table
    full_name = escape(student.user.get_full_name())
    class_name = escape(str(class_section)) if class_section else 'N/A'
    position_str = f"{summary.class_position}" if summary and summary.class_position else 'N/A'
    average_str = f"{summary.average:.1f}%" if summary else 'N/A'

    info_data = [
        [Paragraph('<b>Student Name:</b>', normal_style), Paragraph(full_name, normal_style),
         Paragraph('<b>Admission No:</b>', normal_style), Paragraph(escape(student.admission_number), normal_style)],
        [Paragraph('<b>Class:</b>', normal_style), Paragraph(class_name, normal_style),
         Paragraph('<b>Gender:</b>', normal_style), Paragraph(student.get_gender_display(), normal_style)],
        [Paragraph('<b>Class Position:</b>', normal_style), Paragraph(position_str, normal_style),
         Paragraph('<b>Average Score:</b>', normal_style), Paragraph(average_str, normal_style)],
    ]

    info_table = Table(info_data, colWidths=[3.5*cm, 6*cm, 3.5*cm, 5*cm])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f9fafb')),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e5e7eb')),
        ('PADDING', (0, 0), (-1, -1), 5),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.HexColor('#f9fafb'), colors.white]),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 0.4*cm))

    # Results table
    story.append(Paragraph('ACADEMIC PERFORMANCE', heading_style))

    component_grading = school.grading_system in {'multiple_components', 'subject_specific'}
    ca_weight = float(school.ca_weight) if school.grading_system == 'custom_weights' else 30.0
    exam_weight = float(school.exam_weight) if school.grading_system == 'custom_weights' else 70.0
    # Paragraphs ignore the table's TEXTCOLOR, so the white has to be set here.
    header_style = ParagraphStyle('TableHeader', parent=center_style, textColor=colors.white)
    result_header = [Paragraph('<b>Subject</b>', ParagraphStyle('TableHeaderLeft', parent=header_style, alignment=TA_LEFT))]
    if component_grading:
        result_header.append(Paragraph('<b>Assessment Components</b>', header_style))
    else:
        result_header.extend([
            Paragraph(f'<b>CA ({ca_weight:g}%)</b>', header_style),
            Paragraph(f'<b>Exam ({exam_weight:g}%)</b>', header_style),
        ])
    result_header.append(Paragraph('<b>Total</b>', header_style))
    if not template or template.show_grade:
        result_header.append(Paragraph('<b>Grade</b>', header_style))
    if not template or template.show_subject_position:
        result_header.append(Paragraph('<b>Position</b>', header_style))
    if not template or template.show_teacher_comment_column:
        result_header.append(Paragraph('<b>Remark</b>', header_style))

    result_rows = [result_header]
    for r in results:
        row = [Paragraph(escape(r.subject.name), normal_style)]
        if component_grading:
            component_lines = [
                f"{escape(item.component.name)}: {item.score:.1f} ({item.component.weight:g}%)"
                for item in r.components.all()
            ]
            row.append(Paragraph('<br/>'.join(component_lines) if component_lines else '-', normal_style))
        else:
            row.extend([
                Paragraph(f'{r.continuous_assessment:.1f}', center_style),
                Paragraph(f'{r.exam_score:.1f}', center_style),
            ])
        row.append(Paragraph(f'{r.total_score:.1f}', center_style))
        if not template or template.show_grade:
            row.append(Paragraph(escape(r.grade) or '-', center_style))
        if not template or template.show_subject_position:
            row.append(Paragraph(str(r.position) if r.position else '-', center_style))
        if not template or template.show_teacher_comment_column:
            row.append(Paragraph(escape(Truncator(r.teacher_comment).chars(200)) or '-', normal_style))
        result_rows.append(row)

    available_width = page_size[0] - doc.leftMargin - doc.rightMargin
    column_weights = [2.2] + ([3.0] if component_grading else [1.0, 1.0]) + [0.9]
    if not template or template.show_grade:
        column_weights.append(0.9)
    if not template or template.show_subject_position:
        column_weights.append(1.1)
    if not template or template.show_teacher_comment_column:
        column_weights.append(2.6)
    results_table = Table(
        result_rows,
        colWidths=[available_width * weight / sum(column_weights) for weight in column_weights],
        repeatRows=1,
    )
    results_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), theme_color),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e5e7eb')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
        ('PADDING', (0, 0), (-1, -1), 5),
        ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(results_table)
    story.append(Spacer(1, 0.4*cm))

    # Summary section
    if summary:
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor('#e5e7eb')))
        story.append(Spacer(1, 0.2*cm))

        summary_row = []
        if not template or template.show_total_marks:
            summary_row.extend([Paragraph('<b>Total Marks:</b>', normal_style), Paragraph(f'{summary.total_marks:.1f}', normal_style)])
        if not template or template.show_average:
            summary_row.extend([Paragraph('<b>Average:</b>', normal_style), Paragraph(f'{summary.average:.1f}%', normal_style)])
        if not template or template.show_overall_grade:
            summary_row.extend([Paragraph('<b>Overall Grade:</b>', normal_style), Paragraph(escape(summary.overall_grade) or '-', normal_style)])
        summary_data = [summary_row] if summary_row else []
        if (not template or template.show_attendance) and summary.attendance_days:
            story.append(Paragraph(f'<b>Attendance:</b> {summary.attendance_days} days', normal_style))

        sum_table = Table(summary_data, colWidths=[(page_size[0] - doc.leftMargin - doc.rightMargin) / max(len(summary_data[0]), 1)] * len(summary_data[0])) if summary_data else None
        if sum_table:
            sum_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#eff6ff')),
            ('BOX', (0, 0), (-1, -1), 0.5, theme_color),
            ('PADDING', (0, 0), (-1, -1), 6),
        ]))
            story.append(sum_table)
            story.append(Spacer(1, 0.3*cm))

        if (not template or template.show_headmaster_comment) and summary.headmaster_comment:
            story.append(Paragraph('<b>Headmaster\'s Comment:</b>', heading_style))
            story.append(Paragraph(escape(summary.headmaster_comment), normal_style))
            story.append(Spacer(1, 0.3*cm))

    # Signature section
    if not template or template.show_signatures:
        story.append(Spacer(1, 0.5*cm))

    # Try to find class teacher and headmaster signatures
    class_teacher_sig = None
    headmaster_sig = None

    if class_section and class_section.class_teacher:
        if class_section.class_teacher.signature:
            try:
                sig_path = class_section.class_teacher.signature.path
                if os.path.exists(sig_path):
                    class_teacher_sig = Image(sig_path, width=2.5*cm, height=1.2*cm)
            except Exception:
                pass

    headmaster = SchoolUser.objects.filter(school=school, role='headmaster', is_active=True).first()
    if headmaster and headmaster.signature:
        try:
            sig_path = headmaster.signature.path
            if os.path.exists(sig_path):
                headmaster_sig = Image(sig_path, width=2.5*cm, height=1.2*cm)
        except Exception:
            pass

    sig_row_1 = [
        class_teacher_sig if class_teacher_sig else Paragraph('_____________________', center_style),
        headmaster_sig if headmaster_sig else Paragraph('_____________________', center_style)
    ]

    sig_data = [
        sig_row_1,
        [Paragraph("Class Teacher's Signature", center_style), Paragraph("Headmaster's Signature", center_style)],
    ]

    if template and template.headmaster_name:
        sig_data.append(['', Paragraph(f'<b>{escape(template.headmaster_name)}</b>', center_style)])
    elif headmaster:
        sig_data.append(['', Paragraph(f'<b>{escape(headmaster.user.get_full_name())}</b>', center_style)])

    sig_table = Table(sig_data, colWidths=[9*cm, 9*cm])
    sig_table.setStyle(TableStyle([
        ('PADDING', (0, 0), (-1, -1), 4),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    if not template or template.show_signatures:
        story.append(sig_table)

    # Footer
    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor('#e5e7eb')))
    footer_style = ParagraphStyle('Footer', parent=styles['Normal'], fontSize=7,
        textColor=colors.HexColor('#9ca3af'), alignment=TA_CENTER)
    footer_text = template.footer_text if template else 'Powered by AcademiaLink'
    story.append(Paragraph(f'Generated on {datetime.now().strftime("%d %B %Y")} | {escape(school.name)} | {escape(footer_text)}', footer_style))

    doc.build(story)
    buffer.seek(0)

    if summary:
        # Keep one copy per learner and term. Admission numbers can contain
        # characters such as "/", which are not allowed in a file name.
        file_name = f"reports/{get_valid_filename(f'report_{student.admission_number}_{term.id}.pdf')}"
        if default_storage.exists(file_name):
            default_storage.delete(file_name)
        file_name = default_storage.save(file_name, ContentFile(buffer.getvalue()))
        GeneratedReport.objects.update_or_create(
            term_summary=summary,
            report_type='term',
            defaults={'pdf_file': file_name, 'generated_by': school_user},
        )

    response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
    response['Content-Disposition'] = attachment_header(
        f'{student.user.get_full_name()}_{term.name}_Report.pdf'
    )
    return response


@login_required
def download_report(request, pk):
    report = get_object_or_404(GeneratedReport, pk=pk)
    report_school = (
        report.term_summary.student.school if report.term_summary_id
        else report.yearly_result.student.school if report.yearly_result_id
        else None
    )
    report_campus = None
    if report.term_summary_id and report.term_summary.student.current_class_id:
        report_campus = report.term_summary.student.current_class.campus
    elif report.yearly_result_id and report.yearly_result.student.current_class_id:
        report_campus = report.yearly_result.student.current_class.campus
    _require_report_access(request, report_school, report_campus)
    report.download_count += 1
    report.save()
    return FileResponse(open(report.pdf_file.path, 'rb'), content_type='application/pdf')


@login_required
def generate_class_reports(request, class_id, term_id):
    """Generate reports for all students in a class as a zip"""
    import zipfile
    school = get_default_school()
    class_section = get_object_or_404(ClassSection, id=class_id, school=school)
    term = get_object_or_404(Term, id=term_id, academic_year__school=school)
    school_user = _require_report_access(request, school, class_section.campus)
    # Everyone with published marks in this class, including students who have
    # since moved up to another one.
    students = Student.objects.filter(
        school=school, results__class_section=class_section, results__term=term,
        results__status__in=PUBLISHED_STATUSES,
    ).select_related('user').distinct().order_by('user__last_name', 'user__first_name')
    if not students:
        messages.warning(request, f"There are no approved results for {class_section} in {term.name} yet.")
        return redirect(f"{reverse('results:class_results')}?class={class_section.pk}&term={term.pk}")

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w') as zf:
        for student in students:
            # Re-use the single-student generation logic
            pdf_response = build_report_card(school, student, term, school_user)
            # The admission number keeps students with the same name apart.
            name = get_valid_filename(
                f"{student.user.get_full_name()}_{student.admission_number}_{term.name}.pdf"
            )
            zf.writestr(name, pdf_response.content)

    response = HttpResponse(zip_buffer.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = attachment_header(f'{class_section}_{term.name}_Reports.zip')
    return response
