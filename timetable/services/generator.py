"""
Timetable Generation Engine

Generates conflict-free timetable entries using a constraint-satisfaction
approach with randomised backtracking. Mirrors the TypeScript original logic.
"""
import random
import logging
from dataclasses import dataclass, field
from typing import List, Optional
from django.db import transaction

logger = logging.getLogger(__name__)

WEEKDAYS = [1, 2, 3, 4, 5]  # Mon–Fri


@dataclass
class ConflictRecord:
    type: str
    description: str
    day_of_week: int = 0
    period_id: int = 0
    teacher_name: Optional[str] = None
    classroom_name: Optional[str] = None
    subject_name: Optional[str] = None

    def to_dict(self):
        return {
            'type': self.type,
            'description': self.description,
            'day_of_week': self.day_of_week,
            'period_id': self.period_id,
            'teacher_name': self.teacher_name,
            'classroom_name': self.classroom_name,
            'subject_name': self.subject_name,
        }


@dataclass
class GenerationOutcome:
    success: bool
    entries_created: int
    conflicts: List[ConflictRecord] = field(default_factory=list)
    message: Optional[str] = None

    def to_dict(self):
        return {
            'success': self.success,
            'entries_created': self.entries_created,
            'conflicts': [c.to_dict() for c in self.conflicts],
            'message': self.message,
        }


def _class_curriculum(timetable):
    """Subjects this class takes and who teaches them, as recorded in Academics.

    Returns (subject ids, {subject id: teacher ids}) in timetable terms; both are
    empty when Academics says nothing, and then every school subject is used.
    """
    from academics.models import ClassSubjectOffering, TeacherSubjectAssignment
    from timetable.models import Subject, Teacher
    from timetable.services.schedule import academic_section

    section = academic_section(timetable.school_class, timetable.academic_year)
    if section is None:
        return set(), {}
    subject_ids = dict(Subject.objects.filter(
        school_id=timetable.school_id, academic_subject__isnull=False
    ).values_list('academic_subject_id', 'id'))
    wanted = {
        subject_ids[pk] for pk in ClassSubjectOffering.objects.filter(
            class_section=section, is_active=True
        ).values_list('subject_id', flat=True) if pk in subject_ids
    }
    teacher_ids = dict(Teacher.objects.filter(
        school_id=timetable.school_id
    ).values_list('email', 'id'))
    teachers = {}
    for assignment in TeacherSubjectAssignment.objects.filter(
        class_section=section, teacher__is_active=True
    ).select_related('teacher__user'):
        subject_id = subject_ids.get(assignment.subject_id)
        if subject_id is None:
            continue
        wanted.add(subject_id)
        teacher_id = teacher_ids.get(portal_email(assignment.teacher.user))
        if teacher_id:
            teachers.setdefault(subject_id, set()).add(teacher_id)
    return wanted, teachers


def portal_email(user):
    """The address that links a timetable teacher to their school account."""
    return (user.email or f'{user.username}@academialink.invalid').strip().lower()


