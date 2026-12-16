"""Who may download an individual learner's report card."""
import re

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import redirect

from academics.models import ClassSection, ParentStudentLink, Student
from schools.models import SchoolUser

# Named routes in the ``reports`` app that produce one learner's report card.
REPORT_CARD_ROUTES = frozenset({"generate", "export_student_excel"})


def has_learner_report_access(membership, student):
    """Return whether a portal user or teacher may open this learner's report card.

    Parents are limited to linked children, students to their own record and
    teachers to learners in classes they teach. A teacher with a custom role is
    governed by that role's report permissions instead.
    """
    if membership is None or not membership.is_active:
        return False
    if student.school_id != membership.school_id or not student.is_active or student.is_deleted:
        return False
    if membership.role == "parent":
        return ParentStudentLink.objects.filter(
            parent=membership, student=student, is_deleted=False,
        ).exists()
    if membership.role == "student":
        return student.school_user_id == membership.pk
    if membership.role == "teacher" and not membership.custom_role_id:
        return ClassSection.objects.filter(pk=student.current_class_id).filter(
            Q(class_teacher=membership)
            | Q(teacher_subjects__teacher=membership, teacher_subjects__is_deleted=False)
        ).exists()
    return False


def require_learner_report_access(request, school, student, staff_check):
    """Authorise a single report card, deferring to ``staff_check`` for other staff."""
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True,
    ).first() if school else None
    if not request.user.is_superuser and membership:
        if has_learner_report_access(membership, student):
            return membership
        if membership.role in {"parent", "student"}:
            raise PermissionDenied("This report card is not linked to your account.")
    campus = student.current_class.campus if student.current_class_id else None
    return staff_check(request, school, campus)


def attachment_header(filename):
    """A download header that survives quotes, slashes and line breaks in names."""
    safe_name = re.sub(r"[^\w .()-]+", "-", filename).strip()
    return f'attachment; filename="{safe_name}"'


def own_results_redirect(request, school):
    """Send a learner from the staff reports pages to their own results."""
    if request.user.is_superuser:
        return None
    membership = request.user.school_memberships.filter(school=school, is_active=True).first()
    if membership is None or membership.role not in {"parent", "student"}:
        return None
    student = Student.objects.filter(school=school, school_user=membership).first()
    if membership.role == "parent" or student is None:
        raise PermissionDenied("School reports are available to staff only.")
    return redirect("results:student_results", student.pk)
