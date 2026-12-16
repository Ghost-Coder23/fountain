import io

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.utils import get_default_school
from schools.models import SchoolUser, CampusUserAssignment
from academics.models import Student
from results.models import StudentResult, Term
from .access import attachment_header, require_learner_report_access
from .forms import ReportCardTemplateForm
from .models import ReportCardTemplate


def _require_report_access(request, school, campus=None):
    if school is None:
        raise PermissionDenied("No school is selected.")
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if not request.user.is_superuser and membership is None:
        raise PermissionDenied("You do not have access to this school's reports.")
    if not request.user.is_superuser and membership.role not in {"admin", "headmaster"} and campus is None:
        raise PermissionDenied("A campus assignment is required to access this report.")
    if campus is not None and not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
        if not CampusUserAssignment.objects.filter(
            school_user=membership, campus=campus, is_active=True
        ).exists():
            raise PermissionDenied("You do not have access to this campus's reports.")
    return membership


@login_required
def export_student_results_excel(request, student_id, term_id):
    school = get_default_school()
    student = get_object_or_404(Student, pk=student_id, school=school)
    term = get_object_or_404(Term, pk=term_id, academic_year__school=school)
    require_learner_report_access(request, school, student, _require_report_access)
    results = StudentResult.objects.filter(
        student=student, term=term, status__in=['approved', 'locked']
    ).select_related('subject').prefetch_related('components__component').order_by('subject__name')

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Student Results"
    sheet.append([school.name])
    sheet.append(["Student", student.user.get_full_name(), "Admission No", student.admission_number])
    first_result = results.first()
    class_section = first_result.class_section if first_result else student.current_class
    sheet.append(["Class", str(class_section or "—"), "Term", term.name])
    sheet.append(["Academic Year", term.academic_year.name])
    sheet.append([])
    component_grading = school.grading_system in {'multiple_components', 'subject_specific'}
    ca_weight = float(school.ca_weight) if school.grading_system == 'custom_weights' else 30.0
    exam_weight = float(school.exam_weight) if school.grading_system == 'custom_weights' else 70.0
    headers = ["Subject", "Assessment Components"] if component_grading else [
        "Subject", f"CA ({ca_weight:g}%)", f"Exam ({exam_weight:g}%)"
    ]
    headers.extend(["Total", "Grade", "Position", "Teacher Comment"])
    sheet.append(headers)
    color = (school.theme_color or "#2563EB").lstrip("#")
    for cell in sheet[6]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=color)
        cell.alignment = Alignment(horizontal="center")
    for result in results:
        row = [result.subject.name]
        if component_grading:
            row.append("; ".join(
                f"{item.component.name}: {item.score:g} ({item.component.weight:g}%)"
                for item in result.components.all()
            ))
        else:
            row.extend([result.continuous_assessment, result.exam_score])
        row.extend([result.total_score, result.grade, result.position, result.teacher_comment])
        sheet.append(row)
    for column in sheet.columns:
        letter = get_column_letter(column[0].column)
        width = max(len(str(cell.value or "")) for cell in column) + 2
        sheet.column_dimensions[letter].width = min(max(width, 12), 42)
    sheet.freeze_panes = "A7"
    sheet.auto_filter.ref = f"A6:{get_column_letter(len(headers))}{sheet.max_row}"
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = attachment_header(
        f"{student.admission_number}_{term.name}_results.xlsx"
    )
    return response


def _require_report_admin(request, school):
    if school is None:
        raise PermissionDenied('No school is selected.')
    if not request.user.is_superuser and not request.user.school_memberships.filter(
        school=school, is_active=True, role__in=['admin', 'headmaster']
    ).exists():
        raise PermissionDenied('Only school administrators can manage report layouts.')


@login_required
def report_layouts(request):
    school = get_default_school()
    _require_report_admin(request, school)
    layouts = ReportCardTemplate.objects.filter(school=school).order_by("-is_default", "name")
    return render(request, "reports/layout_list.html", {"layouts": layouts})


