from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from audittrail.services import record_event
from schools.models import SchoolUser
from .models import SettingDefinition, SettingValue


def coerce_setting_value(definition, raw_value):
    value_type = definition.value_type
    if value_type == "boolean":
        if isinstance(raw_value, bool):
            return raw_value
        normalized = str(raw_value).strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off", ""}:
            return False
        raise ValidationError("Choose On or Off.")
    if value_type == "integer":
        try:
            return int(str(raw_value).strip())
        except (TypeError, ValueError):
            raise ValidationError("Enter a whole number.")
    if value_type == "decimal":
        try:
            value = float(Decimal(str(raw_value).strip()))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError("Enter a valid number.")
        return value
    if value_type == "choice":
        value = str(raw_value)
        allowed = [str(item.get("value")) for item in definition.choices if isinstance(item, dict)]
        if value not in allowed:
            raise ValidationError("Choose one of the available options.")
        return value
    value = str(raw_value).strip()
    if len(value) > 5000:
        raise ValidationError("This value is too long.")
    return value


def get_effective_setting(*, key, school, campus=None, user=None):
    definition = SettingDefinition.objects.get(key=key, is_active=True)
    value = definition.default_value
    source = "Platform default"
    overridden = False
    if user is not None and "user" in definition.allowed_scopes:
        personal = SettingValue.objects.filter(
            school=school, definition=definition, user=user, campus__isnull=True
        ).first()
        if personal:
            value, source, overridden = personal.value, "Personal preference", True
    if campus is not None and "campus" in definition.allowed_scopes:
        campus_value = SettingValue.objects.filter(
            school=school, definition=definition, campus=campus, user__isnull=True
        ).first()
        if campus_value:
            value, source, overridden = campus_value.value, f"Campus · {campus.name}", True
    school_value = SettingValue.objects.filter(
        school=school, definition=definition, campus__isnull=True, user__isnull=True
    ).first()
    if school_value:
        value, source, overridden = school_value.value, "School setting", True
    # The most specific permitted override wins: personal > campus > school > platform.
    if user is not None and "user" in definition.allowed_scopes:
        personal = SettingValue.objects.filter(
            school=school, definition=definition, user=user, campus__isnull=True
        ).first()
        if personal:
            value, source, overridden = personal.value, "Personal preference", True
    return value, source, overridden


@transaction.atomic
def update_setting(*, key, raw_value, school, actor, scope="school", campus=None, reason="", request=None):
    definition = SettingDefinition.objects.select_for_update().get(key=key, is_active=True)
    if scope not in definition.allowed_scopes:
        raise PermissionDenied("This setting cannot be changed at the selected scope.")
    membership = SchoolUser.objects.filter(
        school=school, user=actor, is_active=True
    ).first()
    if scope == "user":
        if not membership and not actor.is_superuser:
            raise PermissionDenied("You are not an active member of this school.")
        target_user = actor
        target_campus = None
    else:
        if not actor.is_superuser and (
            membership is None or membership.role not in {"admin", "headmaster"}
        ):
            raise PermissionDenied("Only school administrators can change school or campus settings.")
        target_user = None
        target_campus = campus if scope == "campus" else None
        if scope == "campus" and (
            target_campus is None or target_campus.school_id != school.pk
        ):
            raise ValidationError("Choose a campus belonging to this school.")

    value = coerce_setting_value(definition, raw_value)
    lookup = {
        "school": school, "definition": definition,
        "campus": target_campus, "user": target_user,
    }
    current = SettingValue.objects.filter(**lookup).first()
    before = current.value if current else definition.default_value
    if current:
        current.value = value
        current.updated_by = actor
        current.reason = str(reason)[:500]
        current.save()
    else:
        current = SettingValue.objects.create(
            **lookup, value=value, updated_by=actor, reason=str(reason)[:500]
        )
    record_event(
        school=school, actor=actor, action="update", module="settings",
        summary=f"Updated setting: {definition.label}",
        obj=current, reason=reason, request=request,
        changes={definition.key: {"before": before, "after": value, "scope": scope}},
    )
    return current


def setting_value_for_scope(*, definition, school, scope="school", campus=None, user=None):
    lookup = {"school": school, "definition": definition, "campus": None, "user": None}
    if scope == "campus":
        lookup["campus"] = campus
    elif scope == "user":
        lookup["user"] = user
    existing = SettingValue.objects.filter(**lookup).first()
    if existing:
        return existing.value, True
    if scope == "campus" and campus:
        return get_effective_setting(key=definition.key, school=school, campus=campus)[0], False
    if scope == "user" and user:
        return get_effective_setting(key=definition.key, school=school, user=user)[0], False
    return definition.default_value, False
