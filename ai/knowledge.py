"""Product knowledge retrieval for the AcademiaLink assistant.

The knowledge layer combines reviewed product guidance with the live module
catalogue. It deliberately does not expose school records or bypass permissions.
"""
import re
from pathlib import Path

from core.models import ModuleDefinition, SchoolModule


DOC_PATH = Path(__file__).resolve().parent.parent / "docs" / "AI_PRODUCT_KNOWLEDGE.md"


def _tokens(value):
    return {
        token for token in re.findall(r"[a-z0-9]{2,}", (value or "").lower().replace("-", " "))
        if token not in {"what", "when", "where", "which", "with", "from", "that", "this", "have", "does", "how", "can", "the", "and", "for", "are", "you", "your"}
    }


def _documentation_sections():
    """Load the product guide plus reviewed module-specific operational guides."""
    doc_paths = [
        DOC_PATH,
        DOC_PATH.parent / "academic-management.md",
        DOC_PATH.parent / "timetable-management.md",
        DOC_PATH.parent / "admissions-portal-guide.md",
        DOC_PATH.parent / "finance-accounting.md",
        DOC_PATH.parent / "HR_PAYROLL_DESIGN.md",
        DOC_PATH.parent / "HR_PAYROLL_TESTING.md",
    ]
    sections = []
    for path in doc_paths:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        heading = path.stem.replace("-", " ").replace("_", " ").title()
        body = []
        for line in text.splitlines():
            if line.startswith("#"):
                if body:
                    sections.append((heading, "\\n".join(body).strip()))
                heading = line.lstrip("#").strip()
                body = []
            else:
                body.append(line)
        if body:
            sections.append((heading, "\\n".join(body).strip()))
    return [(heading, body) for heading, body in sections if body]

def retrieve_product_documentation(prompt, context_module="", limit=5):
    """Return the most relevant reviewed documentation sections."""
    query_tokens = _tokens(prompt)
    module_tokens = _tokens(context_module.replace("-", " "))
    ranked = []
    for heading, body in _documentation_sections():
        heading_tokens = _tokens(heading)
        body_tokens = _tokens(body)
        score = len(query_tokens & heading_tokens) * 5 + len(query_tokens & body_tokens)
        if module_tokens & (heading_tokens | body_tokens):
            score += 8
        if score:
            ranked.append((score, heading, body))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    selected = ranked[:limit]
    return "\n\n".join(f"## {heading}\n{body}" for _score, heading, body in selected)


def build_product_knowledge_context(*, school, prompt, user, context_module=""):
    """Build safe product context from documentation and live catalogue metadata."""
    from core.permissions import has_school_permission
    from core.services import user_can_access_module

    sections = retrieve_product_documentation(prompt, context_module=context_module)
    modules = ModuleDefinition.objects.filter(is_listed=True).prefetch_related(
        "dependency_links__dependency"
    ).order_by("sort_order", "name")
    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(school=school, module__in=modules)
    }
    lines = []
    for module in modules:
        installation = installations.get(module.pk)
        if module.availability_status == "planned":
            state = "planned; not available to use"
        elif module.availability_status == "in_development":
            state = "in development; do not present as production-ready"
        elif installation and installation.is_installed and installation.is_enabled:
            state = "installed and enabled"
        elif installation and installation.is_installed:
            state = "installed but inactive"
        else:
            state = "available in catalogue; not installed"
        if module.requires_subscription and installation and not installation.has_valid_entitlement:
            state += "; subscription entitlement is not currently valid"
        dependencies = [link.dependency.name for link in module.dependency_links.all()]
        dependency_text = f"; requires {', '.join(dependencies)}" if dependencies else ""
        can_read = user_can_access_module(
            user=user, school=school, module_key=module.key
        ) and has_school_permission(user, module.key, "read", school)
        permission = "user has module access and read permission" if can_read else "user does not currently have module read access"
        features = ", ".join(str(item) for item in (module.features or [])[:12])
        from core.app_navigation import APP_NAVIGATION
        navigation_items = APP_NAVIGATION.get(module.key, []) if can_read else []
        navigation = ", ".join(str(item[0]) for item in navigation_items)
        if not navigation and can_read:
            navigation = ", ".join(
                str(item.get("label") or item.get("name") or item.get("title") or "")
                for item in (module.navigation or []) if isinstance(item, dict)
            )
        details = []
        if module.description:
            details.append(module.description.strip())
        if features:
            details.append("Catalogue features: " + features)
        if navigation:
            details.append("Navigation entries: " + navigation)
        lines.append(
            f"- {module.name} [{module.key}]: {state}{dependency_text}; {permission}."
            + ((" " + " ".join(details)) if details else "")
        )
    membership = user.school_memberships.filter(school=school, is_active=True).first() if hasattr(user, "school_memberships") else None
    role = membership.role if membership else "unknown"
    return (
        "LIVE ACADEMIALINK PRODUCT CATALOGUE (configuration metadata only; not school records)\n"
        f"Signed-in role: {role}. Current contextual module: {context_module or 'not supplied'}.\n"
        "Module states below are the current school's catalogue/install state. Do not say a planned or in-development feature is usable. "
        "A user's lack of read permission means you must not reveal its records or claim access.\n"
        + "\n".join(lines)
        + ("\n\nRELEVANT REVIEWED PRODUCT DOCUMENTATION\n" + sections if sections else
           "\n\nNo matching detailed guide section was found. Give only verified high-level guidance and state when exact screen steps need confirmation.")
    )
