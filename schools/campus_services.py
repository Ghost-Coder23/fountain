from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Campus, CampusUserAssignment, SchoolUser


def get_accessible_campuses(user, school):
    """Return only active campuses the user is authorised to access."""
    campuses = Campus.objects.filter(school=school, is_active=True)
    if user.is_superuser:
        return campuses

    membership = SchoolUser.objects.filter(
        user=user, school=school, is_active=True
    ).first()
    if membership is None:
        return campuses.none()

    if membership.role in {"admin", "headmaster", "central_bursar"}:
        return campuses

    if membership.role == "student":
        from academics.models import Student, StudentCampusEnrollment
        student = Student.objects.filter(
            school=school, school_user=membership
        ).select_related("current_class").first()
        if student is None:
            return campuses.none()
        campus_ids = StudentCampusEnrollment.objects.filter(
            student=student, is_current=True
        ).values_list("campus_id", flat=True)
        if not campus_ids.exists() and student.current_class_id:
            campus_ids = [student.current_class.campus_id]
        return campuses.filter(pk__in=campus_ids)

    if membership.role == "parent":
        from django.db.models import Q
        from academics.models import ParentStudentLink, Student, StudentCampusEnrollment
        child_ids = ParentStudentLink.objects.filter(
            parent=membership, student__school=school
        ).values_list("student_id", flat=True)
        campus_ids = StudentCampusEnrollment.objects.filter(
            student_id__in=child_ids, is_current=True
        ).values_list("campus_id", flat=True)
        legacy_campus_ids = Student.objects.filter(
            school=school, pk__in=child_ids, current_class__isnull=False
        ).values_list("current_class__campus_id", flat=True)
        return campuses.filter(
            Q(pk__in=campus_ids) | Q(pk__in=legacy_campus_ids)
        ).distinct()

    return campuses.filter(
        user_assignments__school_user=membership,
        user_assignments__is_active=True,
    ).distinct()


@transaction.atomic
def assign_user_to_campus(*, school_user, campus, role, is_primary=False):
    """Create/update a campus role without allowing cross-school assignments."""
    if school_user.school_id != campus.school_id:
        raise ValidationError("The user and campus must belong to the same school.")

    valid_roles = {value for value, _label in CampusUserAssignment.ROLE_CHOICES}
    if role not in valid_roles:
        raise ValidationError("Choose a valid campus role.")

    if is_primary:
        CampusUserAssignment.objects.filter(
            school_user=school_user, is_primary=True
        ).update(is_primary=False)

    assignment, _ = CampusUserAssignment.objects.update_or_create(
        school_user=school_user,
        campus=campus,
        defaults={"role": role, "is_active": True, "is_primary": is_primary},
    )
    return assignment
