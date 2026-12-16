"""Attendance operations for AcademiaLink."""
import logging
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.utils import timezone

from academics.models import ClassSection, Student
from audittrail.services import record_event
from configcenter.services import get_effective_setting
from core.permissions import has_school_permission
from core.utils import export_to_csv, export_to_excel, get_default_school
from notifications.utils import log_activity
from schools.campus_services import get_accessible_campuses
from schools.models import SchoolUser
from .models import AttendanceRecord, AttendanceSession

logger = logging.getLogger(__name__)
SCHOOL_WIDE_ATTENDANCE_ROLES = ["headmaster", "admin", "secretary", "senior"]
ATTENDANCE_ROLES = SCHOOL_WIDE_ATTENDANCE_ROLES + ["teacher"]
VALID_STATUSES = {value for value, _label in AttendanceRecord.STATUS_CHOICES}


def _setting(key, school, campus=None, default=False):
    try:
        return get_effective_setting(key=key, school=school, campus=campus)[0]
    except Exception:
        # Keep attendance operational on older databases before settings are seeded.
        return default


def get_attendance_membership(request, school):
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not request.user.is_superuser and (
        not membership or membership.role not in ATTENDANCE_ROLES
    ):
        raise PermissionDenied("You do not have permission to access attendance.")
    return membership


def classes_for_attendance(school, school_user, user=None):
    classes = ClassSection.objects.filter(school=school).select_related(
        "campus", "class_level", "academic_year"
    )
    if school_user and school_user.role == "teacher":
        # A class teacher keeps the register even when they teach the class no subject.
        classes = classes.filter(
            Q(teacher_subjects__teacher=school_user) | Q(class_teacher=school_user)
        ).distinct()
    if user is not None and not user.is_superuser and school_user and school_user.role not in {"admin", "headmaster", "teacher"}:
        campus_ids = get_accessible_campuses(user, school).values_list("id", flat=True)
        classes = classes.filter(campus_id__in=campus_ids)
    return classes


def _can_correct_finalized(user, membership):
    return bool(user.is_superuser or (membership and membership.role in {"admin", "headmaster"}))


@login_required
def attendance_home(request):
    school = get_default_school()
    membership = get_attendance_membership(request, school)
    today = timezone.localdate()
    classes = classes_for_attendance(school, membership, request.user)
    # Last year's classes stay in the reports but no longer need a daily register.
    current_classes = classes.filter(academic_year__is_current=True)
    if current_classes.exists():
        classes = current_classes
    sessions = AttendanceSession.objects.filter(
        school=school, date=today, class_section__in=classes
    ).select_related("class_section", "class_section__campus", "marked_by__user")
    session_by_class = {str(item.class_section_id): item for item in sessions}
    class_cards = []
    marked_count = finalized_count = 0
    for class_section in classes:
        session = session_by_class.get(str(class_section.id))
        summary = session.get_summary() if session else {
            "total": 0, "present": 0, "absent": 0, "late": 0, "excused": 0, "percentage": 0
        }
        if session:
            marked_count += 1
            finalized_count += int(session.is_finalized)
        class_cards.append({
            "class_section": class_section, "session": session, "summary": summary,
            "student_count": Student.objects.filter(
                school=school, current_class=class_section, is_active=True
            ).count(),
        })
    recent_sessions = AttendanceSession.objects.filter(
        school=school, class_section__in=classes, date__gte=today - timedelta(days=7)
    ).select_related("class_section", "class_section__campus", "marked_by__user").order_by("-date", "-updated_at")[:12]
    context = {
        "today": today, "class_cards": class_cards, "recent_sessions": recent_sessions,
        "class_count": len(class_cards), "marked_count": marked_count,
        "finalized_count": finalized_count, "pending_count": max(len(class_cards) - finalized_count, 0),
        "total_students": Student.objects.filter(
            school=school, current_class__in=classes, is_active=True
        ).count(),
    }
    return render(request, "attendance/attendance_home.html", context)


