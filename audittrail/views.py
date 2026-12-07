from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils.dateparse import parse_date

from core.utils import get_default_school
from schools.models import SchoolUser
from .models import AuditEvent


@login_required
def audit_dashboard(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        school=school, user=request.user, is_active=True
    ).first()
    if not request.user.is_superuser and (
        membership is None or membership.role not in {"admin", "headmaster", "central_bursar"}
    ):
        raise PermissionDenied("You do not have permission to view the audit trail.")

    events = AuditEvent.objects.filter(school=school).select_related(
        "actor", "campus"
    )
    module = request.GET.get("module", "").strip()[:80]
    action = request.GET.get("action", "").strip()[:16]
    search = request.GET.get("q", "").strip()[:100]
    start = parse_date(request.GET.get("from", ""))
    end = parse_date(request.GET.get("to", ""))
    if module:
        events = events.filter(module=module)
    if action in dict(AuditEvent.ACTION_CHOICES):
        events = events.filter(action=action)
    if start:
        events = events.filter(created_at__date__gte=start)
    if end:
        events = events.filter(created_at__date__lte=end)
    if search:
        from django.db.models import Q
        events = events.filter(
            Q(summary__icontains=search)
            | Q(object_type__icontains=search)
            | Q(object_id__icontains=search)
            | Q(actor__username__icontains=search)
            | Q(actor__email__icontains=search)
        )

    modules = AuditEvent.objects.filter(school=school).values_list(
        "module", flat=True
    ).distinct().order_by("module")
    page_obj = Paginator(events, 30).get_page(request.GET.get("page"))
    return render(request, "audittrail/dashboard.html", {
        "school": school,
        "page_obj": page_obj,
        "events": page_obj.object_list,
        "modules": modules,
        "action_choices": AuditEvent.ACTION_CHOICES,
        "filters": {"module": module, "action": action, "q": search,
                    "from": request.GET.get("from", ""), "to": request.GET.get("to", "")},
    })
