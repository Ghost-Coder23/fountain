"""Application icons drawn from static/icons/academialink-apps.svg."""
from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()

# Light and deep end of each application's tile colour.
APP_COLOURS = {
    "students": ("#5b8def", "#2f5fd0"),
    "academics": ("#8b6cf0", "#5b3fc9"),
    "attendance": ("#34b990", "#13805f"),
    "examinations": ("#f2a541", "#cf7414"),
    "fees": ("#2fb97c", "#0f7f56"),
    "basic-finance": ("#38b2ac", "#14757b"),
    "accounting": ("#4b76c9", "#27478f"),
    "reports": ("#ef7a5a", "#c84a2d"),
    "ai": ("#9b6bf2", "#c2418c"),
    "timetable": ("#4aa8e8", "#1e6fb8"),
    "inventory": ("#c98a4b", "#8f5a24"),
    "communication": ("#3fb6d3", "#15789a"),
    "notifications": ("#f5b63c", "#d0820c"),
    "library": ("#c0647e", "#8d3350"),
    "transport": ("#f0b429", "#b9770a"),
    "hostel": ("#6f7fe0", "#4350ab"),
    "lms": ("#26a6a0", "#0f6d78"),
    "assets-maintenance": ("#7f8fa6", "#4c5b72"),
    "canteen": ("#f0825a", "#c14f24"),
    "health": ("#f0687f", "#c5314d"),
    "hr-payroll": ("#4f9bd9", "#25619c"),
    "portals": ("#58b368", "#2d7d42"),
    "discipline": ("#7a6fd0", "#4a3f9b"),
    "access-control": ("#5a6b86", "#2f3d57"),
    "audit": ("#6b8a99", "#3a5866"),
}
DEFAULT_COLOURS = ("#6f88ad", "#3f587e")


def _symbol(key):
    return key if key in APP_COLOURS else "app"


@register.simple_tag
def app_icon(module, extra_class=""):
    """Coloured application tile icon."""
    key = getattr(module, "key", module) or ""
    light, deep = APP_COLOURS.get(key, DEFAULT_COLOURS)
    return format_html(
        '<span class="al-icon {}" style="--al-icon-a:{};--al-icon-b:{};--al-icon-cut:{}" aria-hidden="true">'
        '<svg focusable="false"><use href="{}#{}"></use></svg></span>',
        extra_class, light, deep, deep,
        static("icons/academialink-apps.svg"), _symbol(key),
    )


@register.simple_tag
def app_glyph(module, cut="#172b4d"):
    """Single-colour version for menus and headings."""
    key = getattr(module, "key", module) or ""
    return format_html(
        '<svg class="al-glyph" style="--al-icon-cut:{}" aria-hidden="true" focusable="false">'
        '<use href="{}#{}"></use></svg>',
        cut, static("icons/academialink-apps.svg"), _symbol(key),
    )


@register.simple_tag(takes_context=True)
def can_use_app(context, module_key):
    """Whether the signed-in person may read an application's pages."""
    from core.permissions import has_school_permission
    from core.services import user_can_access_module
    request = context["request"]
    cache = request.__dict__.setdefault("_app_access", {})
    if module_key not in cache:
        school = context.get("current_school")
        cache[module_key] = bool(
            school
            and user_can_access_module(user=request.user, school=school, module_key=module_key)
            and has_school_permission(request.user, module_key, "read", school)
        )
    return cache[module_key]
