import json

from django.utils import timezone
from functools import wraps

from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from django.db.models import Count, Q
from django.db import IntegrityError, transaction

from core.middleware import get_current_school
from core.permissions import has_school_permission
from django.core.exceptions import PermissionDenied, ValidationError
from schools.models import SchoolUser, CampusUserAssignment, Campus

from .models import (
    Subject, Teacher, Classroom, SchoolClass,
    Period, Timetable, TimetableEntry, TimetableGenerationRun, TimetableGenerationReview
)
from .services.generator import generate_timetable, detect_conflicts, portal_email
from .services.schedule import current_period, slot_clash, timetables_in_force


def json_errors(view):
    """Answer bad input with a readable 400 instead of an error page."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except ValidationError as error:
            message = ' '.join(error.messages)
        except KeyError as error:
            message = f"{str(error.args[0]).replace('_id', '').replace('_', ' ').capitalize()} is required."
        except (TypeError, ValueError):
            message = 'Some of the values are not valid. Please check them and try again.'
        except IntegrityError:
            message = 'This record conflicts with one that already exists.'
        return JsonResponse({'error': message}, status=400)
    return wrapped


def _school_for_request(request, portal=False):
    school = getattr(request, 'school', None) or get_current_school()
    if school is None:
        raise PermissionDenied('No active school workspace is selected.')
    if request.user.is_superuser:
        return school
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None:
        raise PermissionDenied('You do not have access to this school workspace.')
    if not portal and membership.role in {'student', 'parent'}:
        # Drafts and staff details are not for families; they have their own page.
        raise PermissionDenied('Open your own timetable from your workspace.')
    return school


def _render(request, template, context):
    """Render a scheduling page with what this user may change on it."""
    def allowed(action):
        membership = SchoolUser.objects.select_related('custom_role').filter(
            user=request.user, school=_school_for_request(request), is_active=True
        ).first()
        role = membership.custom_role if membership and membership.custom_role_id else None
        # Custom roles without timetable rights of their own follow Academics.
        module = 'academics' if role and 'timetable' not in role.permissions else 'timetable'
        return has_school_permission(request.user, module, action)

    return render(request, template, {
        **context,
        'can_manage': allowed('create') and allowed('edit'),
        'can_delete': allowed('delete'),
        'can_publish': allowed('approve'),
        'can_ai_review': has_school_permission(request.user, 'ai', 'access', _school_for_request(request)),
    })


def _campuses_for_request(request, school):
    if request.user.is_superuser:
        return None
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership and membership.role in {"admin", "headmaster"}:
        return None
    campus_ids = CampusUserAssignment.objects.filter(
        school_user=membership, is_active=True
    ).values_list("campus_id", flat=True) if membership else []
    return Campus.objects.filter(school=school, is_active=True, pk__in=campus_ids)


def _campus_scoped(queryset, request, school, lookup):
    campuses = _campuses_for_request(request, school)
    return queryset if campuses is None else queryset.filter(**{f"{lookup}__in": campuses})


def _school_object(model, request, **filters):
    school = _school_for_request(request)
    queryset = model.objects.filter(school=school)
    campus_lookup = {
        SchoolClass: "campus",
        Classroom: "campus",
        Timetable: "school_class__campus",
        TimetableEntry: "timetable__school_class__campus",
    }.get(model)
    if campus_lookup:
        queryset = _campus_scoped(queryset, request, school, campus_lookup)
    return get_object_or_404(queryset, **filters)


# ─── Dashboard ─────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    if SchoolUser.objects.filter(
        user=request.user, school=_school_for_request(request, portal=True), is_active=True, role='student'
    ).exists():
        return redirect('timetable:student_timetable')
    school = _school_for_request(request)
    classrooms = _campus_scoped(Classroom.objects.filter(school=school), request, school, "campus")
    classes = _campus_scoped(SchoolClass.objects.filter(school=school), request, school, "campus")
    timetables = _campus_scoped(Timetable.objects.filter(school=school), request, school, "school_class__campus")
    stats = {
        'subjects': Subject.objects.filter(school=school).count(),
        'teachers': Teacher.objects.filter(school=school).count(),
        'classrooms': classrooms.count(),
        'classes': classes.count(),
        'periods': Period.objects.filter(school=school, is_break=False).count(),
        'timetables': timetables.count(),
        'published': timetables.filter(published=True).count(),
    }
    recent_timetables = (
        timetables.select_related('school_class', 'school_class__campus')
        .annotate(entry_count=Count('entries'))
        .order_by('-created_at')[:5]
    )
    return _render(request, 'timetable/dashboard.html', {
        'stats': stats,
        'recent_timetables': recent_timetables,
    })


# ─── Subjects ──────────────────────────────────────────────────────────────

def _sync_academic_subjects(school):
    """Keep timetable scheduling records mapped to the school's canonical subject catalogue."""
    from academics.models import Subject as AcademicSubject

    for source in AcademicSubject.objects.filter(school=school).order_by('pk'):
        target = Subject.objects.filter(school=school, academic_subject=source).first()
        if target is None:
            target = Subject.objects.filter(
                school=school, academic_subject__isnull=True, code=(source.code or f'A{source.pk}')[:20]
            ).first()
        if target is None:
            target = Subject.objects.filter(
                school=school, academic_subject__isnull=True, name__iexact=source.name
            ).first()
        code = (source.code or f'A{source.pk}')[:20]
        if target is None:
            Subject.objects.create(
                school=school, academic_subject=source, name=source.name,
                code=code, periods_per_week=1, color='#6366f1',
            )
            continue
        target.academic_subject = source
        target.name = source.name
        if not Subject.objects.filter(school=school, code=code).exclude(pk=target.pk).exists():
            target.code = code
        target.save()


@login_required
def subject_list(request):
    school = _school_for_request(request)
    _sync_academic_subjects(school)
    subjects = Subject.objects.filter(school=school, academic_subject__isnull=False).select_related('academic_subject')
    return _render(request, 'timetable/subjects.html', {'subjects': subjects})


@login_required
@require_http_methods(["POST"])
@json_errors
def subject_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    return JsonResponse({
        'error': 'Subjects are managed in Academics. Add the subject there, then it will appear here automatically.'
    }, status=400)