def generate_timetable(timetable_id: str) -> GenerationOutcome:
    """
    Generate timetable entries for a given Timetable record.
    Clears existing entries before generating new ones.
    """
    # Import here to avoid circular imports
    from timetable.models import (
        Timetable, TimetableEntry, Subject, Teacher,
        Classroom, Period
    )
    from timetable.services.schedule import concurrent_entries

    try:
        timetable = Timetable.objects.select_related('school_class').get(pk=timetable_id)
    except Timetable.DoesNotExist:
        return GenerationOutcome(success=False, entries_created=0, message="Timetable not found")

    school = timetable.school

    # Load all periods, separate teaching vs break
    all_periods = list(Period.objects.filter(school=school).order_by('order', 'start_time'))
    teaching_periods = [p for p in all_periods if not p.is_break]

    # Older records may pre-date the period-overlap validation. Refuse to
    # generate against an ambiguous bell schedule rather than risk double-booking.
    period_conflicts = []
    for index, period in enumerate(all_periods):
        for other in all_periods[index + 1:]:
            if period.start_time < other.end_time and period.end_time > other.start_time:
                period_conflicts.append(ConflictRecord(
                    type='PERIOD_OVERLAP',
                    description=(
                        f'"{period.label}" ({period.start_time:%H:%M}-{period.end_time:%H:%M}) '
                        f'overlaps "{other.label}" ({other.start_time:%H:%M}-{other.end_time:%H:%M}). '
                        'Correct the school period structure before generating.'
                    ),
                    period_id=period.pk,
                ))
    if period_conflicts:
        return GenerationOutcome(
            success=False, entries_created=0, conflicts=period_conflicts,
            message='The school period structure contains overlapping periods or breaks. No timetable was changed.',
        )

    if not teaching_periods:
        return GenerationOutcome(
            success=False, entries_created=0,
            message="No teaching periods defined. Please add periods first."
        )

    subjects = list(Subject.objects.filter(school=school))
    class_subjects, class_teachers = _class_curriculum(timetable)
    if class_subjects:
        subjects = [s for s in subjects if s.id in class_subjects]
    if not subjects:
        return GenerationOutcome(
            success=False, entries_created=0,
            message="No subjects defined. Please add subjects first."
        )

    teachers = list(Teacher.objects.filter(school=school).prefetch_related('subjects'))
    if not teachers:
        return GenerationOutcome(
            success=False, entries_created=0,
            message="No teachers defined. Please add teachers first."
        )

    classroom_queryset = Classroom.objects.filter(school=school)
    if timetable.school_class.campus_id:
        classroom_queryset = classroom_queryset.filter(campus_id=timetable.school_class.campus_id)
    classrooms = list(classroom_queryset)
    if not classrooms:
        return GenerationOutcome(
            success=False, entries_created=0,
            message="No classrooms defined. Please add classrooms first."
        )

    # Build subject-id sets per teacher for quick lookup
    teacher_subject_ids = {t.id: set(t.subjects.values_list('id', flat=True)) for t in teachers}

    # Check feasibility
    total_slots = len(WEEKDAYS) * len(teaching_periods)
    total_required = sum(s.periods_per_week for s in subjects)
    if total_required > total_slots:
        return GenerationOutcome(
            success=False, entries_created=0,
            message=(
                f"Impossible schedule: {total_required} periods required but only "
                f"{total_slots} slots available ({len(WEEKDAYS)} days × {len(teaching_periods)} periods)."
            )
        )

    # Lessons of other classes in the same term, drafts included, so that every
    # class can be generated first and published afterwards without clashes.
    other_entries = list(concurrent_entries(timetable))

    # Occupation maps: key = "day-period_id"
    teacher_occupied: dict[int, set] = {}   # teacher_id -> set of "day-period_id"
    classroom_occupied: dict[int, set] = {}  # classroom_id -> set of "day-period_id"
    teacher_day_count: dict[int, dict] = {}  # teacher_id -> {day: count}

    def _slot_key(day, period_id):
        return f"{day}-{period_id}"

    def _mark_teacher(teacher_id, day, period_id):
        key = _slot_key(day, period_id)
        teacher_occupied.setdefault(teacher_id, set()).add(key)
        teacher_day_count.setdefault(teacher_id, {})
        teacher_day_count[teacher_id][day] = teacher_day_count[teacher_id].get(day, 0) + 1

    def _mark_classroom(classroom_id, day, period_id):
        key = _slot_key(day, period_id)
        classroom_occupied.setdefault(classroom_id, set()).add(key)

    def _teacher_free(teacher_id, day, period_id):
        return _slot_key(day, period_id) not in teacher_occupied.get(teacher_id, set())

    def _classroom_free(classroom_id, day, period_id):
        return _slot_key(day, period_id) not in classroom_occupied.get(classroom_id, set())

    def _teacher_day_load(teacher_id, day):
        return teacher_day_count.get(teacher_id, {}).get(day, 0)

    # Pre-populate from other published timetables
    for entry in other_entries:
        _mark_teacher(entry.teacher_id, entry.day_of_week, entry.period_id)
        _mark_classroom(entry.classroom_id, entry.day_of_week, entry.period_id)

    # Build all available slots and shuffle
    all_slots = [{'day': d, 'period_id': p.id} for d in WEEKDAYS for p in teaching_periods]
    random.shuffle(all_slots)

    # Expand subject queue (one entry per period_per_week)
    subject_queue = []
    for s in subjects:
        for _ in range(s.periods_per_week):
            subject_queue.append(s)
    random.shuffle(subject_queue)

    slot_used: set = set()
    generated_entries = []
    conflicts: List[ConflictRecord] = []

    subject_map = {s.id: s for s in subjects}

    for subject in subject_queue:
        eligible_teachers = [t for t in teachers if subject.id in teacher_subject_ids[t.id]]
        if class_teachers.get(subject.id):
            # Academics already says who teaches this subject to this class.
            eligible_teachers = [t for t in teachers if t.id in class_teachers[subject.id]]
        random.shuffle(eligible_teachers)

        if not eligible_teachers:
            conflicts.append(ConflictRecord(
                type='NO_TEACHER',
                description=(
                    f'No teacher assigned to teach "{subject.name}". '
                    f'Assign at least one teacher to this subject.'
                ),
                subject_name=subject.name,
            ))
            continue

        placed = False

        for slot in all_slots:
            slot_key = _slot_key(slot['day'], slot['period_id'])
            if slot_key in slot_used:
                continue

            for teacher in eligible_teachers:
                avail = teacher.available_days or [1, 2, 3, 4, 5]
                if slot['day'] not in avail:
                    continue
                if not _teacher_free(teacher.id, slot['day'], slot['period_id']):
                    continue
                if _teacher_day_load(teacher.id, slot['day']) >= teacher.max_periods_per_day:
                    continue

                available_classrooms = list(classrooms)
                random.shuffle(available_classrooms)
                for classroom in available_classrooms:
                    if not _classroom_free(classroom.id, slot['day'], slot['period_id']):
                        continue

                    generated_entries.append({
                        'school': school,
                        'timetable_id': timetable_id,
                        'day_of_week': slot['day'],
                        'period_id': slot['period_id'],
                        'subject_id': subject.id,
                        'teacher_id': teacher.id,
                        'classroom_id': classroom.id,
                    })
                    slot_used.add(slot_key)
                    _mark_teacher(teacher.id, slot['day'], slot['period_id'])
                    _mark_classroom(classroom.id, slot['day'], slot['period_id'])
                    placed = True
                    break

                if placed:
                    break
            if placed:
                break

        if not placed:
            teacher_names = ', '.join(t.name for t in eligible_teachers)
            conflicts.append(ConflictRecord(
                type='UNPLACEABLE',
                description=(
                    f'Could not place "{subject.name}" — all available slots are occupied. '
                    f'Consider adding more periods or teachers.'
                ),
                teacher_name=teacher_names or None,
                subject_name=subject.name,
            ))

    # Never replace a usable draft with a partial schedule. A generated
    # timetable is accepted only when every required lesson was placed.
    if conflicts:
        logger.warning(
            "Timetable %s generation incomplete: %d/%d candidate lessons placed; existing entries preserved",
            timetable_id, len(generated_entries), total_required,
        )
        return GenerationOutcome(
            success=False,
            entries_created=0,
            conflicts=conflicts,
            message=(
                f"Could not generate a complete timetable. {len(generated_entries)} of "
                f"{total_required} required lessons could be placed; the existing timetable was left unchanged."
            ),
        )

    with transaction.atomic():
        TimetableEntry.objects.filter(timetable_id=timetable_id, school=school).delete()
        entries_to_create = [TimetableEntry(**e) for e in generated_entries]
        TimetableEntry.objects.bulk_create(entries_to_create)
        Timetable.objects.filter(pk=timetable_id, school=school).update(generated_by='auto')

    logger.info(
        "Timetable %s generation complete: %d entries, %d conflicts",
        timetable_id, len(generated_entries), len(conflicts)
    )

    return GenerationOutcome(
        success=True,
        entries_created=len(generated_entries),
        conflicts=[],
        message=f"Successfully generated all {len(generated_entries)} required lessons."
    )