@login_required
def mark_attendance(request, class_id):
    school = get_default_school()
    membership = get_attendance_membership(request, school)
    classes = classes_for_attendance(school, membership, request.user)
    class_section = get_object_or_404(classes, id=class_id)
    today = timezone.localdate()
    try:
        selected_date = date.fromisoformat(request.GET.get("date", str(today)))
    except (TypeError, ValueError):
        selected_date = today

    def refuse(message):
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"ok": False, "message": message}, status=400)
        messages.error(request, message)
        return redirect("attendance:home")

    if selected_date > today:
        return refuse("Attendance cannot be recorded for a future date.")
    session = AttendanceSession.objects.filter(
        class_section=class_section, date=selected_date
    ).first()
    allow_backdated = bool(_setting("attendance.allow_backdated_entry", school, class_section.campus, False))
    # Correcting a register that was already submitted is not a backdated entry.
    correcting = bool(session and _can_correct_finalized(request.user, membership))
    if selected_date < today and not allow_backdated and not correcting:
        return refuse("Backdated attendance is disabled. Ask a school administrator to enable it in Settings.")

    if session and session.school_id != school.pk:
        raise PermissionDenied("This register does not belong to this school.")

    students = Student.objects.filter(
        current_class=class_section, school=school, is_active=True
    ).select_related("user").order_by("user__last_name", "user__first_name")
    existing = {
        record.student_id: record for record in session.records.all()
    } if session else {}
    locked = bool(session and session.is_finalized and _setting(
        "attendance.lock_after_submission", school, class_section.campus, True
    ))
    can_correct = _can_correct_finalized(request.user, membership)
    correction_mode = bool(session and session.is_finalized and can_correct)

    if request.method == "POST":
        if locked and not can_correct:
            raise PermissionDenied("This attendance register is locked after submission.")
        reason = request.POST.get("reason", "").strip()
        if not students:
            return refuse("This class has no active students, so there is no register to submit.")
        submitted = []
        for student in students:
            status = request.POST.get(f"status_{student.id}", "").strip()
            if status not in VALID_STATUSES:
                error = f"Select a valid attendance status for {student.user.get_full_name()}."
                if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return JsonResponse({"ok": False, "message": error}, status=400)
                messages.error(request, error)
                return redirect(request.get_full_path())
            submitted.append((student, status, request.POST.get(f"notes_{student.id}", "").strip()[:200]))
        if correction_mode and len(reason) < 5:
            error = "Please provide a reason (at least 5 characters) for correcting a submitted register."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "message": error}, status=400)
            messages.error(request, error)
        else:
            absent_students = []
            changes = {}
            was_finalized = False
            with transaction.atomic():
                # A register is created only after a valid submission. Opening
                # the form or sending invalid data must not create empty sessions.
                if session is None:
                    session, _created = AttendanceSession.objects.get_or_create(
                        class_section=class_section,
                        date=selected_date,
                        defaults={"school": school, "marked_by": membership},
                    )
                if session.school_id != school.pk:
                    raise PermissionDenied("This register does not belong to this school.")
                was_finalized = session.is_finalized
                locked_now = bool(session.is_finalized and _setting(
                    "attendance.lock_after_submission", school, class_section.campus, True
                ))
                correction_mode_now = bool(session.is_finalized and can_correct)
                if locked_now and not can_correct:
                    raise PermissionDenied("This attendance register is locked after submission.")
                if correction_mode_now and len(reason) < 5:
                    error = "Please provide a reason (at least 5 characters) for correcting a submitted register."
                    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                        return JsonResponse({"ok": False, "message": error}, status=400)
                    messages.error(request, error)
                    return redirect(request.get_full_path())

                existing = {record.student_id: record for record in session.records.all()}
                for student, status, notes in submitted:
                    old = existing.get(student.id)
                    if old and (old.status != status or old.notes != notes):
                        changes[str(student.id)] = {
                            "student": student.user.get_full_name(),
                            "before": {"status": old.status, "notes": old.notes},
                            "after": {"status": status, "notes": notes},
                        }
                    elif not old:
                        changes[str(student.id)] = {
                            "student": student.user.get_full_name(),
                            "before": None, "after": {"status": status, "notes": notes},
                        }
                    AttendanceRecord.objects.update_or_create(
                        session=session, student=student,
                        defaults={"status": status, "notes": notes},
                    )
                    if status == "absent" and (not old or old.status != "absent"):
                        absent_students.append(student)
                session.is_finalized = True
                session.marked_by = membership
                session.save(update_fields=["is_finalized", "marked_by", "updated_at"])

            record_event(
                school=school, campus=class_section.campus, actor=request.user,
                action="update" if was_finalized else "create", module="attendance",
                summary=("Updated submitted attendance" if was_finalized else "Submitted attendance")
                    + f" · {class_section} · {selected_date}",
                obj=session, reason=reason, request=request, changes=changes,
            )
            try:
                from notifications.utils import notify_absences
                notify_absences(school, session, absent_students)
            except Exception:
                logger.exception("Attendance absence notifications failed for session %s", session.pk)
            try:
                log_activity(school, request.user, "corrected attendance" if was_finalized else "marked attendance",
                             "AttendanceSession", session.pk, f"{class_section} · {selected_date}")
            except Exception:
                logger.exception("Attendance activity logging failed for session %s", session.pk)
            success_message = f"Attendance {'updated' if was_finalized else 'submitted'} for {class_section}."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                from django.urls import reverse
                return JsonResponse({
                    "ok": True,
                    "message": success_message,
                    "session_id": str(session.pk),
                    "detail_url": reverse("attendance:session_detail", kwargs={"session_id": session.pk}),
                })
            messages.success(request, success_message)
            return redirect("attendance:session_detail", session_id=session.pk)

    student_records = [{"student": student, "record": existing.get(student.pk)} for student in students]
    context = {
        "class_section": class_section, "session": session, "student_records": student_records,
        "selected_date": selected_date, "is_finalized": bool(session and session.is_finalized),
        "locked": locked and not can_correct, "correction_mode": correction_mode,
        "statuses": AttendanceRecord.STATUS_CHOICES,
        "allow_backdated": allow_backdated, "today": today,
    }
    return render(request, "attendance/mark_attendance.html", context)


