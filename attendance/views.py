"""
Attendance views - Mark and view attendance
FIXED:
  - notify_absences moved outside transaction.atomic() so a notification
    failure can no longer roll back saved attendance records.
"""
from datetime import date, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.core.exceptions import PermissionDenied

from .models import AttendanceSession, AttendanceRecord
from .forms import AttendanceSessionForm
from academics.models import ClassSection, Student
from schools.models import SchoolUser
from core.utils import export_to_excel, export_to_csv, get_default_school
from notifications.utils import log_activity



SCHOOL_WIDE_ATTENDANCE_ROLES = ['headmaster', 'admin', 'secretary', 'senior']
ATTENDANCE_ROLES = SCHOOL_WIDE_ATTENDANCE_ROLES + ['teacher']


def get_attendance_membership(request, school):
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not school_user or school_user.role not in ATTENDANCE_ROLES:
        raise PermissionDenied("You do not have permission to access attendance.")
    return school_user


def classes_for_attendance(school, school_user):
    if school_user.role == 'teacher':
        return ClassSection.objects.filter(
            school=school,
            teacher_subjects__teacher=school_user
        ).distinct()
    return ClassSection.objects.filter(school=school)


@login_required
def attendance_home(request):
    school = get_default_school()
    school_user = get_attendance_membership(request, school)
    today = date.today()

    classes = classes_for_attendance(school, school_user)

    today_sessions = AttendanceSession.objects.filter(
        school=school, date=today
    ).select_related('class_section', 'marked_by__user')

    recent_sessions = AttendanceSession.objects.filter(
        school=school,
        date__gte=today - timedelta(days=7)
    ).select_related('class_section').order_by('-date')[:20]

    context = {
        'classes': classes,
        'today_sessions': today_sessions,
        'recent_sessions': recent_sessions,
        'today': today,
    }
    return render(request, 'attendance/attendance_home.html', context)


@login_required
def mark_attendance(request, class_id):
    school = get_default_school()
    school_user = get_attendance_membership(request, school)
    class_section = get_object_or_404(ClassSection, id=class_id, school=school)
    allowed_classes = classes_for_attendance(school, school_user)
    if not allowed_classes.filter(id=class_section.id).exists():
        raise PermissionDenied("You do not have permission to mark this class.")

    selected_date = request.GET.get('date', str(date.today()))
    try:
        selected_date = date.fromisoformat(selected_date)
    except ValueError:
        selected_date = date.today()

    session, created = AttendanceSession.objects.get_or_create(
        class_section=class_section,
        date=selected_date,
        defaults={'school': school, 'marked_by': school_user}
    )

    students = Student.objects.filter(
        current_class=class_section, school=school, is_active=True
    ).select_related('user').order_by('user__last_name', 'user__first_name')

    existing = {r.student_id: r for r in session.records.all()}

    if request.method == 'POST':
        # FIX: keep the atomic block only for DB writes.
        # notify_absences is outside so a notification error never
        # rolls back attendance that was already saved.
        absent_students = []
        with transaction.atomic():
            for student in students:
                status = request.POST.get(f'status_{student.id}', '')
                notes = request.POST.get(f'notes_{student.id}', '')
                if status:
                    AttendanceRecord.objects.update_or_create(
                        session=session,
                        student=student,
                        defaults={'status': status, 'notes': notes}
                    )
                    if status == 'absent':
                        absent_students.append(student)

            session.is_finalized = True
            session.marked_by = school_user
            session.save()

        # FIX: notifications run after commit, failure is non-fatal
        try:
            from notifications.utils import notify_absences
            notify_absences(school, session, absent_students)
        except Exception as e:
            # Log but don't surface to user — attendance is already saved
            import logging
            logging.getLogger(__name__).warning(
                f'notify_absences failed for session {session.id}: {e}'
            )

        messages.success(request, f'Attendance saved for {class_section} on {selected_date}.')
        log_activity(school, request.user, 'marked attendance', 'AttendanceSession', session.pk, f"Marked attendance for {class_section} on {selected_date}")
        return redirect('attendance:home')

    student_records = []
    for s in students:
        student_records.append({
            'student': s,
            'record': existing.get(s.id),
        })

    context = {
        'class_section': class_section,
        'session': session,
        'student_records': student_records,
        'selected_date': selected_date,
        'is_finalized': session.is_finalized,
    }
    return render(request, 'attendance/mark_attendance.html', context)


