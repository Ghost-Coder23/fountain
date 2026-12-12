import re
import uuid
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from academics.models import Student, StudentCampusEnrollment
from schools.models import Campus, SchoolUser

User = get_user_model()


def prepare_student_roster(headers, rows, school):
    """Validate and stage a roster without creating accounts or student records."""
    aliases = {
        "admission_no": "admission_number", "student_number": "admission_number",
        "student_id": "admission_number", "given_name": "first_name",
        "surname": "last_name", "family_name": "last_name",
        "dob": "date_of_birth", "birth_date": "date_of_birth",
        "student_address": "address", "gender": "gender",
        "student_phone": "phone", "guardian_name": "parent_name",
        "guardian_phone": "parent_phone", "guardian_email": "parent_email",
        "campus_name": "campus",
    }
    rows = [
        {aliases.get(key, key): value for key, value in row.items()}
        for row in rows
    ]
    headers = [aliases.get(key, key) for key in headers]
    required = {"admission_number", "first_name", "last_name", "gender", "address"}
    missing = required - set(headers)
    if missing:
        raise ValueError(
            "Student roster is missing required columns: "
            + ", ".join(sorted(missing))
            + ". Required: Admission Number, First Name, Last Name, Gender and Address."
        )

    campuses = list(Campus.objects.filter(school=school, is_active=True).order_by("name"))
    if not campuses:
        raise ValueError("Create an active campus before importing student records.")
    campus_by_key = {}
    for campus in campuses:
        campus_by_key[campus.name.casefold()] = campus
        campus_by_key[campus.code.casefold()] = campus

    seen = set()
    existing = set(
        Student.objects.filter(admission_number__in=[
            (row.get("admission_number") or "").strip() for row in rows
        ]).values_list("admission_number", flat=True)
    )
    prepared = []
    for line, row in enumerate(rows, start=2):
        admission = (row.get("admission_number") or "").strip()
        first = (row.get("first_name") or "").strip()
        last = (row.get("last_name") or "").strip()
        address = (row.get("address") or "").strip()
        if not all((admission, first, last, address)):
            raise ValueError(f"Row {line} needs Admission Number, First Name, Last Name and Address.")
        if len(admission) > 50 or len(first) > 150 or len(last) > 150:
            raise ValueError(f"Row {line} contains a value longer than the supported field length.")
        key = admission.casefold()
        if key in seen:
            raise ValueError(f"Admission number {admission} appears more than once in this file.")
        if admission in existing:
            raise ValueError(f"Admission number {admission} already exists in this school database.")
        seen.add(key)

        gender_value = (row.get("gender") or "").strip().casefold()
        gender_map = {"m": "M", "male": "M", "boy": "M", "f": "F", "female": "F", "girl": "F", "o": "O", "other": "O"}
        gender = gender_map.get(gender_value)
        if not gender:
            raise ValueError(f"Row {line} has an invalid Gender. Use Male, Female or Other.")

        dob = (row.get("date_of_birth") or row.get("dob") or "").strip()
        if dob:
            try:
                dob = date.fromisoformat(dob[:10]).isoformat()
            except ValueError as exc:
                raise ValueError(f"Row {line} has an invalid Date of Birth. Use YYYY-MM-DD.") from exc

        campus_value = (row.get("campus") or "").strip()
        if campus_value:
            campus = campus_by_key.get(campus_value.casefold())
            if not campus:
                raise ValueError(f"Row {line} refers to campus '{campus_value}', which is not active in this school.")
        elif len(campuses) == 1:
            campus = campuses[0]
        else:
            raise ValueError(f"Row {line} must specify a Campus because this school has multiple active campuses.")

        parent_email = (row.get("parent_email") or row.get("guardian_email") or "").strip()
        if parent_email:
            try:
                validate_email(parent_email)
            except ValidationError as exc:
                raise ValueError(f"Row {line} has an invalid Parent Email.") from exc

        prepared.append({
            "admission_number": admission,
            "first_name": first,
            "last_name": last,
            "gender": gender,
            "date_of_birth": dob,
            "address": address[:4000],
            "phone": (row.get("phone") or row.get("student_phone") or "")[:20],
            "campus_id": campus.pk,
            "campus_name": campus.name,
            "parent_name": (row.get("parent_name") or row.get("guardian_name") or "")[:200],
            "parent_phone": (row.get("parent_phone") or row.get("guardian_phone") or "")[:20],
            "parent_email": parent_email[:254],
        })
    return "students", prepared


@transaction.atomic
def create_student_roster(batch, actor):
    """Create non-login student identities and campus enrolments after admin confirmation."""
    created = 0
    for row in batch.records:
        admission = row["admission_number"]
        if Student.objects.filter(admission_number=admission).exists():
            continue
        username_base = re.sub(r"[^a-zA-Z0-9_.-]+", "-", admission).strip("-.")[:90] or "student"
        username = f"al-student-{username_base}-{uuid.uuid4().hex[:8]}"
        user = User.objects.create_user(
            username=username,
            first_name=row["first_name"][:150],
            last_name=row["last_name"][:150],
            is_active=False,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
        membership = SchoolUser.objects.create(user=user, school=batch.school, role="student", is_active=True)
        student = Student.objects.create(
            user=user,
            school=batch.school,
            school_user=membership,
            admission_number=admission,
            date_of_birth=date.fromisoformat(row["date_of_birth"]) if row.get("date_of_birth") else None,
            gender=row["gender"],
            address=row["address"],
            phone=row.get("phone", ""),
            parent_name=row.get("parent_name", ""),
            parent_phone=row.get("parent_phone", ""),
            parent_email=row.get("parent_email", ""),
        )
        StudentCampusEnrollment.objects.create(
            school=batch.school,
            student=student,
            campus_id=row["campus_id"],
            created_by=actor,
        )
        created += 1
    return created
