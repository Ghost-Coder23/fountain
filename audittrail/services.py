"""Safe helpers for writing append-only audit events."""
import ipaddress
from .models import AuditEvent


SENSITIVE_KEYS = {
    "password", "password1", "password2", "token", "secret", "api_key",
    "authorization", "csrfmiddlewaretoken",
}


def _safe_changes(changes):
    if not isinstance(changes, dict):
        return {}
    safe = {}
    for key, value in changes.items():
        if str(key).lower() in SENSITIVE_KEYS:
            safe[key] = "[redacted]"
        elif isinstance(value, dict):
            safe[key] = _safe_changes(value)
        elif isinstance(value, (str, int, float, bool)) or value is None:
            safe[key] = value
        elif isinstance(value, (list, tuple)):
            safe[key] = [
                item if isinstance(item, (str, int, float, bool)) or item is None else str(item)
                for item in value[:100]
            ]
        else:
            safe[key] = str(value)[:500]
    return safe


def record_event(
    *, school, actor=None, action="other", module="platform", summary,
    campus=None, obj=None, object_type="", object_id="", changes=None,
    reason="", request=None,
):
    """Record a meaningful action. Call only after the business operation succeeds."""
    if school is None:
        return None
    ip_address = None
    user_agent = ""
    if request is not None:
        candidate_ip = request.META.get("REMOTE_ADDR") or ""
        try:
            ip_address = str(ipaddress.ip_address(candidate_ip)) if candidate_ip else None
        except ValueError:
            ip_address = None
        user_agent = request.META.get("HTTP_USER_AGENT", "")[:500]
    if obj is not None:
        object_type = object_type or obj.__class__.__name__
        object_id = object_id or str(getattr(obj, "pk", ""))
    return AuditEvent.objects.create(
        school=school,
        campus=campus,
        actor=actor,
        action=action if action in dict(AuditEvent.ACTION_CHOICES) else "other",
        module=str(module)[:80],
        object_type=str(object_type)[:120],
        object_id=str(object_id)[:120],
        summary=str(summary)[:500],
        changes=_safe_changes(changes or {}),
        reason=str(reason)[:500],
        ip_address=ip_address,
        user_agent=user_agent,
    )
