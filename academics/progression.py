"""End-of-year progression: promote, repeat, or record a student leaving."""
from django.db import transaction
from django.utils import timezone

from .academic_extensions import StudentAcademicHistory

LEAVING_OUTCOMES = {"withdrawn", "completed"}


def progression_error(source, destination, outcome):
    """Explain why students cannot move between these classes, or return None."""
    if source.pk == destination.pk:
        return "Choose a class in the next academic year."
    if source.school_id != destination.school_id or source.campus_id != destination.campus_id:
        return "Progression must remain within the same school and campus."
    if destination.academic_year.start_date <= source.academic_year.start_date:
        return "The destination must be in a later academic year."
    if outcome == "repeated" and source.class_level_id != destination.class_level_id:
        return "A repeated student must remain in the same class level."
    if outcome == "promoted" and destination.class_level.order < source.class_level.order:
        return "A promoted student cannot move to a lower class level."
    return None


def students_owing_fees(school, students):
    """Students held back by the school's fee-clearance policy, if it is switched on."""
    from configcenter.services import get_effective_setting
    from fees.models import FeeInvoice

    if not get_effective_setting(key="academics.promote_requires_fee_clearance", school=school)[0]:
        return set()
    return set(FeeInvoice.objects.filter(
        school=school, student__in=students, is_void=False, balance__gt=0
    ).values_list("student_id", flat=True))


@transaction.atomic
def record_progression(*, students, source, outcome, actor, destination=None, effective_date=None, notes=""):
    """Write each student's history for the year, then move or close their record."""
    for student in students:
        history = StudentAcademicHistory(
            school_id=source.school_id, student=student, academic_year=source.academic_year,
            class_section=source, outcome=outcome, notes=notes, recorded_by=actor,
            effective_date=effective_date or timezone.localdate(),
        )
        history.full_clean()
        history.save()
        if outcome in LEAVING_OUTCOMES:
            student.is_active = False
            student.save(update_fields=["is_active", "updated_at"])
            student.school_user.is_active = False
            student.school_user.save(update_fields=["is_active", "updated_at"])
        else:
            student.current_class = destination
            student.save(update_fields=["current_class", "updated_at"])
