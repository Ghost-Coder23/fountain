"""Safe, declarative validation for AcademiaLink extension manifests.

A manifest is metadata only. Validation never imports, executes, installs, or
loads extension code.
"""
import re

from core.models import ModuleDefinition


KEY_RE = re.compile(r"^[a-z][a-z0-9-]{1,79}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
PACKAGE_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
ALLOWED_FIELDS = {
    "schema_version", "key", "name", "version", "description",
    "category", "publisher", "package", "dependencies",
}
REQUIRED_FIELDS = {"schema_version", "key", "name", "version", "description", "category", "package"}


def validate_module_manifest(payload):
    """Return (normalised_manifest, errors, warnings) without executing code."""
    errors, warnings = [], []
    if not isinstance(payload, dict):
        return {}, ["The manifest root must be a JSON object."], []

    unknown = sorted(set(payload) - ALLOWED_FIELDS)
    if unknown:
        errors.append("Unsupported manifest fields: " + ", ".join(unknown) + ".")
    missing = sorted(REQUIRED_FIELDS - set(payload))
    if missing:
        errors.append("Missing required fields: " + ", ".join(missing) + ".")

    value = dict(payload)
    if value.get("schema_version") != "1.0":
        errors.append('schema_version must be "1.0".')

    key = value.get("key")
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        errors.append("key must be a lowercase slug (letters, numbers and hyphens).")

    name = value.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        errors.append("name must contain 1–120 characters.")

    version = value.get("version")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        errors.append("version must use semantic versioning, for example 1.0.0.")

    description = value.get("description")
    if not isinstance(description, str) or not description.strip() or len(description) > 2000:
        errors.append("description must contain 1–2000 characters.")

    categories = {choice[0] for choice in ModuleDefinition.CATEGORY_CHOICES}
    if value.get("category") not in categories:
        errors.append("category must be one of: " + ", ".join(sorted(categories)) + ".")

    package = value.get("package")
    if not isinstance(package, str) or not PACKAGE_RE.fullmatch(package):
        errors.append("package must be a dotted Python package path, not a file path.")

    publisher = value.get("publisher", "External developer")
    if not isinstance(publisher, str) or not publisher.strip() or len(publisher) > 120:
        errors.append("publisher must contain 1–120 characters.")

    dependencies = value.get("dependencies", [])
    if not isinstance(dependencies, list) or any(
        not isinstance(item, str) or not KEY_RE.fullmatch(item) for item in dependencies
    ):
        errors.append("dependencies must be a list of valid module keys.")
    elif len(dependencies) != len(set(dependencies)):
        errors.append("dependencies must not contain duplicates.")
    elif key in dependencies:
        errors.append("A module cannot depend on itself.")
    elif dependencies:
        available = set(ModuleDefinition.objects.values_list("key", flat=True))
        missing_dependencies = sorted(set(dependencies) - available)
        if missing_dependencies:
            warnings.append(
                "Dependencies not yet registered in the AcademiaLink catalogue: "
                + ", ".join(missing_dependencies) + "."
            )

    if isinstance(key, str) and KEY_RE.fullmatch(key):
        existing = ModuleDefinition.objects.filter(key=key).first()
        if existing:
            warnings.append(
                "This key is already registered as a catalogue module; publishing would require an explicit update review."
            )

    normalised = {
        "schema_version": value.get("schema_version"),
        "key": key,
        "name": name.strip() if isinstance(name, str) else name,
        "version": version,
        "description": description.strip() if isinstance(description, str) else description,
        "category": value.get("category"),
        "publisher": publisher.strip() if isinstance(publisher, str) else publisher,
        "package": package,
        "dependencies": dependencies if isinstance(dependencies, list) else [],
    }
    return normalised, errors, warnings