@login_required
def attendance_report(request):
    school = get_default_school()
    membership = get_attendance_membership(request, school)
    classes = classes_for_attendance(school, membership, request.user)
    class_id = request.GET.get("class")
    today = timezone.localdate()
    try:
        month = int(request.GET.get("month", today.month))
        year = int(request.GET.get("year", today.year))
        if month not in range(1, 13) or year not in range(2000, 2101):
            raise ValueError
    except (TypeError, ValueError):
        month, year = today.month, today.year
    sessions = AttendanceSession.objects.filter(
        school=school, date__month=month, date__year=year, class_section__in=classes
    ).select_related("class_section").order_by("class_section__class_level__order", "class_section__section_name", "date")
    students = Student.objects.filter(
        school=school, is_active=True, current_class__in=classes
    ).select_related("user", "current_class").order_by(
        "current_class__class_level__order", "current_class__section_name", "user__last_name"
    )
    selected_class = None
    if class_id:
        selected_class = get_object_or_404(classes, id=class_id)
        sessions = sessions.filter(class_section=selected_class).order_by("date")
        students = students.filter(current_class=selected_class)
    matrix = {}
    records = AttendanceRecord.objects.filter(
        session__in=sessions, student__in=students
    ).select_related("student", "session")
    for record in records:
        matrix.setdefault(record.student_id, {})[record.session_id] = record.status
    sessions_list = list(sessions)
    students_list = list(students)
    report_totals = {"present": 0, "absent": 0, "late": 0, "excused": 0}
    for record in records:
        if record.status in report_totals:
            report_totals[record.status] += 1
    student_percentages = {}
    for student in students_list:
        relevant = [item for item in sessions_list if item.class_section_id == student.current_class_id]
        statuses = [matrix.get(student.pk, {}).get(item.pk) for item in relevant]
        marked = [status for status in statuses if status]
        student_percentages[student.pk] = round(
            sum(status in {"present", "late"} for status in marked) / len(marked) * 100, 1
        ) if marked else None
    return render(request, "attendance/attendance_report.html", {
        "classes": classes, "sessions": sessions_list, "students": students_list,
        "matrix": matrix, "student_percentages": student_percentages,
        "selected_class": selected_class.id if selected_class else None,
        "report_scope": str(selected_class) if selected_class else "All Classes",
        "month": month, "year": year, "month_choices": [(1, "January"), (2, "February"), (3, "March"), (4, "April"), (5, "May"), (6, "June"), (7, "July"), (8, "August"), (9, "September"), (10, "October"), (11, "November"), (12, "December")], "report_totals": report_totals,
        "can_export": has_school_permission(request.user, "attendance", "export", school),
        "total_sessions": len(sessions_list), "total_students": len(students_list),
    })


@login_required
def session_detail(request, session_id):
    school = get_default_school()
    membership = get_attendance_membership(request, school)
    classes = classes_for_attendance(school, membership, request.user)
    session = get_object_or_404(
        AttendanceSession.objects.select_related("class_section", "class_section__campus", "marked_by__user"),
        id=session_id, school=school, class_section__in=classes,
    )
    records = session.records.select_related("student__user").order_by(
        "student__user__last_name", "student__user__first_name"
    )
    return render(request, "attendance/session_detail.html", {
        "session": session, "records": records, "summary": session.get_summary(),
        "can_correct": _can_correct_finalized(request.user, membership),
        "summary_cards": [("Present", session.get_summary()["present"], "success"), ("Absent", session.get_summary()["absent"], "danger"), ("Late", session.get_summary()["late"], "warning")],
    })


