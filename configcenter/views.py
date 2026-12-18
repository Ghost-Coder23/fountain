from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.utils import get_default_school
from schools.models import SchoolUser
from core.models import ModuleDefinition
from core.navigation import NavigationGate
from core.platform_views import MODULE_NAVIGATION
from core.services import user_can_access_module
from .models import DemoDataBatch, SettingDefinition
from .services import setting_value_for_scope, update_setting


@login_required
def configuration_dashboard(request, module_key=None):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        school=school, user=request.user, is_active=True
    ).first()
    if not membership and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")

    if request.resolver_match and request.resolver_match.url_name == "demo_data":
        if request.method == "POST":
            if not request.user.is_superuser and (membership is None or membership.role not in {"admin", "headmaster"}):
                raise PermissionDenied("Only school administrators can manage demo data.")
            from .demo_data import clear_demo_data, load_demo_data
            try:
                action = request.POST.get("action")
                if action == "load":
                    batch, created = load_demo_data(
                        school=school, actor=request.user,
                        size=request.POST.get("size", "small"),
                    )
                    messages.success(
                        request,
                        "Demo data loaded." if created else "A demo dataset is already loaded; no duplicate records were created.",
                    )
                elif action == "clear":
                    batch = get_object_or_404(
                        DemoDataBatch, pk=request.POST.get("batch_id"),
                        school=school, status="loaded",
                    )
                    clear_demo_data(batch=batch)
                    messages.success(request, "Only records tracked by that demo batch were cleared.")
                else:
                    raise ValidationError("Choose a valid demo data action.")
            except (ValidationError, PermissionDenied, ValueError) as exc:
                messages.error(request, " ".join(getattr(exc, "messages", [str(exc)])))
            return redirect("configcenter:demo_data")
        return render(request, "configcenter/demo_data.html", {
            "school": school,
            "batches": DemoDataBatch.objects.filter(school=school).order_by("-created_at"),
            "can_manage": request.user.is_superuser or (membership and membership.role in {"admin", "headmaster"}),
        })

    module = None
    if module_key:
        module = get_object_or_404(ModuleDefinition, key=module_key, is_listed=True)
        if not user_can_access_module(user=request.user, school=school, module_key=module.key):
            raise PermissionDenied("You do not have access to this application's settings.")
    definitions = SettingDefinition.objects.filter(
        is_active=True, module_key=module.key if module else ""
    )
    available_scopes = {
        allowed_scope
        for definition in definitions
        for allowed_scope in definition.allowed_scopes
    }
    scope = request.GET.get("scope", "school")
    if membership and membership.role not in {"admin", "headmaster"} and scope == "school" and "scope" not in request.GET:
        scope = "user"
    if scope not in available_scopes:
        scope = "school" if "school" in available_scopes else next(iter(available_scopes), "school")
    campus = None
    if scope == "campus":
        if not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
            raise PermissionDenied("Only school administrators can change campus settings.")
        campus_id = request.GET.get("campus")
        if campus_id:
            from schools.models import Campus
            campus = get_object_or_404(Campus, pk=campus_id, school=school, is_active=True)
    elif scope == "school" and not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
        raise PermissionDenied("Only school administrators can change school settings.")

    if request.method == "POST":
        key = request.POST.get("key", "")
        definition = get_object_or_404(SettingDefinition, key=key, module_key=module.key if module else "", is_active=True)
        try:
            target_scope = request.POST.get("scope", "school")
            target_campus = None
            if target_scope == "campus":
                from schools.models import Campus
                target_campus = get_object_or_404(
                    Campus, pk=request.POST.get("campus"), school=school, is_active=True
                )
            update_setting(
                key=key, raw_value=request.POST.get("value", ""), school=school,
                actor=request.user, scope=target_scope, campus=target_campus,
                reason=request.POST.get("reason", ""), request=request,
            )
            messages.success(request, f"{definition.label} was saved.")
        except (ValidationError, PermissionDenied) as exc:
            messages.error(request, " ".join(getattr(exc, "messages", [str(exc)])))
        query = f"?scope={scope}"
        if campus:
            query += f"&campus={campus.pk}"
        target = reverse("configcenter:module_settings", kwargs={"module_key": module.key}) if module else reverse("configcenter:dashboard")
        return redirect(target + query)

    if scope == "campus" and campus is None:
        definitions = definitions.none()
    if scope not in {"school", "campus", "user"}:
        definitions = definitions.none()
    rows = []
    for definition in definitions:
        if scope not in definition.allowed_scopes:
            continue
        value, overridden = setting_value_for_scope(
            definition=definition, school=school, scope=scope,
            campus=campus, user=request.user,
        )
        rows.append({
            "definition": definition, "value": value, "overridden": overridden,
        })
    campuses = school.campuses.filter(is_active=True).order_by("name")
    module_home_url = ""
    if module:
        module_home_url = NavigationGate(
            user=request.user, school=school, membership=membership
        ).home_url(module.key, MODULE_NAVIGATION.get(module.key, [])) or reverse("core:apps")
    return render(request, "configcenter/dashboard.html", {
        "school": school, "scope": scope, "campus": campus,
        "campuses": campuses, "rows": rows, "module": module,
        "module_home_url": module_home_url, "available_scopes": available_scopes,
    })
