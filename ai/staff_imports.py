import re
import uuid
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import transaction
from django.contrib.auth import get_user_model
from schools.models import Campus, SchoolUser, CampusUserAssignment

User = get_user_model()

STAFF_ROLES = {"teacher", "secretary"}


def prepare_staff_roster(headers, rows, school):
    """Validate and stage staff identities; no accounts are created before approval."""
    aliases = {
        "given_name": "first_name", "surname": "last_name",
        "family_name": "last_name", "work_email": "email",
        "staff_email": "email", "staff_role": "role",
        "campus_name": "campus",
    }
    headers = [aliases.get(key, key) for key in headers]
    rows = [{aliases.get(key, key): value for key, value in row.items()} for row in rows]
    required = {"first_name", "last_name", "email", "role", "campus"}
    missing = required - set(headers)
    if missing:
        raise ValueError(
            "Staff roster is missing required columns: "
            + ", ".join(sorted(missing))
            + ". Required: First Name, Last Name, Work Email, Role and Campus."
        )

    campuses = list(Campus.objects.filter(school=school, is_active=True).order_by("name"))
    campus_by_key = {}
    for campus in campuses:
        campus_by_key[campus.name.casefold()] = campus
        campus_by_key[campus.code.casefold()] = campus
    if not campuses:
        raise ValueError("Create an active campus before importing staff records.")

    existing_emails = {
        value.casefold() for value in SchoolUser.objects.filter(school=school).values_list("user__email", flat=True)
        if value
    }
    seen = set()
    prepared = []
    for line, row in enumerate(rows, start=2):
        first = (row.get("first_name") or "").strip()
        last = (row.get("last_name") or "").strip()
        email = (row.get("email") or "").strip().lower()
        role = (row.get("role") or "").strip().lower().replace(" ", "_")
        campus_value = (row.get("campus") or "").strip()
        if not all((first, last, email, role, campus_value)):
            raise ValueError(f"Row {line} needs First Name, Last Name, Work Email, Role and Campus.")
        if len(first) > 150 or len(last) > 150 or len(email) > 254:
            raise ValueError(f"Row {line} contains a value longer than the supported field length.")
        try:
            validate_email(email)
        except ValidationError as exc:
            raise ValueError(f"Row {line} has an invalid Work Email.") from exc
        if role not in STAFF_ROLES:
            raise ValueError(f"Row {line} has an unsupported role. Staff imports may assign Teacher or Secretary only; assign privileged roles manually.")
        key = email.casefold()
        if key in seen:
            raise ValueError(f"Work email {email} appears more than once in this file.")
        if key in existing_emails:
            raise ValueError(f"Work email {email} already belongs to a member of this school.")
        seen.add(key)
        campus = campus_by_key.get(campus_value.casefold())
        if not campus:
            raise ValueError(f"Row {line} refers to campus '{campus_value}', which is not active in this school.")
        prepared.append({
            "first_name": first, "last_name": last, "email": email, "role": role,
            "campus_id": campus.pk, "campus_name": campus.name,
        })
    return "staff", prepared


@transaction.atomic
def create_staff_roster(batch):
    """Create staff memberships with disabled login until an administrator provisions access."""
    created = 0
    for row in batch.records:
        email = row["email"].strip().lower()
        if SchoolUser.objects.filter(school=batch.school, user__email__iexact=email).exists():
            continue
        username_base = re.sub(r"[^a-zA-Z0-9_.-]+", "-", email.split("@", 1)[0]).strip("-.")[:80] or "staff"
        username = f"al-staff-{username_base}-{uuid.uuid4().hex[:8]}"
        user = User.objects.create_user(
            username=username, email=email,
            first_name=row["first_name"][:150], last_name=row["last_name"][:150],
            is_active=False,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
        membership = SchoolUser.objects.create(
            user=user, school=batch.school, role=row["role"], is_active=True,
        )
        CampusUserAssignment.objects.create(
            school_user=membership, campus_id=row["campus_id"], role=row["role"], is_active=True,
        )
        created += 1
    return created
