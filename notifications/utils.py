"""
Notifications utility functions
SMS is stubbed - integrate Africa's Talking / any provider later by replacing send_sms()
"""
from django.urls import reverse

from .models import Notification, SMSLog, Activity
from schools.models import SchoolUser


def log_activity(school, actor, verb, target_type='', target_id='', description=''):
    """Create an activity log entry for audit trail."""
    from django.contrib.auth.models import User
    if isinstance(actor, str):
        try:
            actor = SchoolUser.objects.get(user__username=actor, school=school)
        except SchoolUser.DoesNotExist:
            return
    elif isinstance(actor, User):
        try:
            actor = SchoolUser.objects.get(user=actor, school=school)
        except SchoolUser.DoesNotExist:
            return
    Activity.objects.create(
        school=school,
        actor=actor,
        verb=verb,
        target_type=target_type,
        target_id=str(target_id) if target_id else '',
        description=description,
    )


def send_sms(school, phone, name, message):
    """
    STUB: Log the SMS locally. Replace this function body with
    real SMS provider SDK (e.g. Africa's Talking) when ready.
    """
    SMSLog.objects.create(
        school=school,
        recipient_phone=phone,
        recipient_name=name,
        message=message,
        status='stub',
        provider_response='SMS gateway not configured. Message logged only.',
    )


def notify_user(school, user, title, message, notification_type='info', link=''):
    """Create an in-app notification for a user"""
    Notification.objects.create(
        school=school,
        recipient=user,
        title=title,
        message=message,
        notification_type=notification_type,
        link=link,
    )


def _linked_parent_members(school, student):
    """Return active parent accounts explicitly linked to this student, with email fallback."""
    parents = SchoolUser.objects.filter(
        school=school, role="parent", is_active=True
    ).select_related("user")
    linked = parents.filter(child_links__student=student).distinct()
    if linked.exists():
        return linked
    if student.parent_email:
        return parents.filter(user__email__iexact=student.parent_email)
    return parents.none()


def notify_absences(school, session, absent_students):
    """Notify parents of absent students"""
    for student in absent_students:
        msg = (
            f"Dear Parent/Guardian, {student.user.get_full_name()} was marked ABSENT "
            f"on {session.date} at {school.name}. "
            f"Please contact the school if this is an error."
        )
        # SMS to parent
        if student.parent_phone:
            send_sms(school, student.parent_phone, student.parent_name, msg)
        # In-app notification to every linked parent account. Older records may
        # only carry the parent's email address.
        parents = SchoolUser.objects.filter(school=school, role='parent', is_active=True)
        recipients = list(parents.filter(child_links__student=student).select_related('user').distinct())
        if not recipients and student.parent_email:
            recipients = list(parents.filter(user__email__iexact=student.parent_email).select_related('user'))
        for parent in recipients:
            notify_user(
                school, parent.user,
                f"Absence Alert: {student.user.get_full_name()}",
                msg,
                notification_type='attendance',
                link=reverse('attendance:parent_attendance', args=[student.pk]),
            )


def notify_fee_reminder(school, invoice):
    """Send fee reminder to parent"""
    student = invoice.student
    msg = (
        f"Dear {student.parent_name}, this is a fee reminder. "
        f"Invoice #{invoice.invoice_number} for {student.user.get_full_name()} "
        f"is {invoice.get_status_display()}. "
        f"Balance: {invoice.currency} {invoice.balance}. "
        f"Please contact {school.name} to settle this amount."
    )
    if student.parent_phone:
        send_sms(school, student.parent_phone, student.parent_name, msg)
    for parent in _linked_parent_members(school, student):
        notify_user(
            school, parent.user,
            f"Fee reminder: {student.user.get_full_name()}",
            msg,
            notification_type="fee",
        )


def notify_results_published(school, term):
    """Notify all parents that results are available"""
    from academics.models import Student
    students = Student.objects.filter(school=school, is_active=True)
    for student in students:
        msg = (
            f"Dear {student.parent_name}, {term.name} results for "
            f"{student.user.get_full_name()} are now available on {school.name} portal."
        )
        if student.parent_phone:
            send_sms(school, student.parent_phone, student.parent_name, msg)
        for parent in _linked_parent_members(school, student):
            notify_user(
                school, parent.user,
                f"Results published: {student.user.get_full_name()}",
                msg,
                notification_type="result",
            )


def active_announcements(school, role=None):
    """Current announcements, limited to the ones addressed to a role.

    Leave the role out for people who manage announcements for everyone.
    """
    from django.db.models import Q
    from django.utils import timezone
    from .models import Announcement
    active = Announcement.objects.filter(school=school, is_active=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
    )
    if role is None:
        return active
    audience = {"teacher": "teachers", "parent": "parents", "student": "students"}.get(role)
    return active.filter(audience__in=["all", audience] if audience else ["all"])


def create_announcement_notifications(announcement):
    """Create in-app notifications for all relevant users and return how many"""
    from schools.models import SchoolUser
    school = announcement.school
    members = SchoolUser.objects.filter(school=school, is_active=True).select_related('user')

    role_map = {
        'all': None,
        'teachers': 'teacher',
        'parents': 'parent',
        'students': 'student',
        'headmaster': 'headmaster',
        'admin': 'admin',
    }
    target_roles = role_map.get(announcement.audience, announcement.audience)
    if isinstance(target_roles, str):
        target_roles = [target_roles]
    
    sent = 0
    for member in members:
        if target_roles is None or member.role in target_roles:
            sent += 1
            notify_user(
                school, member.user,
                announcement.title,
                announcement.content,
                notification_type='announcement',
                link=reverse('notifications:announcements'),
            )
    return sent
