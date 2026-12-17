from core.utils import get_default_school
"""Notifications views"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied
from django.db import transaction
from fees.models import FeeInvoice
from .models import Notification, Announcement, Activity
from .utils import active_announcements, create_announcement_notifications, log_activity
from schools.models import SchoolUser
from django.utils import timezone
from django.utils.dateparse import parse_datetime


def _active_member(request, school):
    """Return the caller's membership; a platform superuser may not have one."""
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if school_user is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")
    return school_user


def _can_manage_announcements(request, school_user):
    return request.user.is_superuser or (
        school_user is not None and school_user.role in ('headmaster', 'admin')
    )


@login_required
def notification_list(request):
    school = get_default_school()
    _active_member(request, school)
    own = Notification.objects.filter(recipient=request.user, school=school)
    # Evaluate before marking as read, otherwise nothing is ever shown as new.
    notifications = list(own.order_by('-created_at')[:50])
    own.filter(is_read=False).update(is_read=True)
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    return render(request, 'notifications/notification_list.html', {
        'notifications': notifications,
        'can_view_delivery_log': _can_manage_announcements(request, membership),
    })


@login_required
@require_POST
def mark_read(request, pk):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if school_user is None:
        raise PermissionDenied("You are not an active member of this school.")
    notif = get_object_or_404(
        Notification, pk=pk, recipient=request.user, school=school
    )
    notif.is_read = True
    notif.save()
    return JsonResponse({'status': 'ok'})


@login_required
def unread_count(request):
    school = get_default_school()
    count = Notification.objects.filter(recipient=request.user, school=school, is_read=False).count()
    return JsonResponse({'count': count})


@login_required
def delivery_log(request):
    """School-admin view of exactly who received each in-app notification."""
    school = get_default_school()
    membership = _active_member(request, school)
    if not _can_manage_announcements(request, membership):
        raise PermissionDenied("Only school administrators can view notification delivery history.")

    queryset = Notification.objects.filter(school=school).select_related("recipient")
    search = request.GET.get("q", "").strip()[:100]
    kind = request.GET.get("type", "").strip()
    if search:
        from django.db.models import Q
        queryset = queryset.filter(
            Q(title__icontains=search) | Q(message__icontains=search)
            | Q(recipient__first_name__icontains=search)
            | Q(recipient__last_name__icontains=search)
            | Q(recipient__username__icontains=search)
            | Q(recipient__email__icontains=search)
        )
    if kind in dict(Notification.TYPE_CHOICES):
        queryset = queryset.filter(notification_type=kind)

    from django.core.paginator import Paginator
    page_obj = Paginator(queryset.order_by("-created_at"), 50).get_page(request.GET.get("page"))
    recipient_ids = {item.recipient_id for item in page_obj.object_list}
    roles = {
        item.user_id: item.get_role_display() if hasattr(item, "get_role_display") else item.role.replace("_", " ").title()
        for item in SchoolUser.objects.filter(
            school=school, user_id__in=recipient_ids, is_active=True
        )
    }
    for item in page_obj.object_list:
        item.recipient_role = roles.get(item.recipient_id, "Former / inactive member")

    return render(request, "notifications/delivery_log.html", {
        "page_obj": page_obj,
        "search": search,
        "selected_type": kind,
        "type_choices": Notification.TYPE_CHOICES,
        "total_count": queryset.count(),
    })


@login_required
def announcements(request):
    school = get_default_school()
    school_user = _active_member(request, school)
    can_manage = _can_manage_announcements(request, school_user)
    active = active_announcements(
        school, None if can_manage else school_user.role
    ).select_related('created_by__user')
    return render(request, 'notifications/announcements.html', {
        'announcements': active,
        'school_user': school_user,
        'can_manage_announcements': can_manage,
    })


