from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from schools.models import Campus
from .models import StudentCampusEnrollment


def _default_campus(school):
    campus = Campus.objects.filter(school=school, is_default=True, is_active=True).first()
    if campus is None:
        campus = Campus.objects.filter(school=school, is_active=True).order_by("id").first()
    if campus is None:
        raise ValidationError("This school has no active campus configured.")
    return campus


@transaction.atomic
def ensure_student_campus_enrollment(*, student, campus=None, actor=None, start_date=None):
    """Create the first campus record for a student without duplicating history."""
    current = StudentCampusEnrollment.objects.select_for_update().filter(
        student=student, is_current=True
    ).first()
    if current:
        return current

    if campus is None and student.current_class_id:
        campus = student.current_class.campus
    if campus is None:
        campus = _default_campus(student.school)
    if campus.school_id != student.school_id or not campus.is_active:
        raise ValidationError("Choose an active campus belonging to this school.")

    return StudentCampusEnrollment.objects.create(
        school=student.school,
        student=student,
        campus=campus,
        start_date=start_date or student.date_joined or timezone.localdate(),
        created_by=actor,
    )


@transaction.atomic
def transfer_student(*, student, destination_campus, transfer_date=None,
                     reason="", destination_class=None, actor=None):
    """Transfer a student while preserving a complete campus enrolment history."""
    transfer_date = transfer_date or timezone.localdate()
    locked_student = type(student).objects.select_for_update().get(pk=student.pk)
    if destination_campus.school_id != locked_student.school_id:
        raise ValidationError("The destination campus must belong to the student's school.")
    if not destination_campus.is_active:
        raise ValidationError("The destination campus is not active.")
    if destination_class is not None and (
        destination_class.school_id != locked_student.school_id
        or destination_class.campus_id != destination_campus.pk
    ):
        raise ValidationError("The destination class must belong to the destination campus.")

    current = StudentCampusEnrollment.objects.select_for_update().filter(
        student=locked_student, is_current=True
    ).first()
    if current is None:
        current = ensure_student_campus_enrollment(
            student=locked_student, actor=actor
        )
    if current.campus_id == destination_campus.pk:
        if destination_class is not None:
            locked_student.current_class = destination_class
            locked_student.save(update_fields=["current_class", "updated_at"])
        return current

    if transfer_date < current.start_date:
        raise ValidationError("The transfer date cannot be earlier than the current campus start date.")

    current.is_current = False
    current.end_date = transfer_date
    current.transfer_reason = reason.strip()
    current.save(update_fields=["is_current", "end_date", "transfer_reason", "updated_at"])

    new_enrollment = StudentCampusEnrollment.objects.create(
        school=locked_student.school,
        student=locked_student,
        campus=destination_campus,
        start_date=transfer_date,
        is_current=True,
        transfer_reason=reason.strip(),
        created_by=actor,
    )
    locked_student.current_class = destination_class
    locked_student.save(update_fields=["current_class", "updated_at"])
    return new_enrollment