@login_required
def export_attendance(request, format="excel"):
    school = get_default_school()
    membership = get_attendance_membership(request, school)
    classes = classes_for_attendance(school, membership, request.user)
    today = timezone.localdate()
    try:
        month, year = int(request.GET.get("month", today.month)), int(request.GET.get("year", today.year))
        if month not in range(1, 13) or year not in range(2000, 2101):
            raise ValueError
    except (TypeError, ValueError):
        month, year = today.month, today.year
    sessions = list(AttendanceSession.objects.filter(
        school=school, date__month=month, date__year=year, class_section__in=classes
    ).select_related("class_section").order_by("date"))
    students = Student.objects.filter(
        current_class__in=classes, school=school, is_active=True
    ).select_related("user", "current_class").order_by(
        "current_class__class_level__order", "current_class__section_name", "user__last_name"
    )
    class_id = request.GET.get("class")
    if class_id:
        selected = get_object_or_404(classes, id=class_id)
        sessions = [item for item in sessions if item.class_section_id == selected.pk]
        students = students.filter(current_class=selected)
        report_name = str(selected).replace(" ", "_")
    else:
        report_name = "all_classes"
    records = AttendanceRecord.objects.filter(session__in=sessions, student__in=students)
    matrix = {}
    for record in records:
        matrix.setdefault(record.student_id, {})[record.session_id] = record.status
    headers = ["Class", "Student", "Admission No."] + [
        (f"{item.class_section} {item.date:%Y-%m-%d}" if not class_id else item.date.strftime("%Y-%m-%d"))
        for item in sessions
    ] + ["Attendance %"]
    data = []
    for student in students:
        relevant = [item for item in sessions if item.class_section_id == student.current_class_id]
        statuses = [matrix.get(student.pk, {}).get(item.pk) for item in relevant]
        marked = [status for status in statuses if status]
        pct = round(sum(status in {"present", "late"} for status in marked) / len(marked) * 100, 1) if marked else "-"
        data.append([
            str(student.current_class or "-"), student.user.get_full_name(), student.admission_number,
            *[matrix.get(student.pk, {}).get(item.pk, "-").upper() for item in sessions], pct,
        ])
    filename = f"attendance_{report_name}_{year}_{month}.xlsx" if format == "excel" else f"attendance_{report_name}_{year}_{month}.csv"
    return export_to_excel(data, headers, filename) if format == "excel" else export_to_csv(data, headers, filename)


@login_required
def student_attendance(request, student_id):
    """Read-only attendance history for the authenticated learner's own record."""
    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True, role="student"
    ).first()
    if membership is None:
        raise PermissionDenied("This attendance view is available to student accounts only.")
    student = get_object_or_404(
        Student.objects.select_related("user", "current_class"),
        pk=student_id, school=school, school_user=membership,
        is_active=True, is_deleted=False,
    )
    records = list(AttendanceRecord.objects.filter(
        student=student, session__school=school, session__is_finalized=True,
    ).select_related(
        "session", "session__class_section", "session__class_section__campus"
    ).order_by("-session__date")[:60])
    counts = {status: 0 for status, _label in AttendanceRecord.STATUS_CHOICES}
    for record in records:
        counts[record.status] = counts.get(record.status, 0) + 1
    marked = len(records)
    attended = counts.get("present", 0) + counts.get("late", 0)
    percentage = round(attended / marked * 100, 1) if marked else None
    return render(request, "attendance/parent_attendance.html", {
        "student": student, "attendance_records": records,
        "attendance_counts": counts, "attendance_total": marked,
        "attendance_percentage": percentage, "portal_role": "Student",
    })


@login_required
def parent_attendance(request, student_id):
    """Read-only attendance history for a learner explicitly linked to this parent."""
    from academics.models import ParentStudentLink

    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True, role="parent"
    ).first()
    if membership is None:
        raise PermissionDenied("This attendance view is available to parent accounts only.")

    link = ParentStudentLink.objects.filter(
        school=school, parent=membership, student_id=student_id,
        student__school=school, student__is_active=True, student__is_deleted=False,
    ).select_related(
        "student__user", "student__current_class", "student__current_class__campus"
    ).first()
    if link is None:
        raise PermissionDenied("This learner is not linked to your parent account.")

    student = link.student
    records = list(AttendanceRecord.objects.filter(
        student=student, session__school=school, session__is_finalized=True,
    ).select_related(
        "session", "session__class_section", "session__class_section__campus"
    ).order_by("-session__date")[:60])

    counts = {status: 0 for status, _label in AttendanceRecord.STATUS_CHOICES}
    for record in records:
        counts[record.status] = counts.get(record.status, 0) + 1
    marked = len(records)
    attended = counts.get("present", 0) + counts.get("late", 0)
    percentage = round(attended / marked * 100, 1) if marked else None

    return render(request, "attendance/parent_attendance.html", {
        "student": student,
        "attendance_records": records,
        "attendance_counts": counts,
        "attendance_total": marked,
        "attendance_percentage": percentage,
    })
