"""Which timetables run at the same time, and which one is in force now."""
from django.db.models import Q

from timetable.models import Timetable, TimetableEntry


def concurrent_entries(timetable, published_only=False):
    """Lessons of other classes that run in the same weeks as this timetable."""
    others = TimetableEntry.objects.filter(
        school_id=timetable.school_id,
        timetable__academic_year=timetable.academic_year,
    ).exclude(timetable__school_class_id=timetable.school_class_id)
    if timetable.term != 'full_year':
        others = others.filter(timetable__term__in=[timetable.term, 'full_year'])
    if published_only:
        others = others.filter(timetable__published=True)
    return others


def academic_section(school_class, academic_year=None):
    """The Academics class section a timetable class was synchronised from."""
    from academics.models import ClassSection

    sections = ClassSection.objects.filter(
        school_id=school_class.school_id, section_name__iexact=school_class.section,
    ).select_related('class_level', 'academic_year', 'campus')
    if school_class.campus_id:
        sections = sections.filter(campus_id=school_class.campus_id)
    wanted = school_class.class_name.strip().lower()
    matches = [
        section for section in sections
        if wanted in {
            f'{section.class_level.name} {section.section_name}'.lower(),
            f'{section.class_level.name} {section.section_name} ({section.campus.name})'.lower(),
        }
    ]
    matches.sort(key=lambda section: (
        section.academic_year.name != academic_year, not section.academic_year.is_current,
    ))
    return matches[0] if matches else None


def current_period(school, campus_id=None):
    """(academic year name, term codes) for today, as timetables store them."""
    from results.models import Term

    terms = Term.objects.filter(
        academic_year__school=school, academic_year__is_current=True, is_current=True
    ).select_related('academic_year')
    if campus_id:
        terms = terms.filter(academic_year__campus_id=campus_id)
    term = terms.first()
    if term is None:
        return None, set()
    return term.academic_year.name, {f'term{term.term_number}', 'full_year'}


def timetables_in_force(school, school_class=None):
    """One published timetable per class: this term's, or else the latest one."""
    published = Timetable.objects.filter(school=school, published=True).select_related('school_class')
    if school_class is not None:
        published = published.filter(school_class=school_class)
    periods = {}
    chosen = {}
    for timetable in published.order_by('-updated_at'):
        campus_id = timetable.school_class.campus_id
        if campus_id not in periods:
            periods[campus_id] = current_period(school, campus_id)
        year, terms = periods[campus_id]
        is_current = timetable.academic_year == year and timetable.term in terms
        held = chosen.get(timetable.school_class_id)
        if held is None or (is_current and not held[0]):
            chosen[timetable.school_class_id] = (is_current, timetable.pk)
    return [pk for _is_current, pk in chosen.values()]


def slot_clash(timetable, *, day, period_id, teacher_id=None, classroom_id=None, published_only=False):
    """Find another class using a teacher or room during any overlapping time."""
    from timetable.models import Period

    period = Period.objects.filter(school_id=timetable.school_id, pk=period_id).first()
    if period is None:
        return None
    taken = Q()
    if teacher_id:
        taken |= Q(teacher_id=teacher_id)
    if classroom_id:
        taken |= Q(classroom_id=classroom_id)
    if not taken:
        return None
    return concurrent_entries(timetable, published_only).filter(
        taken,
        day_of_week=day,
        period__start_time__lt=period.end_time,
        period__end_time__gt=period.start_time,
    ).select_related('teacher', 'classroom', 'period', 'timetable__school_class').first()