@login_required
@require_http_methods(["PUT"])
@json_errors
def subject_update(request, pk):
    subject = _school_object(Subject, request, pk=pk)
    data = json.loads(request.body)
    if not set(data) <= {'periods_per_week', 'color'}:
        return JsonResponse({
            'error': 'Subject details are managed in the Academics module.'
        }, status=400)
    subject.periods_per_week = int(data.get('periods_per_week', subject.periods_per_week))
    subject.color = data.get('color', subject.color)
    subject.save()
    return JsonResponse({
        'id': str(subject.id), 'periods_per_week': subject.periods_per_week, 'color': subject.color,
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def subject_delete(request, pk):
    school = _school_for_request(request)
    _school_object(Subject, request, pk=pk)
    return JsonResponse({
        'error': 'Remove or archive the subject in Academics. Timetable records cannot delete school subjects.'
    }, status=400)


# ─── Teachers ──────────────────────────────────────────────────────────────

@login_required
def teacher_list(request):
    school = _school_for_request(request)
    teachers = Teacher.objects.filter(school=school).prefetch_related('subjects')
    subjects = Subject.objects.filter(school=school)
    return _render(request, 'timetable/teachers.html', {
        'teachers': teachers, 'subjects': subjects
    })


@login_required
@require_http_methods(["POST"])
@json_errors
def teacher_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    available_days = data.get('available_days', [1, 2, 3, 4, 5])
    teacher = Teacher.objects.create(
        school=school,
        name=data['name'],
        email=data['email'],
        available_days=available_days,
        max_periods_per_day=int(data.get('max_periods_per_day', 6)),
    )
    subject_ids = data.get('subject_ids', [])
    if subject_ids:
        teacher.subjects.set(Subject.objects.filter(school=school, id__in=subject_ids))
    return JsonResponse({
        'id': str(teacher.id), 'name': teacher.name, 'email': teacher.email,
        'available_days': teacher.available_days,
        'max_periods_per_day': teacher.max_periods_per_day,
        'subject_ids': [str(sid) for sid in teacher.subjects.values_list('id', flat=True)],
    })


@login_required
@require_http_methods(["PUT"])
@json_errors
def teacher_update(request, pk):
    school = _school_for_request(request)
    teacher = _school_object(Teacher, request, pk=pk)
    data = json.loads(request.body)
    teacher.name = data.get('name', teacher.name)
    teacher.email = data.get('email', teacher.email)
    teacher.available_days = data.get('available_days', teacher.available_days)
    teacher.max_periods_per_day = int(data.get('max_periods_per_day', teacher.max_periods_per_day))
    teacher.save()
    if 'subject_ids' in data:
        teacher.subjects.set(Subject.objects.filter(school=school, id__in=data['subject_ids']))
    return JsonResponse({
        'id': str(teacher.id), 'name': teacher.name, 'email': teacher.email,
        'available_days': teacher.available_days,
        'max_periods_per_day': teacher.max_periods_per_day,
        'subject_ids': [str(sid) for sid in teacher.subjects.values_list('id', flat=True)],
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def teacher_delete(request, pk):
    school = _school_for_request(request)
    teacher = _school_object(Teacher, request, pk=pk)
    teacher.delete()
    return JsonResponse({'success': True})


@login_required
def teacher_schedule(request, pk):
    school = _school_for_request(request)
    teacher = _school_object(Teacher, request, pk=pk)
    entries = TimetableEntry.objects.filter(
        school=school, teacher=teacher, timetable__in=timetables_in_force(school),
    )
    campuses = _campuses_for_request(request, school)
    if campuses is not None:
        entries = entries.filter(timetable__school_class__campus__in=campuses)
    entries = entries.select_related(
        'period', 'subject', 'classroom', 'timetable__school_class'
    ).order_by('day_of_week', 'period__order')
    return JsonResponse({'teacher': teacher.name, 'entries': [
        {
            'id': str(e.id),
            'day_of_week': e.day_of_week,
            'day_name': e.get_day_of_week_display(),
            'period_label': e.period.label,
            'period_start': str(e.period.start_time),
            'period_end': str(e.period.end_time),
            'subject_name': e.subject.name,
            'subject_color': e.subject.color,
            'classroom_name': e.classroom.room_name,
            'class_name': e.timetable.school_class.class_name,
        }
        for e in entries
    ]})



@login_required
def my_timetable(request):
    """Read-only published timetable for the signed-in teacher's own assignments."""
    school = _school_for_request(request, portal=True)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True, role="teacher"
    ).first()
    if membership is None:
        raise PermissionDenied("This timetable view is available to teacher accounts only.")

    teacher = Teacher.objects.filter(school=school, email=portal_email(request.user)).first()
    if teacher is None:
        return render(request, "timetable/my_timetable.html", {
            "teacher": None, "entries_by_day": [], "no_assignment": True,
        })

    entries = TimetableEntry.objects.filter(
        school=school, teacher=teacher, timetable__in=timetables_in_force(school),
    ).select_related(
        "period", "subject", "classroom", "timetable",
        "timetable__school_class", "timetable__school_class__campus",
    ).order_by("day_of_week", "period__order", "period__start_time")

    # A teacher may teach across campuses. Their own teacher assignment is
    # the access boundary here; do not hide lessons merely because a separate
    # campus-user assignment has not been configured.
    day_names = dict(TimetableEntry.DAY_CHOICES)
    entries_by_day = []
    for day_number, day_name in TimetableEntry.DAY_CHOICES:
        day_entries = list(entries.filter(day_of_week=day_number))
        if day_entries:
            entries_by_day.append({"day_number": day_number, "day_name": day_name, "entries": day_entries})

    return render(request, "timetable/my_timetable.html", {
        "teacher": teacher,
        "entries_by_day": entries_by_day,
        "no_assignment": not entries.exists(),
    })


def _portal_timetable_installation(school, role):
    from core.models import SchoolModule
    installation = SchoolModule.objects.filter(
        school=school, module__key="timetable", is_installed=True, is_enabled=True
    ).select_related("module").first()
    if not installation or not installation.has_valid_entitlement:
        raise PermissionDenied("The school timetable application is not currently enabled.")
    if installation.allowed_roles and role not in installation.allowed_roles:
        raise PermissionDenied("The school has not enabled timetable access for this portal role.")


def _student_timetable_response(request, student):
    section = student.current_class
    if not section or section.school_id != student.school_id or section.campus_id is None:
        return render(request, "timetable/my_timetable.html", {
            "teacher": None, "portal_person": student.user.get_full_name(),
            "entries_by_day": [], "no_assignment": True,
            "portal_message": "Your school has not assigned you to a class section yet.",
        })
    class_name = f"{section.class_level.name} {section.section_name}"
    if student.school.campuses.filter(is_active=True).count() > 1:
        class_name = f"{class_name} ({section.campus.name})"
    school_class = SchoolClass.objects.filter(
        school=student.school, campus_id=section.campus_id,
        class_name__iexact=class_name,
        grade_level=section.class_level.order or 1,
        section=section.section_name,
    ).first()
    if not school_class:
        return render(request, "timetable/my_timetable.html", {
            "teacher": None, "portal_person": student.user.get_full_name(),
            "entries_by_day": [], "no_assignment": True,
            "portal_message": "The timetable for your class has not been prepared yet.",
        })
    entries = TimetableEntry.objects.filter(
        school=student.school, timetable__in=timetables_in_force(student.school, school_class),
    ).select_related(
        "period", "subject", "classroom", "timetable",
        "timetable__school_class", "timetable__school_class__campus",
    ).order_by("day_of_week", "period__order", "period__start_time")
    entries_by_day = []
    for day_number, day_name in TimetableEntry.DAY_CHOICES:
        day_entries = list(entries.filter(day_of_week=day_number))
        if day_entries:
            entries_by_day.append({"day_number": day_number, "day_name": day_name, "entries": day_entries})
    return render(request, "timetable/my_timetable.html", {
        "teacher": None, "portal_person": student.user.get_full_name(),
        "entries_by_day": entries_by_day, "no_assignment": not entries.exists(),
        "portal_message": "Your class timetable will appear here when the school publishes it.",
    })


@login_required
def student_timetable(request):
    school = _school_for_request(request, portal=True)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True, role="student"
    ).first()
    if membership is None:
        raise PermissionDenied("This timetable view is available to student accounts only.")
    _portal_timetable_installation(school, "student")
    from academics.models import Student
    student = Student.all_objects.filter(
        school=school, school_user=membership, is_active=True, is_deleted=False
    ).select_related("user", "school", "current_class", "current_class__class_level", "current_class__campus").first()
    if student is None:
        raise PermissionDenied("Your account is not linked to an active student record.")
    return _student_timetable_response(request, student)


@login_required
def parent_timetable(request, student_id):
    school = _school_for_request(request, portal=True)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True, role="parent"
    ).first()
    if membership is None:
        raise PermissionDenied("This timetable view is available to parent accounts only.")
    _portal_timetable_installation(school, "parent")
    from academics.models import ParentStudentLink
    link = ParentStudentLink.objects.filter(
        school=school, parent=membership, student_id=student_id,
        student__school=school, student__is_active=True, student__is_deleted=False,
    ).select_related(
        "student__user", "student__school", "student__current_class",
        "student__current_class__class_level", "student__current_class__campus",
    ).first()
    if link is None:
        raise PermissionDenied("You can only view the timetable of a child linked to your parent account.")
    return _student_timetable_response(request, link.student)


# ─── Classrooms ────────────────────────────────────────────────────────────

@login_required
def classroom_list(request):
    school = _school_for_request(request)
    classrooms = _campus_scoped(Classroom.objects.filter(school=school), request, school, "campus").select_related("campus")
    campuses = _campuses_for_request(request, school)
    if campuses is None:
        campuses = Campus.objects.filter(school=school, is_active=True)
    return _render(request, 'timetable/classrooms.html', {'classrooms': classrooms, 'campuses': campuses})


@login_required
@require_http_methods(["POST"])
@json_errors
def classroom_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    campuses = _campuses_for_request(request, school)
    campus = Campus.objects.filter(school=school, is_active=True, pk=data.get("campus_id")).first() if data.get("campus_id") else (
        campuses.first() if campuses is not None and campuses.count() == 1 else
        (school.campuses.filter(is_default=True, is_active=True).first() or school.campuses.filter(is_active=True).first()) if campuses is None else None
    )
    if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
        return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
    classroom = Classroom.objects.create(
        school=school,
        campus=campus,
        room_name=data['room_name'],
        capacity=int(data.get('capacity', 30)),
        room_type=data.get('room_type', 'standard'),
    )
    return JsonResponse({
        'id': str(classroom.id), 'room_name': classroom.room_name,
        'campus_id': str(classroom.campus_id), 'capacity': classroom.capacity, 'room_type': classroom.room_type,
    })


@login_required
@require_http_methods(["PUT"])
@json_errors
def classroom_update(request, pk):
    school = _school_for_request(request)
    classroom = _school_object(Classroom, request, pk=pk)
    data = json.loads(request.body)
    classroom.room_name = data.get('room_name', classroom.room_name)
    if "campus_id" in data:
        campuses = _campuses_for_request(request, school)
        campus = Campus.objects.filter(school=school, is_active=True, pk=data.get("campus_id")).first()
        if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
            return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
        classroom.campus = campus
    classroom.capacity = int(data.get('capacity', classroom.capacity))
    classroom.room_type = data.get('room_type', classroom.room_type)
    classroom.save()
    return JsonResponse({
        'id': str(classroom.id), 'room_name': classroom.room_name,
        'capacity': classroom.capacity, 'room_type': classroom.room_type,
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def classroom_delete(request, pk):
    school = _school_for_request(request)
    classroom = _school_object(Classroom, request, pk=pk)
    classroom.delete()
    return JsonResponse({'success': True})


# ─── Classes ───────────────────────────────────────────────────────────────

@login_required
def class_list(request):
    school = _school_for_request(request)
    classes = _campus_scoped(SchoolClass.objects.filter(school=school), request, school, "campus").select_related('class_teacher', 'campus')
    teachers = Teacher.objects.filter(school=school)
    campuses = _campuses_for_request(request, school)
    if campuses is None:
        campuses = Campus.objects.filter(school=school, is_active=True)
    return _render(request, 'timetable/classes.html', {
        'classes': classes, 'teachers': teachers, 'campuses': campuses
    })


@login_required
@require_http_methods(["POST"])
@json_errors
def class_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    campuses = _campuses_for_request(request, school)
    campus = Campus.objects.filter(school=school, is_active=True, pk=data.get("campus_id")).first() if data.get("campus_id") else (
        campuses.first() if campuses is not None and campuses.count() == 1 else
        (school.campuses.filter(is_default=True, is_active=True).first() or school.campuses.filter(is_active=True).first()) if campuses is None else None
    )
    if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
        return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
    school_class = SchoolClass.objects.create(
        school=school,
        campus=campus,
        class_name=data['class_name'],
        grade_level=int(data['grade_level']),
        section=data['section'],
        class_teacher_id=data.get('class_teacher_id') or None,
    )
    return JsonResponse({
        'id': str(school_class.id), 'class_name': school_class.class_name,
        'campus_id': str(school_class.campus_id), 'grade_level': school_class.grade_level, 'section': school_class.section,
        'class_teacher_id': str(school_class.class_teacher_id) if school_class.class_teacher_id else None,
    })


@login_required
@require_http_methods(["PUT"])
@json_errors
def class_update(request, pk):
    school = _school_for_request(request)
    school_class = _school_object(SchoolClass, request, pk=pk)
    data = json.loads(request.body)
    school_class.class_name = data.get('class_name', school_class.class_name)
    if "campus_id" in data:
        campuses = _campuses_for_request(request, school)
        campus = Campus.objects.filter(school=school, is_active=True, pk=data.get("campus_id")).first()
        if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
            return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
        school_class.campus = campus
    school_class.grade_level = int(data.get('grade_level', school_class.grade_level))
    school_class.section = data.get('section', school_class.section)
    school_class.class_teacher_id = data.get('class_teacher_id') or None
    school_class.save()
    return JsonResponse({
        'id': str(school_class.id), 'class_name': school_class.class_name,
        'grade_level': school_class.grade_level, 'section': school_class.section,
        'class_teacher_id': str(school_class.class_teacher_id) if school_class.class_teacher_id else None,
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def class_delete(request, pk):
    school = _school_for_request(request)
    school_class = _school_object(SchoolClass, request, pk=pk)
    school_class.delete()
    return JsonResponse({'success': True})


# ─── Periods ───────────────────────────────────────────────────────────────

@login_required
def period_list(request):
    school = _school_for_request(request)
    periods = Period.objects.filter(school=school)
    return _render(request, 'timetable/periods.html', {'periods': periods})


@login_required
@require_http_methods(["POST"])
@json_errors
def period_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    period = Period.objects.create(
        school=school,
        start_time=data['start_time'],
        end_time=data['end_time'],
        label=data['label'],
        is_break=data.get('is_break', False),
        order=int(data.get('order', 0)),
    )
    return JsonResponse({
        'id': str(period.id), 'label': period.label,
        'start_time': str(period.start_time), 'end_time': str(period.end_time),
        'is_break': period.is_break, 'order': period.order,
    })


@login_required
@require_http_methods(["PUT"])
@json_errors
def period_update(request, pk):
    school = _school_for_request(request)
    period = _school_object(Period, request, pk=pk)
    data = json.loads(request.body)
    period.start_time = data.get('start_time', str(period.start_time))
    period.end_time = data.get('end_time', str(period.end_time))
    period.label = data.get('label', period.label)
    period.is_break = data.get('is_break', period.is_break)
    period.order = int(data.get('order', period.order))
    period.save()
    return JsonResponse({
        'id': str(period.id), 'label': period.label,
        'start_time': str(period.start_time), 'end_time': str(period.end_time),
        'is_break': period.is_break, 'order': period.order,
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def period_delete(request, pk):
    school = _school_for_request(request)
    period = _school_object(Period, request, pk=pk)
    period.delete()
    return JsonResponse({'success': True})


def _scheduling_rules(school):
    """(no teacher double-booking, no room double-booking, teacher must match subject)."""
    from configcenter.services import get_effective_setting
    return tuple(
        bool(get_effective_setting(key=f'timetable.{key}', school=school)[0])
        for key in ('prevent_teacher_double_booking', 'prevent_room_double_booking', 'require_teacher_subject_match')
    )


def _refuse_if_published(timetable):
    if timetable.published:
        raise ValidationError('This timetable is published. Unpublish it before changing its lessons.')


def _check_lesson(timetable, *, day, period_id, subject_id, teacher_id, classroom_id, exclude_entry_id=None):
    """Apply school-wide availability and booking rules before saving one lesson."""
    _refuse_if_published(timetable)
    school = timetable.school
    teacher_rule, room_rule, subject_rule = _scheduling_rules(school)
    if Period.objects.filter(school=school, pk=period_id, is_break=True).exists():
        raise ValidationError('Lessons cannot be placed in a break.')

    teacher = Teacher.objects.filter(school=school, pk=teacher_id).first()
    if teacher is None:
        raise ValidationError('Select a valid teacher from this school.')
    available_days = teacher.available_days or [1, 2, 3, 4, 5]
    if day not in available_days:
        raise ValidationError(f'{teacher.name} is not available on the selected day.')

    # Daily workload applies across every timetable running in the same
    # academic year and term, not just the timetable currently being edited.
    from .services.schedule import concurrent_entries
    own_day_entries = timetable.entries.filter(
        teacher_id=teacher.pk, day_of_week=day
    )
    if exclude_entry_id:
        own_day_entries = own_day_entries.exclude(pk=exclude_entry_id)
    concurrent_day_entries = concurrent_entries(timetable).filter(
        teacher_id=teacher.pk, day_of_week=day
    )
    if exclude_entry_id:
        concurrent_day_entries = concurrent_day_entries.exclude(pk=exclude_entry_id)
    daily_load = own_day_entries.count() + concurrent_day_entries.count()
    if daily_load >= teacher.max_periods_per_day:
        raise ValidationError(
            f'{teacher.name} has reached the maximum of {teacher.max_periods_per_day} periods for this day.'
        )

    if teacher_rule:
        clash = slot_clash(timetable, day=day, period_id=period_id, teacher_id=teacher_id)
        if clash:
            raise ValidationError(
                f'Teacher is already assigned at this period: {clash.teacher.name} teaches '
                f'{clash.timetable.school_class.class_name}.'
            )
    if room_rule:
        clash = slot_clash(timetable, day=day, period_id=period_id, classroom_id=classroom_id)
        if clash:
            raise ValidationError(
                f'Classroom is already booked at this period: {clash.classroom.room_name} is used by '
                f'{clash.timetable.school_class.class_name}.'
            )
    if subject_rule and not Teacher.objects.filter(
        school=school, pk=teacher_id, subjects__school=school, subjects__pk=subject_id
    ).exists():
        raise ValidationError('This teacher is not assigned to the selected subject.')


# ─── Timetables ────────────────────────────────────────────────────────────

@login_required
def timetable_list(request):
    school = _school_for_request(request)
    timetables = _campus_scoped(
        Timetable.objects.filter(school=school).select_related('school_class', 'school_class__campus')
        .annotate(entry_count=Count('entries')).order_by('-created_at'),
        request, school, "school_class__campus"
    )
    classes = _campus_scoped(SchoolClass.objects.filter(school=school), request, school, "campus")
    first_class = classes.first()
    year, terms = current_period(school, first_class.campus_id if first_class else None)
    campuses = _campuses_for_request(request, school)
    if campuses is None:
        campuses = Campus.objects.filter(school=school, is_active=True)
    generation_runs = _campus_scoped(
        TimetableGenerationRun.objects.filter(school=school)
        .select_related("campus", "created_by", "reviewed_by")
        .prefetch_related("review_history__reviewed_by")
        .order_by("-created_at"),
        request, school, "campus",
    )[:20]
    return _render(request, 'timetable/timetables.html', {
        'timetables': timetables, 'classes': classes, 'campuses': campuses,
        'generation_runs': generation_runs,
        'current_year': year, 'current_terms': terms,
    })


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    school_class = _school_object(SchoolClass, request, pk=data["school_class_id"])
    timetable = Timetable.objects.create(
        school=school,
        school_class=school_class,
        academic_year=data['academic_year'],
        term=data['term'],
        created_by=request.user,
    )
    return JsonResponse({
        'id': str(timetable.id),
        'class_name': timetable.school_class.class_name,
        'academic_year': timetable.academic_year,
        'term': timetable.term,
        'published': timetable.published,
        'entry_count': 0,
    })


@login_required
@require_http_methods(["DELETE"])
@json_errors
def timetable_delete(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    timetable.delete()
    return JsonResponse({'success': True})



@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_school_generate(request):
    """Generate one coordinated draft across every class in the selected scope."""
    school = _school_for_request(request)
    if not (has_school_permission(request.user, "timetable", "create", school)
            and has_school_permission(request.user, "timetable", "edit", school)):
        raise PermissionDenied("You do not have permission to generate school timetables.")
    data = json.loads(request.body or "{}")
    academic_year = str(data.get("academic_year", "")).strip()
    term = str(data.get("term", "")).strip()
    if not academic_year or term not in dict(Timetable.TERM_CHOICES):
        return JsonResponse({"error": "Choose a valid academic year and term."}, status=400)
    campuses = _campuses_for_request(request, school)
    campus_id = data.get("campus_id") or None
    if campus_id:
        campus = Campus.objects.filter(school=school, is_active=True, pk=campus_id).first()
        if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
            return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
    elif campuses is not None:
        if campuses.count() != 1:
            return JsonResponse({"error": "Select one of your assigned campuses."}, status=400)
        campus_id = campuses.first().pk
    from .services.school_generator import generate_school_timetable
    outcome = generate_school_timetable(
        school=school, academic_year=academic_year, term=term,
        created_by=request.user, campus_id=campus_id,
    )
    payload = outcome.to_dict()
    if outcome.success:
        run = TimetableGenerationRun.objects.create(
            school=school, campus_id=campus_id, academic_year=academic_year, term=term,
            created_by=request.user, solver_backend=outcome.solver_backend,
            solver_status=outcome.solver_status,
            solver_wall_time_seconds=outcome.solver_wall_time_seconds,
            lessons_requested=outcome.lessons_requested,
            entries_created=outcome.entries_created,
            classes_scheduled=outcome.classes_scheduled,
            candidate_variables=outcome.candidate_variables,
            validation_passed=outcome.validation_passed,
            validation_report=[{"check": "independent_hard_constraint_validation", "passed": True}],
        )
        payload["generation_run_id"] = str(run.pk)
        payload["review_status"] = run.review_status
    return JsonResponse(payload, status=200 if outcome.success else 400)


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_school_publish(request):
    """Validate and publish every class timetable in a school/campus as one unit."""
    school = _school_for_request(request)
    if not has_school_permission(request.user, "timetable", "approve", school):
        raise PermissionDenied("You do not have permission to publish timetables.")
    data = json.loads(request.body or "{}")
    academic_year = str(data.get("academic_year", "")).strip()
    term = str(data.get("term", "")).strip()
    if not academic_year or term not in dict(Timetable.TERM_CHOICES):
        return JsonResponse({"error": "Choose a valid academic year and term."}, status=400)
    campuses = _campuses_for_request(request, school)
    campus_id = data.get("campus_id") or None
    if campus_id:
        campus = Campus.objects.filter(school=school, is_active=True, pk=campus_id).first()
        if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
            return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
    elif campuses is not None:
        if campuses.count() != 1:
            return JsonResponse({"error": "Select one of your assigned campuses."}, status=400)
        campus_id = campuses.first().pk

    generation_run = None
    run_id = data.get("generation_run_id")
    if run_id:
        generation_run = TimetableGenerationRun.objects.filter(
            school=school, pk=run_id, academic_year=academic_year, term=term,
        ).first()
        if generation_run is None or generation_run.campus_id != campus_id:
            return JsonResponse({"error": "The timetable generation record could not be found for this scope."}, status=404)
    else:
        latest_runs = TimetableGenerationRun.objects.filter(
            school=school, academic_year=academic_year, term=term, campus_id=campus_id,
        ).order_by("-created_at")
        generation_run = latest_runs.first()
    if generation_run and generation_run.review_status not in {"completed", "skipped"}:
        return JsonResponse({"error": "Complete or explicitly skip the review step before publishing."}, status=400)

    classes = SchoolClass.objects.filter(school=school)
    if campus_id:
        classes = classes.filter(campus_id=campus_id)
    class_ids = list(classes.values_list("pk", flat=True))
    timetables = list(Timetable.objects.filter(
        school=school, school_class_id__in=class_ids,
        academic_year=academic_year, term=term,
    ).select_related("school_class"))
    missing = set(class_ids) - {t.school_class_id for t in timetables}
    empty = [t.school_class.class_name for t in timetables if not t.entries.exists()]
    if missing or empty or len(timetables) != len(class_ids):
        return JsonResponse({
            "error": "The school timetable is incomplete. Generate every class before publishing.",
            "missing_classes": len(missing), "empty_classes": empty,
        }, status=400)
    blockers = []
    for timetable in timetables:
        blockers.extend(
            f"{timetable.school_class.class_name}: {item}"
            for item in _timetable_publish_blockers(timetable)
        )
        # A coordinated school timetable always treats teacher and room
        # collisions as hard errors, regardless of optional legacy settings.
        for conflict in detect_conflicts(str(timetable.pk), published_only=False):
            if conflict.type in {"CLASS_CONFLICT", "TEACHER_CONFLICT", "CLASSROOM_CONFLICT"}:
                blockers.append(f"{timetable.school_class.class_name}: {conflict.description}")
    # Validate total teacher workload across the complete school schedule,
    # including draft schedules at other campuses that remain in force.
    workload = {}
    all_term_entries = TimetableEntry.objects.filter(
        school=school, timetable__academic_year=academic_year, timetable__term=term,
    ).select_related("teacher", "timetable__school_class")
    for entry in all_term_entries:
        key = (entry.teacher_id, entry.day_of_week)
        workload.setdefault(key, {"count": 0, "teacher": entry.teacher})
        workload[key]["count"] += 1
        if entry.day_of_week not in (entry.teacher.available_days or [1, 2, 3, 4, 5]):
            blockers.append(
                f"{entry.timetable.school_class.class_name}: {entry.teacher.name} is unavailable on {entry.get_day_of_week_display()}."
            )
    for (teacher_id, day), item in workload.items():
        teacher = item["teacher"]
        if item["count"] > teacher.max_periods_per_day:
            blockers.append(
                f"{teacher.name} has {item['count']} lessons on {dict(TimetableEntry.DAY_CHOICES).get(day, day)}, "
                f"above the daily limit of {teacher.max_periods_per_day}."
            )
    if blockers:
        return JsonResponse({
            "error": "Resolve all school-wide validation issues before publishing.",
            "conflicts": list(dict.fromkeys(blockers))[:30],
            "conflict_count": len(set(blockers)),
        }, status=400)
    with transaction.atomic():
        Timetable.objects.filter(
            school=school, school_class_id__in=class_ids,
            academic_year=academic_year, term=term, published=True,
        ).update(published=False)
        Timetable.objects.filter(pk__in=[t.pk for t in timetables]).update(published=True)
        if generation_run:
            generation_run.published_at = timezone.now()
            generation_run.save(update_fields=["published_at", "updated_at"])
    return JsonResponse({"success": True, "classes_published": len(timetables)})




@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_school_review(request):
    """Record the selected review mode and preserve its review history."""
    school = _school_for_request(request)
    if not has_school_permission(request.user, "timetable", "read", school):
        raise PermissionDenied("You do not have permission to review timetables.")
    data = json.loads(request.body or "{}")
    run = TimetableGenerationRun.objects.filter(
        school=school, pk=data.get("generation_run_id"), validation_passed=True,
    ).first()
    if run is None:
        return JsonResponse({"error": "A validated timetable generation record is required."}, status=404)
    campuses = _campuses_for_request(request, school)
    if campuses is not None and (
        run.campus_id is None or not campuses.filter(pk=run.campus_id).exists()
    ):
        raise PermissionDenied("You do not have access to review this timetable scope.")

    action = data.get("action", "select")
    if action == "complete_manual":
        if run.review_mode != "manual" or run.review_status != "manual_pending":
            return JsonResponse({"error": "There is no pending manual review to complete."}, status=400)
        review = run.review_history.filter(mode="manual", status="pending").order_by("-created_at").first()
        if review is None:
            return JsonResponse({"error": "The manual review history record is missing."}, status=400)
        review.status = "completed"
        review.summary = "A human reviewer confirmed that the timetable has been manually reviewed."
        review.reviewed_by = request.user
        review.save(update_fields=["status", "summary", "reviewed_by", "updated_at"])
        run.review_status = "completed"
        run.reviewed_by = request.user
        run.reviewed_at = timezone.now()
        run.save(update_fields=["review_status", "reviewed_by", "reviewed_at", "updated_at"])
        return JsonResponse({"success": True, "review_status": run.review_status, "summary": review.summary})

    mode = data.get("mode")
    if mode not in {"manual", "ai", "skip"}:
        return JsonResponse({"error": "Choose manual review, AI-assisted review, or skip review."}, status=400)
    run.review_mode = mode
    if mode == "skip":
        summary = "Review was explicitly skipped by an authorised user. Independent validation was still completed."
        TimetableGenerationReview.objects.create(
            generation_run=run, mode=mode, status="skipped",
            summary=summary, reviewed_by=request.user,
        )
        run.review_status = "skipped"
        run.reviewed_by = request.user
        run.reviewed_at = timezone.now()
    elif mode == "manual":
        TimetableGenerationReview.objects.create(
            generation_run=run, mode=mode, status="pending",
            summary="Manual review selected. Inspect the class, teacher and room schedules, then mark the review complete.",
            reviewed_by=request.user,
        )
        run.review_status = "manual_pending"
        run.reviewed_by = request.user
        run.reviewed_at = None
    else:
        if not has_school_permission(request.user, "ai", "access", school):
            raise PermissionDenied("AI access is required for AI-assisted timetable review.")
        from .services.ai_review import review_school_generation_with_ai
        result = review_school_generation_with_ai(generation_run=run, user=request.user)
        review_status = "completed" if result.get("status") == "completed" else "failed"
        TimetableGenerationReview.objects.create(
            generation_run=run, mode=mode, status=review_status,
            summary=result.get("summary", ""),
            findings=result.get("findings", []),
            metadata={
                "ai_status": result.get("status", "unknown"),
                "model": result.get("model", ""),
                "alternatives": result.get("alternatives", []),
                "alternative_note": result.get("alternative_note", ""),
            },
            reviewed_by=request.user,
        )
        run.review_status = review_status
        run.reviewed_by = request.user if review_status == "completed" else None
        run.reviewed_at = timezone.now() if review_status == "completed" else None
    run.save(update_fields=["review_mode", "review_status", "reviewed_by", "reviewed_at", "updated_at"])
    return JsonResponse({
        "success": True, "review_mode": run.review_mode,
        "review_status": run.review_status,
        "summary": result.get("summary") if mode == "ai" else (
            summary if mode == "skip" else "Manual review selected. Inspect the timetable and confirm when finished."
        ),
        "findings": result.get("findings", []) if mode == "ai" else [],
        "alternatives": result.get("alternatives", []) if mode == "ai" else [],
        "alternative_note": result.get("alternative_note", "") if mode == "ai" else "",
        "ai_status": result.get("status") if mode == "ai" else None,
    })


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_school_unpublish(request):
    """Unpublish the coordinated timetable for a school/campus as one action."""
    school = _school_for_request(request)
    if not has_school_permission(request.user, "timetable", "approve", school):
        raise PermissionDenied("You do not have permission to unpublish timetables.")
    data = json.loads(request.body or "{}")
    academic_year = str(data.get("academic_year", "")).strip()
    term = str(data.get("term", "")).strip()
    if not academic_year or term not in dict(Timetable.TERM_CHOICES):
        return JsonResponse({"error": "Choose a valid academic year and term."}, status=400)
    campuses = _campuses_for_request(request, school)
    campus_id = data.get("campus_id") or None
    if campus_id:
        campus = Campus.objects.filter(school=school, is_active=True, pk=campus_id).first()
        if campus is None or (campuses is not None and not campuses.filter(pk=campus.pk).exists()):
            return JsonResponse({"error": "Choose a campus you are authorised to manage."}, status=403)
    elif campuses is not None:
        if campuses.count() != 1:
            return JsonResponse({"error": "Select one of your assigned campuses."}, status=400)
        campus_id = campuses.first().pk
    classes = SchoolClass.objects.filter(school=school)
    if campus_id:
        classes = classes.filter(campus_id=campus_id)
    updated = Timetable.objects.filter(
        school=school, school_class__in=classes,
        academic_year=academic_year, term=term, published=True,
    ).update(published=False)
    if not updated:
        return JsonResponse({"error": "No published timetable was found for that school scope, year and term."}, status=404)
    return JsonResponse({"success": True, "classes_unpublished": updated})


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_generate(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    _refuse_if_published(timetable)
    outcome = generate_timetable(str(timetable.id))
    payload = outcome.to_dict()
    if outcome.entries_created:
        from .services.ai_review import review_timetable_with_ai
        try:
            payload["ai_review"] = review_timetable_with_ai(timetable=timetable, user=request.user)
        except PermissionDenied as exc:
            payload["ai_review"] = {
                "status": "unavailable",
                "summary": str(exc),
                "findings": [],
            }
    else:
        payload["ai_review"] = {
            "status": "skipped",
            "summary": "AI review was skipped because no lessons were generated.",
            "findings": [],
        }
    return JsonResponse(payload)


@login_required
@require_POST
@json_errors
def timetable_ai_review(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    from .services.ai_review import review_timetable_with_ai
    review = review_timetable_with_ai(timetable=timetable, user=request.user)
    return JsonResponse({"ai_review": review})


def _timetable_publish_blockers(timetable):
    """Return deterministic reasons a draft must not be published."""
    school = timetable.school
    teacher_rule, room_rule, _subject_rule = _scheduling_rules(school)
    entries = list(
        timetable.entries.select_related("period", "teacher", "classroom", "subject")
        .order_by("day_of_week", "period__start_time")
    )
    blockers = []
    daily_loads = {}
    for entry in entries:
        if entry.period.is_break:
            blockers.append(f"{entry.get_day_of_week_display()}: {entry.period.label} is a break period.")
        available_days = entry.teacher.available_days or [1, 2, 3, 4, 5]
        if entry.day_of_week not in available_days:
            blockers.append(
                f"{entry.teacher.name} is unavailable on {entry.get_day_of_week_display()}."
            )
        key = (entry.teacher_id, entry.day_of_week)
        daily_loads[key] = daily_loads.get(key, 0) + 1

    # Include lessons already in force for other classes so a teacher's daily
    # limit is assessed across the whole school's live timetable.
    from .services.schedule import concurrent_entries
    live_other_lessons = concurrent_entries(timetable, published_only=True).select_related("teacher")
    for lesson in live_other_lessons:
        key = (lesson.teacher_id, lesson.day_of_week)
        daily_loads[key] = daily_loads.get(key, 0) + 1
    teachers_by_id = {entry.teacher_id: entry.teacher for entry in entries}
    for lesson in live_other_lessons:
        teachers_by_id.setdefault(lesson.teacher_id, lesson.teacher)

    for (teacher_id, day), count in daily_loads.items():
        teacher = teachers_by_id[teacher_id]
        if count > teacher.max_periods_per_day:
            blockers.append(
                f"{teacher.name} has {count} periods on {dict(TimetableEntry.DAY_CHOICES).get(day, day)}, "
                f"above the daily limit of {teacher.max_periods_per_day}."
            )

    conflicts = detect_conflicts(str(timetable.pk), published_only=True)
    for conflict in conflicts:
        if conflict.type == "CLASS_CONFLICT":
            blockers.append(conflict.description)
        elif conflict.type == "TEACHER_CONFLICT" and teacher_rule:
            blockers.append(conflict.description)
        elif conflict.type == "CLASSROOM_CONFLICT" and room_rule:
            blockers.append(conflict.description)
    return list(dict.fromkeys(blockers))


def timetable_publish(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    if not timetable.entries.exists():
        return JsonResponse({'error': 'Add or generate lessons before publishing this timetable.'}, status=400)
    blocking = _timetable_publish_blockers(timetable)
    if blocking:
        more = f" and {len(blocking) - 3} more" if len(blocking) > 3 else ""
        return JsonResponse({
            "error": f"Resolve timetable validation issues before publishing: {'; '.join(blocking[:3])}{more}."
        }, status=400)
    with transaction.atomic():
        # A class follows one timetable per term.
        Timetable.objects.filter(
            school=school, school_class=timetable.school_class,
            academic_year=timetable.academic_year, term=timetable.term, published=True,
        ).exclude(pk=timetable.pk).update(published=False)
        timetable.published = True
        timetable.save()
    return JsonResponse({'success': True, 'published': True})


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_unpublish(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    timetable.published = False
    timetable.save()
    return JsonResponse({'success': True, 'published': False})


@login_required
@require_http_methods(["POST"])
@json_errors
def timetable_clone(request, pk):
    school = _school_for_request(request)
    source = _school_object(Timetable, request, pk=pk)
    data = json.loads(request.body)
    target_class = _school_object(SchoolClass, request, pk=data.get("school_class_id") or source.school_class_id)
    if target_class.campus_id != source.school_class.campus_id:
        return JsonResponse({"error": "A timetable can only be cloned to a class in the same campus."}, status=400)
    with transaction.atomic():
        cloned = Timetable.objects.create(
            school=school,
            school_class=target_class,
            academic_year=data['academic_year'],
            term=data['term'],
            published=False,
            created_by=request.user,
        )
        source_entries = source.entries.all()
        TimetableEntry.objects.bulk_create([
            TimetableEntry(
                school=school,
                timetable=cloned,
                day_of_week=e.day_of_week,
                period_id=e.period_id,
                subject_id=e.subject_id,
                teacher_id=e.teacher_id,
                classroom_id=e.classroom_id,
            )
            for e in source_entries
        ])
    return JsonResponse({
        'id': str(cloned.id),
        'class_name': cloned.school_class.class_name,
        'academic_year': cloned.academic_year,
        'term': cloned.term,
        'published': cloned.published,
        'entry_count': source_entries.count(),
    })


@login_required
def timetable_conflicts(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    conflicts = detect_conflicts(str(timetable.id))
    return JsonResponse({'conflicts': [c.to_dict() for c in conflicts]})


@login_required
def timetable_view(request, pk):
    school = _school_for_request(request)
    timetable = _school_object(Timetable, request, pk=pk)
    periods = Period.objects.filter(school=school).order_by('order', 'start_time')
    entries = (
        TimetableEntry.objects.filter(school=school, timetable=timetable)
        .select_related('period', 'subject', 'teacher', 'classroom')
    )

    # Build grid: {day: {period_id: entry}}
    grid = {}
    days = [1, 2, 3, 4, 5]
    day_names = {1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday'}
    for day in days:
        grid[day] = {}
    for entry in entries:
        grid[entry.day_of_week][entry.period_id] = entry

    return _render(request, 'timetable/timetable_view.html', {
        'timetable': timetable,
        'periods': periods,
        'grid': grid,
        'days': days,
        'day_names': day_names,
    })


# ─── Timetable Entries (CRUD) ──────────────────────────────────────────────

@login_required
def timetable_entries(request, pk):
    school = _school_for_request(request)
    """Return all entries for a timetable as JSON."""
    timetable = _school_object(Timetable, request, pk=pk)
    entries = (
        TimetableEntry.objects.filter(timetable=timetable)
        .select_related('period', 'subject', 'teacher', 'classroom')
    )
    return JsonResponse({'entries': [
        {
            'id': str(e.id),
            'day_of_week': e.day_of_week,
            'day_name': e.get_day_of_week_display(),
            'period_id': str(e.period_id),
            'period_label': e.period.label,
            'period_start': str(e.period.start_time),
            'period_end': str(e.period.end_time),
            'subject_id': str(e.subject_id),
            'subject_name': e.subject.name,
            'subject_color': e.subject.color,
            'teacher_id': str(e.teacher_id),
            'teacher_name': e.teacher.name,
            'classroom_id': str(e.classroom_id),
            'classroom_name': e.classroom.room_name,
        }
        for e in entries
    ]})


@login_required
@require_http_methods(["POST"])
@json_errors
def entry_create(request):
    school = _school_for_request(request)
    data = json.loads(request.body)
    timetable = _school_object(Timetable, request, pk=data["timetable_id"])
    _check_lesson(
        timetable, day=data['day_of_week'], period_id=data['period_id'], subject_id=data['subject_id'],
        teacher_id=data['teacher_id'], classroom_id=data['classroom_id'],
    )
    entry = TimetableEntry.objects.create(
        school=school,
        timetable=timetable,
        day_of_week=data['day_of_week'],
        period_id=data['period_id'],
        subject_id=data['subject_id'],
        teacher_id=data['teacher_id'],
        classroom_id=data['classroom_id'],
    )
    entry.refresh_from_db()
    e = TimetableEntry.objects.filter(school=school).select_related('period', 'subject', 'teacher', 'classroom').get(pk=entry.pk)
    return JsonResponse({
        'id': str(e.id),
        'day_of_week': e.day_of_week,
        'period_label': e.period.label,
        'subject_name': e.subject.name,
        'subject_color': e.subject.color,
        'teacher_name': e.teacher.name,
        'classroom_name': e.classroom.room_name,
    }, status=201)


@login_required
@require_http_methods(["PUT"])
@json_errors
def entry_update(request, pk):
    school = _school_for_request(request)
    entry = _school_object(TimetableEntry, request, pk=pk)
    data = json.loads(request.body)

    if "timetable_id" in data:
        _refuse_if_published(entry.timetable)
        entry.timetable = _school_object(Timetable, request, pk=data["timetable_id"])
    if "classroom_id" in data:
        entry.classroom = _school_object(Classroom, request, pk=data["classroom_id"])
    for field in ("day_of_week", "period_id", "subject_id", "teacher_id"):
        if field in data:
            setattr(entry, field, data[field])
    _check_lesson(
        entry.timetable, day=entry.day_of_week, period_id=entry.period_id, subject_id=entry.subject_id,
        teacher_id=entry.teacher_id, classroom_id=entry.classroom_id,
        exclude_entry_id=entry.pk,
    )
    entry.save()
    return JsonResponse({'success': True})


@login_required
@require_http_methods(["DELETE"])
@json_errors
def entry_delete(request, pk):
    school = _school_for_request(request)
    entry = _school_object(TimetableEntry, request, pk=pk)
    _refuse_if_published(entry.timetable)
    entry.delete()
    return JsonResponse({'success': True})


# ─── API: data endpoints ───────────────────────────────────────────────────

@login_required
def api_subjects(request):
    school = _school_for_request(request)
    _sync_academic_subjects(school)
    subjects = list(Subject.objects.filter(
        school=school, academic_subject__isnull=False
    ).values('id', 'name', 'code', 'periods_per_week', 'color'))
    # Convert UUID to string
    for s in subjects:
        s['id'] = str(s['id'])
    return JsonResponse(subjects, safe=False)


@login_required
def api_teachers(request):
    school = _school_for_request(request)
    teachers = Teacher.objects.filter(school=_school_for_request(request)).prefetch_related('subjects')
    return JsonResponse([{
        'id': str(t.id), 'name': t.name, 'email': t.email,
        'available_days': t.available_days,
        'max_periods_per_day': t.max_periods_per_day,
        'subject_ids': [str(sid) for sid in t.subjects.values_list('id', flat=True)],
    } for t in teachers], safe=False)


@login_required
def api_classrooms(request):
    school = _school_for_request(request)
    classrooms = list(_campus_scoped(Classroom.objects.filter(school=school), request, school, "campus").values('id', 'room_name', 'capacity', 'room_type', 'campus_id'))
    for c in classrooms:
        c['id'] = str(c['id'])
    return JsonResponse(classrooms, safe=False)


@login_required
def api_classes(request):
    school = _school_for_request(request)
    classes = list(_campus_scoped(SchoolClass.objects.filter(school=school), request, school, "campus").values('id', 'class_name', 'grade_level', 'section', 'class_teacher_id', 'campus_id'))
    for c in classes:
        c['id'] = str(c['id'])
        c['class_teacher_id'] = str(c['class_teacher_id']) if c['class_teacher_id'] else None
    return JsonResponse(classes, safe=False)


@login_required
def api_periods(request):
    school = _school_for_request(request)
    periods = list(Period.objects.filter(school=_school_for_request(request)).values('id', 'label', 'start_time', 'end_time', 'is_break', 'order'))
    # Convert time fields to string and UUID to string
    for p in periods:
        p['id'] = str(p['id'])
        p['start_time'] = str(p['start_time'])
        p['end_time'] = str(p['end_time'])
    return JsonResponse(periods, safe=False)


@login_required
@require_http_methods(["POST"])
def import_from_academics(request):
    """Synchronise timetable master data from the active school's Academics records."""
    school = _school_for_request(request)
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if not request.user.is_superuser and (not membership or membership.role not in {"admin", "headmaster"}):
        raise PermissionDenied("Only school administrators can synchronise timetable master data.")

    from academics.models import Subject as AcademicSubject, ClassSection, TeacherSubjectAssignment

    counts = {'subjects_created': 0, 'subjects_updated': 0, 'teachers_created': 0,
              'teachers_updated': 0, 'classes_created': 0, 'classes_updated': 0,
              'teacher_subject_links_created': 0}
    teacher_map = {}
    subject_map = {}
    active_campus_count = school.campuses.filter(is_active=True).count()

    with transaction.atomic():
        for source in AcademicSubject.objects.filter(school=school).order_by('pk'):
            code = (source.code or f'A{source.pk}').strip()[:20]
            target = Subject.objects.filter(school=school, academic_subject=source).first()
            if target is None:
                target = Subject.objects.filter(
                    school=school, academic_subject__isnull=True, code=code
                ).first()
            if target is None:
                target = Subject.objects.filter(
                    school=school, academic_subject__isnull=True, name__iexact=source.name
                ).first()
            if target is None:
                target = Subject.objects.create(
                    school=school, academic_subject=source, code=code, name=source.name,
                    periods_per_week=1, color='#6366f1',
                )
                counts['subjects_created'] += 1
            else:
                changed = target.academic_subject_id != source.pk or target.name != source.name
                target.academic_subject = source
                target.name = source.name
                if target.code != code and not Subject.objects.filter(school=school, code=code).exclude(pk=target.pk).exists():
                    target.code = code
                    changed = True
                if changed:
                    target.save()
                    counts['subjects_updated'] += 1
            subject_map[source.pk] = target

        for source in SchoolUser.objects.filter(school=school, role='teacher', is_active=True).select_related('user').order_by('pk'):
            email = portal_email(source.user)
            target, created = Teacher.objects.get_or_create(
                school=school, email=email,
                defaults={'name': source.user.get_full_name() or source.user.username,
                          'available_days': [1, 2, 3, 4, 5], 'max_periods_per_day': 6},
            )
            if created:
                counts['teachers_created'] += 1
            else:
                name = source.user.get_full_name() or source.user.username
                if target.name != name:
                    target.name = name
                    target.save()
                    counts['teachers_updated'] += 1
            teacher_map[source.pk] = target

        for source in ClassSection.objects.filter(school=school).select_related('class_level', 'class_teacher', 'campus').order_by('pk'):
            class_name = f'{source.class_level.name} {source.section_name}'
            if active_campus_count > 1:
                class_name = f'{class_name} ({source.campus.name})'
            class_teacher = teacher_map.get(source.class_teacher_id) if source.class_teacher_id else None
            target = SchoolClass.objects.filter(
                school=school, campus=source.campus, class_name=class_name
            ).first()
            if target is None:
                target = SchoolClass.objects.filter(
                    school=school, campus__isnull=True, class_name=class_name
                ).first()
            created = target is None
            if created:
                target = SchoolClass(
                    school=school, class_name=class_name,
                    grade_level=source.class_level.order or 1,
                    section=source.section_name,
                    class_teacher=class_teacher,
                    campus=source.campus,
                )
            else:
                target.campus = source.campus
                target.grade_level = source.class_level.order or 1
                target.section = source.section_name
                target.class_teacher = class_teacher
            target.save()
            counts['classes_created' if created else 'classes_updated'] += 1

        assignments = TeacherSubjectAssignment.objects.filter(
            school=school, teacher__is_active=True
        ).select_related('teacher', 'subject', 'class_section')
        for assignment in assignments:
            teacher = teacher_map.get(assignment.teacher_id)
            subject = subject_map.get(assignment.subject_id)
            if teacher and subject:
                before = teacher.subjects.filter(pk=subject.pk).exists()
                teacher.subjects.add(subject)
                if not before:
                    counts['teacher_subject_links_created'] += 1

    return JsonResponse({
        'success': True,
        **counts,
        'message': 'Academics and Timetable master data synchronised for this school.',
    })