@login_required
def attendance_report(request):
    school = get_default_school()
    school_user = get_attendance_membership(request, school)
    class_id = request.GET.get('class')
    try:
        month = int(request.GET.get('month', date.today().month))
        year = int(request.GET.get('year', date.today().year))
    except (TypeError, ValueError):
        month = date.today().month
        year = date.today().year

    classes = classes_for_attendance(school, school_user)
    sessions = AttendanceSession.objects.filter(
        school=school,
        date__month=month,
        date__year=year,
        class_section__in=classes,
    ).select_related('class_section').order_by('class_section__class_level__order', 'class_section__section_name', 'date')
    students = Student.objects.filter(
        school=school, is_active=True, current_class__in=classes
    ).select_related('user', 'current_class').order_by('current_class__class_level__order', 'current_class__section_name', 'user__last_name')
    matrix = {}
    selected_class = None

    if class_id:
        selected_class = get_object_or_404(classes, id=class_id)
        sessions = sessions.filter(class_section=selected_class).order_by('date')
        students = students.filter(current_class=selected_class).order_by('user__last_name', 'user__first_name')

    records = AttendanceRecord.objects.filter(
        session__in=sessions,
        student__in=students,
    ).select_related('student', 'session')
    for rec in records:
        matrix.setdefault(rec.student_id, {})[rec.session_id] = rec.status

    student_percentages = {}
    sessions_list = list(sessions)
    for student in students:
        relevant_sessions = [
            session for session in sessions_list
            if selected_class or session.class_section_id == student.current_class_id
        ]
        statuses = [
            matrix.get(student.id, {}).get(session.id)
            for session in relevant_sessions
        ]
        marked = [status for status in statuses if status]
        present = [status for status in marked if status == 'present']
        student_percentages[student.id] = round((len(present) / len(marked)) * 100, 1) if marked else None

    context = {
        'classes': classes,
        'sessions': sessions,
        'students': students,
        'matrix': matrix,
        'student_percentages': student_percentages,
        'selected_class': selected_class.id if selected_class else None,
        'report_scope': str(selected_class) if selected_class else 'All Classes',
        'month': month,
        'year': year,
    }
    return render(request, 'attendance/attendance_report.html', context)


@login_required
def session_detail(request, session_id):
    school = get_default_school()
    get_attendance_membership(request, school)
    session = get_object_or_404(AttendanceSession, id=session_id, school=school)
    records = session.records.select_related('student__user').order_by('student__user__last_name')
    context = {'session': session, 'records': records, 'summary': session.get_summary()}
    return render(request, 'attendance/session_detail.html', context)


@login_required
def export_attendance(request, format='excel'):
    """Export attendance report to Excel or CSV"""
    school = get_default_school()
    school_user = get_attendance_membership(request, school)
    class_id = request.GET.get('class')
    try:
        month = int(request.GET.get('month', date.today().month))
        year = int(request.GET.get('year', date.today().year))
    except (TypeError, ValueError):
        month = date.today().month
        year = date.today().year

    classes = classes_for_attendance(school, school_user)
    sessions = AttendanceSession.objects.filter(
        school=school,
        date__month=month,
        date__year=year,
        class_section__in=classes,
    ).select_related('class_section').order_by('class_section__class_level__order', 'class_section__section_name', 'date')
    students = Student.objects.filter(
        current_class__in=classes, school=school, is_active=True
    ).select_related('user', 'current_class').order_by('current_class__class_level__order', 'current_class__section_name', 'user__last_name')

    if class_id:
        class_section = get_object_or_404(classes, id=class_id)
        sessions = sessions.filter(class_section=class_section).order_by('date')
        students = students.filter(current_class=class_section).order_by('user__last_name', 'user__first_name')
        report_name = str(class_section).replace(' ', '_')
    else:
        report_name = 'all_classes'

    records = AttendanceRecord.objects.filter(session__in=sessions, student__in=students)
    matrix = {}
    for rec in records:
        matrix.setdefault(rec.student_id, {})[rec.session_id] = rec.status
    
    # Prepare headers
    headers = ['Class', 'Student', 'Admission No.']
    for session in sessions:
        header = session.date.strftime('%Y-%m-%d')
        if not class_id:
            header = f'{session.class_section} {header}'
        headers.append(header)
    headers.append('Attendance %')
    
    # Prepare data
    data = []
    for student in students:
        row = [
            str(student.current_class) if student.current_class else '-',
            student.user.get_full_name(),
            student.admission_number
        ]
        for session in sessions:
            row.append(matrix.get(student.id, {}).get(session.id, '-').upper())
        relevant_sessions = [
            session for session in sessions
            if class_id or session.class_section_id == student.current_class_id
        ]
        statuses = [
            matrix.get(student.id, {}).get(session.id)
            for session in relevant_sessions
        ]
        marked = [status for status in statuses if status]
        present = [status for status in marked if status == 'present']
        row.append(round((len(present) / len(marked)) * 100, 1) if marked else '-')
        data.append(row)
    
    filename = f"attendance_{report_name}_{year}_{month}.xlsx" if format == 'excel' else f"attendance_{report_name}_{year}_{month}.csv"
    
    if format == 'excel':
        return export_to_excel(data, headers, filename)
    else:
        return export_to_csv(data, headers, filename)
