"""Who may enter examination marks, and for which classes and subjects."""
from academics.models import TeacherSubjectAssignment


def get_marks_assignments(user, school):
    """Return the teaching assignments that limit a user's marks entry.

    Teachers may only enter marks for the subjects and classes assigned to them.
    ``None`` means the user is not limited by teaching assignments; role and
    campus permissions are still enforced separately by the calling view.
    """
    if user.is_superuser:
        return None
    membership = user.school_memberships.filter(school=school, is_active=True).first()
    if membership is None or membership.role != "teacher":
        return None
    return TeacherSubjectAssignment.objects.filter(
        teacher=membership, class_section__school=school, is_deleted=False,
    )


def can_enter_marks(assignments, class_section, subject):
    """Check a class and subject (or their ids) against ``get_marks_assignments``."""
    return assignments is None or assignments.filter(
        class_section=class_section, subject=subject,
    ).exists()