@login_required
@require_http_methods(["GET", "POST"])
def report_layout_create(request):
    school = get_default_school()
    _require_report_admin(request, school)
    form = ReportCardTemplateForm(request.POST or None, request.FILES or None, school=school)
    if request.method == "POST" and form.is_valid():
        layout = form.save(commit=False)
        layout.school = school
        if layout.is_default:
            ReportCardTemplate.objects.filter(school=school, is_default=True).update(is_default=False)
        layout.save()
        messages.success(request, "Report layout saved.")
        return redirect("reports:layouts")
    return render(request, "reports/layout_form.html", {"form": form, "page_title": "Create report layout"})


@login_required
@require_http_methods(["GET", "POST"])
def report_layout_edit(request, pk):
    school = get_default_school()
    _require_report_admin(request, school)
    layout = get_object_or_404(ReportCardTemplate, pk=pk, school=school)
    form = ReportCardTemplateForm(request.POST or None, request.FILES or None, instance=layout, school=school)
    if request.method == "POST" and form.is_valid():
        layout = form.save()
        if layout.is_default:
            ReportCardTemplate.objects.filter(school=school, is_default=True).exclude(pk=layout.pk).update(is_default=False)
        messages.success(request, "Report layout updated.")
        return redirect("reports:layouts")
    return render(request, "reports/layout_form.html", {"form": form, "page_title": "Edit report layout"})


@login_required
def export_class_results_excel(request, class_id, term_id):
    """Export a class register of approved subject results to Excel."""
    from academics.models import ClassSection
    school = get_default_school()
    class_section = get_object_or_404(ClassSection, pk=class_id, school=school)
    _require_report_access(request, school, class_section.campus)
    term = get_object_or_404(
        Term, pk=term_id, academic_year__school=school,
        academic_year__campus=class_section.campus,
    )
    results = StudentResult.objects.filter(
        class_section=class_section, term=term,
        status__in=['approved', 'locked'],
    ).select_related('student__user', 'subject').prefetch_related('components__component').order_by(
        'student__user__last_name', 'subject__name'
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Class Results"
    sheet.append([school.name])
    sheet.append(["Class", str(class_section), "Term", term.name])
    sheet.append(["Academic Year", term.academic_year.name])
    sheet.append([])
    component_grading = school.grading_system in {'multiple_components', 'subject_specific'}
    ca_weight = float(school.ca_weight) if school.grading_system == 'custom_weights' else 30.0
    exam_weight = float(school.exam_weight) if school.grading_system == 'custom_weights' else 70.0
    headers = ["Admission No", "Student", "Subject"]
    headers.extend(["Assessment Components"] if component_grading else [
        f"CA ({ca_weight:g}%)", f"Exam ({exam_weight:g}%)"
    ])
    headers.extend(["Total", "Grade", "Position", "Comment"])
    sheet.append(headers)
    color = (school.theme_color or "#2563EB").lstrip("#")
    for cell in sheet[5]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=color)
        cell.alignment = Alignment(horizontal="center")
    for item in results:
        row = [item.student.admission_number, item.student.user.get_full_name(), item.subject.name]
        if component_grading:
            row.append("; ".join(
                f"{score.component.name}: {score.score:g} ({score.component.weight:g}%)"
                for score in item.components.all()
            ))
        else:
            row.extend([item.continuous_assessment, item.exam_score])
        row.extend([item.total_score, item.grade, item.position, item.teacher_comment])
        sheet.append(row)
    for column in sheet.columns:
        letter = get_column_letter(column[0].column)
        width = max(len(str(cell.value or "")) for cell in column) + 2
        sheet.column_dimensions[letter].width = min(max(width, 12), 42)
    sheet.freeze_panes = "A6"
    sheet.auto_filter.ref = f"A5:{get_column_letter(len(headers))}{sheet.max_row}"
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = attachment_header(f"{class_section}_{term.name}_results.xlsx")
    return response