def detect_conflicts(timetable_id: str, published_only: bool = False) -> List[ConflictRecord]:
    """Detect overlapping class, teacher and room bookings without changing data."""
    from timetable.models import Timetable, TimetableEntry
    from timetable.services.schedule import concurrent_entries

    entries = list(
        TimetableEntry.objects.filter(timetable_id=timetable_id)
        .select_related('teacher', 'classroom', 'subject', 'period', 'timetable__school_class')
    )
    timetable = Timetable.objects.filter(pk=timetable_id).select_related('school_class').first()
    if timetable is None:
        return []

    others = list(
        concurrent_entries(timetable, published_only).select_related(
            'teacher', 'classroom', 'subject', 'period', 'timetable__school_class'
        )
    )
    conflicts: List[ConflictRecord] = []

    def overlaps(left, right):
        return (
            left.day_of_week == right.day_of_week
            and left.period.start_time < right.period.end_time
            and left.period.end_time > right.period.start_time
        )

    def add_resource_conflicts(entry, other, other_class):
        slot = f'{entry.get_day_of_week_display()}, {entry.period.label} ({entry.period.start_time:%H:%M}-{entry.period.end_time:%H:%M})'
        if entry.teacher_id == other.teacher_id:
            conflicts.append(ConflictRecord(
                type='TEACHER_CONFLICT',
                description=f'{entry.teacher.name} is also teaching {other_class} during {slot}',
                day_of_week=entry.day_of_week, period_id=entry.period_id,
                teacher_name=entry.teacher.name, subject_name=entry.subject.name,
            ))
        if entry.classroom_id == other.classroom_id:
            conflicts.append(ConflictRecord(
                type='CLASSROOM_CONFLICT',
                description=f'{entry.classroom.room_name} is also used by {other_class} during {slot}',
                day_of_week=entry.day_of_week, period_id=entry.period_id,
                classroom_name=entry.classroom.room_name, subject_name=entry.subject.name,
            ))

    for entry in entries:
        for other in others:
            if overlaps(entry, other):
                add_resource_conflicts(entry, other, other.timetable.school_class.class_name)

    for index, entry in enumerate(entries):
        for other in entries[index + 1:]:
            if not overlaps(entry, other):
                continue
            slot = f'{entry.get_day_of_week_display()}, {entry.period.label}'
            conflicts.append(ConflictRecord(
                type='CLASS_CONFLICT',
                description=f'This class has overlapping lessons ({entry.subject.name} and {other.subject.name}) on {slot}.',
                day_of_week=entry.day_of_week, period_id=entry.period_id,
                subject_name=entry.subject.name,
            ))
            add_resource_conflicts(entry, other, timetable.school_class.class_name)

    return conflicts
