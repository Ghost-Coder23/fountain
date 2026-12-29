"""Business rules for installing and activating school modules."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import ModuleDefinition, SchoolModule


def _school_module(school, module):
    record, _ = SchoolModule.objects.get_or_create(
        school=school,
        module=module,
        defaults={
            "entitlement_status": (
                "pending" if module.requires_subscription else "not_required"
            ),
            "allowed_roles": (
                ["admin", "headmaster", "central_bursar"]
                if module.key in {"basic-finance", "accounting"} else []
            )
        },
    )
    return record


@transaction.atomic
def ensure_core_modules(school):
    """Provision mandatory platform modules for a school without changing legacy data."""
    now = timezone.now()
    core_modules = ModuleDefinition.objects.filter(is_core=True)
    for module in core_modules:
        SchoolModule.objects.get_or_create(
            school=school,
            module=module,
            defaults={
                "is_installed": True,
                "is_enabled": True,
                "entitlement_status": "not_required",
                "allowed_roles": ["admin", "headmaster"] if module.key in {"audit", "access-control"} else [],
                "installed_at": now,
                "enabled_at": now,
            },
        )


def _module_available_to_school(module, school):
    """Use the BC Labs catalogue release state consistently for every school."""
    return module.availability_status == "available"


@transaction.atomic
def install_module(*, school, module_key, actor=None):
    """Record installation only when the catalogue and subscription allow it."""
    module = ModuleDefinition.objects.select_for_update().get(key=module_key)
    if not module.is_listed and not module.is_core:
        raise ValidationError("This module is not currently available to this school.")
    if not _module_available_to_school(module, school):
        raise ValidationError("This application is not available to this school.")

    record = _school_module(school, module)
    if module.requires_subscription and not record.has_valid_entitlement:
        raise ValidationError("An active module subscription is required before installation.")

    record.is_installed = True
    record.installed_at = timezone.now()
    record.installed_by = actor
    record.save(update_fields=("is_installed", "installed_at", "installed_by", "updated_at"))
    return record


@transaction.atomic
def activate_module(*, school, module_key, actor=None):
    """Activate an installed module after checking entitlement and dependencies."""
    module = ModuleDefinition.objects.select_for_update().get(key=module_key)
    if not _module_available_to_school(module, school):
        raise ValidationError("This application is not available to this school.")
    record = SchoolModule.objects.select_for_update().filter(
        school=school, module=module, is_installed=True
    ).first()
    if record is None:
        raise ValidationError("Install this module before activating it.")

    if module.requires_subscription and not record.has_valid_entitlement:
        raise ValidationError("This module requires a valid subscription.")

    dependencies = module.dependency_links.select_related("dependency").all()
    for link in dependencies:
        dependency_record = SchoolModule.objects.filter(
            school=school,
            module=link.dependency,
            is_installed=True,
            is_enabled=True,
        ).first()
        if dependency_record is None:
            raise ValidationError(
                f"Activate the required {link.dependency.name} module first."
            )
        if (
            link.dependency.requires_subscription
            and not dependency_record.has_valid_entitlement
        ):
            raise ValidationError(
                f"The required {link.dependency.name} subscription is not valid."
            )

    record.is_enabled = True
    record.enabled_at = timezone.now()
    record.enabled_by = actor
    record.save(update_fields=("is_enabled", "enabled_at", "enabled_by", "updated_at"))
    return record


@transaction.atomic
def deactivate_module(*, school, module_key):
    """Disable access without deleting installation records or business data."""
    module = ModuleDefinition.objects.select_for_update().get(key=module_key)
    record = SchoolModule.objects.select_for_update().filter(
        school=school, module=module
    ).first()
    if record is None:
        return None
    if module.is_core:
        raise ValidationError("Core platform applications cannot be deactivated.")

    active_dependents = SchoolModule.objects.filter(
        school=school,
        module__dependency_links__dependency=module,
        is_installed=True,
        is_enabled=True,
    ).select_related("module")
    if active_dependents.exists():
        names = ", ".join(item.module.name for item in active_dependents)
        raise ValidationError(
            f"Deactivate dependent modules first: {names}."
        )

    record.is_enabled = False
    record.save(update_fields=("is_enabled", "updated_at"))
    return record


def module_is_active(*, school, module_key):
    """Return whether the school has an application switched on and paid for."""
    installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key=module_key, is_installed=True, is_enabled=True,
    ).first()
    return bool(installation and installation.has_valid_entitlement)


def portal_is_enabled_for_role(*, school, role):
    """Whether the school has enabled its installable family/learner portal."""
    if role not in {"parent", "student"}:
        return True
    installation = SchoolModule.objects.select_related("module").filter(
        school=school, module__key="portals", is_installed=True, is_enabled=True,
    ).first()
    return bool(
        installation
        and installation.has_valid_entitlement
        and (not installation.allowed_roles or role in installation.allowed_roles)
    )


def user_can_access_module(*, user, school, module_key):
    """Shared entitlement and role check for web and API module boundaries."""
    if user.is_superuser:
        return True

    from schools.models import SchoolUser

    membership = SchoolUser.objects.filter(
        user=user, school=school, is_active=True
    ).first()
    if membership is None:
        return False
    # Messaging and announcements are independent school apps, not part of the
    # installable portal shell. Keep their own app permissions authoritative.
    # Only learner/family-facing academic apps are gated by portal entitlement.
    portal_modules = {"students", "fees", "examinations", "attendance", "timetable", "lms"}
    if (
        membership.role in {"parent", "student"}
        and module_key in portal_modules
        and not portal_is_enabled_for_role(school=school, role=membership.role)
    ):
        return False

    installation = SchoolModule.objects.select_related("module").filter(
        school=school,
        module__key=module_key,
        is_installed=True,
        is_enabled=True,
    ).first()
    if installation is None and ModuleDefinition.objects.filter(key=module_key, is_core=True).exists():
        ensure_core_modules(school)
        installation = SchoolModule.objects.select_related("module").filter(
            school=school, module__key=module_key, is_installed=True, is_enabled=True
        ).first()
    if installation is None or not installation.has_valid_entitlement:
        return False
    if membership.role in {"admin", "headmaster"}:
        return True
    # The school's app-level role allow-list is a hard gate for every
    # non-administrator, including parents and custom-role members. A campus
    # bursar is a campus assignment overlay rather than a SchoolUser role, so
    # explicitly preserve that assignment's access to the two bursar apps.
    if installation.allowed_roles and membership.role not in installation.allowed_roles:
        from schools.models import CampusUserAssignment
        campus_bursar_allowed = (
            module_key in {"basic-finance", "fees"}
            and CampusUserAssignment.objects.filter(
                school_user=membership, is_active=True, role="bursar"
            ).exists()
        )
        if not campus_bursar_allowed:
            return False
    # Parent portal access is limited to explicitly enabled
    # modules, and requires at least one active linked child. The allow-list
    # above remains authoritative: a family link never grants an app that
    # the school has excluded for the parent role.
    if membership.role == "parent":
        # Messages, notifications and the child's timetable are addressed to
        # the family; the middleware still limits each of them to own records.
        if module_key not in {
            "students", "fees", "examinations", "attendance",
            "timetable", "communication", "notifications", "ai",
        }:
            return False
        from academics.models import ParentStudentLink
        return ParentStudentLink.objects.filter(
            school=school, parent=membership, student__school=school,
            student__is_active=True, student__is_deleted=False,
        ).exists()
    # Full double-entry accounting is a central finance workspace. Campus
    # bursars use Basic Accounting and cannot open school-wide ledgers.
    if module_key == "accounting" and membership.role != "central_bursar":
        return False
    if membership.custom_role_id:
        role = membership.custom_role
        if not role.is_active or role.school_id != school.pk:
            return False
        from .permissions import permission_module_for
        module_permissions = role.permissions.get(permission_module_for(membership, module_key), {})
        return bool(module_permissions.get("access", module_permissions.get("read", False)))
    if module_key in {"basic-finance", "fees"}:
        from schools.models import CampusUserAssignment
        if CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).exists():
            return True
    return not installation.allowed_roles or membership.role in installation.allowed_roles


@transaction.atomic
def uninstall_module(*, school, module_key):
    """Remove a school's app registration without deleting any business records."""
    module = ModuleDefinition.objects.select_for_update().get(key=module_key)
    record = SchoolModule.objects.select_for_update().filter(
        school=school, module=module
    ).first()
    if record is None or not record.is_installed:
        raise ValidationError("This application is not installed.")

    if module.is_core:
        raise ValidationError("Core platform applications cannot be uninstalled.")
    if module.category == "finance" or module.key in {"fees", "basic-finance", "accounting"}:
        raise ValidationError(
            "Financial applications are protected because they may contain statutory and historical records. Deactivate the application instead."
        )

    installed_dependents = SchoolModule.objects.filter(
        school=school,
        module__dependency_links__dependency=module,
        is_installed=True,
    ).select_related("module")
    if installed_dependents.exists():
        names = ", ".join(item.module.name for item in installed_dependents)
        raise ValidationError(f"Uninstall dependent applications first: {names}.")

    record.is_enabled = False
    record.is_installed = False
    record.save(update_fields=("is_enabled", "is_installed", "updated_at"))
    return record