@login_required
def create_announcement(request):
    school = get_default_school()
    school_user = _active_member(request, school)
    from configcenter.services import get_effective_setting
    if not bool(get_effective_setting(
        key="notifications.allow_announcements", school=school
    )[0]):
        messages.error(request, "School announcements are disabled in Notifications settings.")
        return redirect('notifications:announcements')
    if not _can_manage_announcements(request, school_user):
        messages.error(request, "No permission.")
        return redirect('notifications:announcements')

    audiences = dict(Announcement.AUDIENCE_CHOICES)
    values = {'title': '', 'content': '', 'audience': 'all'}
    if request.method == 'POST':
        values = {
            'title': request.POST.get('title', '').strip(),
            'content': request.POST.get('content', '').strip(),
            'audience': request.POST.get('audience', 'all'),
        }
        if not values['title'] or not values['content']:
            messages.error(request, 'Enter a title and a message before publishing.')
        elif len(values['title']) > 200:
            messages.error(request, 'Keep the title within 200 characters.')
        elif values['audience'] not in audiences:
            messages.error(request, 'Choose who should receive this announcement.')
        else:
            with transaction.atomic():
                ann = Announcement.objects.create(
                    school=school, created_by=school_user, is_active=True, **values
                )
                sent = create_announcement_notifications(ann)
                log_activity(school, request.user, 'created announcement', 'Announcement', ann.pk, f"Created announcement '{ann.title}' for {ann.audience}")
            if sent:
                messages.success(request, f'Announcement published. {sent} active member(s) were notified.')
            else:
                messages.warning(request, f'Announcement published, but there are no active members in "{audiences[ann.audience]}" to notify yet.')
            return redirect('notifications:announcements')
    return render(request, 'notifications/create_announcement.html', {
        'school_user': school_user, 'values': values, 'audience_choices': Announcement.AUDIENCE_CHOICES,
    })


@login_required
@require_POST
def withdraw_announcement(request, pk):
    """Take an announcement off the board; notifications already sent stay in inboxes."""
    school = get_default_school()
    if not _can_manage_announcements(request, _active_member(request, school)):
        raise PermissionDenied("Only school administrators can withdraw announcements.")
    ann = get_object_or_404(Announcement, pk=pk, school=school, is_active=True)
    ann.is_active = False
    ann.save(update_fields=['is_active'])
    log_activity(school, request.user, 'withdrew announcement', 'Announcement', ann.pk, f"Withdrew announcement '{ann.title}'")
    messages.success(request, f"'{ann.title}' was withdrawn. Notifications already delivered are not recalled.")
    return redirect('notifications:announcements')


@login_required
def activity_feed(request):
    school = get_default_school()
    since = request.GET.get('since')
    _active_member(request, school)
    try:
        limit = min(max(int(request.GET.get('limit', 50)), 1), 200)
    except ValueError:
        limit = 50
    qs = Activity.objects.filter(school=school)
    if since:
        try:
            dt = parse_datetime(since)
            if dt:
                qs = qs.filter(created_at__gt=dt)
        except Exception:
            pass
    items = qs.order_by('created_at')[:limit]
    data = []
    for a in items:
        data.append({
            'id': a.id,
            'actor': a.actor.user.get_full_name() if a.actor and a.actor.user else str(a.actor),
            'verb': a.verb,
            'target_type': a.target_type,
            'target_id': a.target_id,
            'description': a.description,
            'created_at': a.created_at.isoformat(),
        })
    return JsonResponse(data, safe=False)


@login_required
def audit_log(request):
    school = get_default_school()
    if not _can_manage_announcements(request, _active_member(request, school)):
        raise PermissionDenied("You do not have permission to view the audit log.")

    # Recent activities
    activities = Activity.objects.filter(school=school).select_related('actor__user').order_by('-created_at')[:200]

    # Users with last login info (exclude students)
    users = SchoolUser.objects.filter(school=school).exclude(role='student').select_related('user').order_by('-user__last_login')

    return render(request, 'notifications/audit_log.html', {
        'activities': activities,
        'users': users,
    })


@login_required
@require_POST
def undo_void_invoice(request, pk):
    """Allow undoing a void within a short grace period (e.g., 10 minutes)."""
    school = get_default_school()
    inv = get_object_or_404(FeeInvoice, pk=pk, school=school)
    # only allow undo if invoice was just voided and has a replacement
    if not getattr(inv, 'is_void', False) or not inv.replacements.exists():
        return JsonResponse({'ok': False, 'error': 'No recent void found'}, status=400)
    # check grace period (10 minutes)
    now = timezone.now()
    if not inv.voided_at or (now - inv.voided_at).total_seconds() > 600:
        return JsonResponse({'ok': False, 'error': 'Grace period expired'}, status=400)
    # perform undo: delete replacement and clear void on original
    try:
        # assume only one replacement created immediately
        rep = inv.replacements.first()
        # delete replacement (and any zero payments created) only if it has no confirmed payments
        if rep.payments.filter(status='confirmed').exists():
            return JsonResponse({'ok': False, 'error': 'Replacement already has payments'}, status=400)
        rep.delete()
        inv.is_void = False
        inv.void_reason = ''
        inv.voided_at = None
        inv.voided_by = None
        inv.status = 'unpaid'
        inv.save()
        return JsonResponse({'ok': True})
    except Exception as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=500)
