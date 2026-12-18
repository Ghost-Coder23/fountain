from datetime import date, timedelta, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from academics.models import AcademicYear, ClassLevel, ClassSection, Student, Subject
from attendance.models import AttendanceRecord, AttendanceSession
from configcenter.models import DemoDataBatch
from schools.models import SchoolUser


SIZE_COUNTS = {"small": 8, "medium": 24, "full": 60}


def _track(batch, obj, counts):
    label = obj._meta.label_lower
    batch.records.append({"model": label, "pk": str(obj.pk)})
    counts[label] = counts.get(label, 0) + 1
    return obj


@transaction.atomic
def load_demo_data(*, school, actor, size="small"):
    if size not in SIZE_COUNTS:
        raise ValidationError("Choose small, medium or full demo data.")
    active = DemoDataBatch.objects.filter(school=school, status="loaded").first()
    if active:
        return active, False

    campus = school.campuses.filter(is_active=True, is_default=True).first() or school.campuses.filter(is_active=True).first()
    if campus is None:
        raise ValidationError("Create an active campus before loading demo data.")

    batch = DemoDataBatch.objects.create(school=school, created_by=actor, size=size)
    counts = {}
    today = timezone.localdate()
    academic_year = AcademicYear.objects.filter(school=school, campus=campus).order_by("-start_date").first()
    if academic_year is None:
        academic_year = _track(batch, AcademicYear.objects.create(
            school=school, campus=campus, name=f"Demo {today.year}",
            start_date=date(today.year, 1, 1), end_date=date(today.year, 12, 31),
            education_stage="primary", is_current=False,
        ), counts)

    level_name = "Demo Grade 4"
    level = ClassLevel.objects.filter(school=school, name=level_name).first()
    if level is None:
        level = _track(batch, ClassLevel.objects.create(
            school=school, name=level_name, education_stage=academic_year.education_stage, order=4,
        ), counts)

    subjects = []
    for name, code in [("Demo Mathematics", "DMATH"), ("Demo English", "DENG"), ("Demo Science", "DSCI")]:
        subject = Subject.objects.filter(school=school, code=code).first()
        if subject is None:
            subject = _track(batch, Subject.objects.create(
                school=school, name=name, code=code, description="Fictional demo subject.",
            ), counts)
        subjects.append(subject)

    section = ClassSection.objects.filter(
        school=school, campus=campus, class_level=level,
        academic_year=academic_year, section_name="DEMO",
    ).first()
    if section is None:
        section = _track(batch, ClassSection.objects.create(
            school=school, campus=campus, class_level=level,
            academic_year=academic_year, section_name="DEMO",
        ), counts)

    User = get_user_model()
    students = []
    for index in range(1, SIZE_COUNTS[size] + 1):
        username = f"academialink_demo_s{school.pk}_{index:03d}"
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username, email=f"{username}@example.invalid",
                first_name=["Tariro", "Tendai", "Nyasha", "Kundai"][index % 4],
                last_name=["Moyo", "Ncube", "Dube", "Sibanda"][index % 4],
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            _track(batch, user, counts)

        membership = SchoolUser.objects.filter(school=school, user=user).first()
        if membership is None:
            membership = _track(batch, SchoolUser.objects.create(
                school=school, user=user, role="student",
            ), counts)

        admission_number = f"DEMO-{school.pk}-{index:04d}"
        student = Student.objects.filter(admission_number=admission_number).first()
        if student is None:
            student = _track(batch, Student.objects.create(
                user=user, school=school, school_user=membership,
                admission_number=admission_number,
                date_of_birth=date(2014, 1, 1) + timedelta(days=index * 11),
                gender="F" if index % 2 else "M",
                address="Demo address, Zimbabwe", current_class=section,
                parent_name=f"Demo Guardian {index}", parent_phone="",
                parent_email="",
            ), counts)
        students.append(student)

    marker = SchoolUser.objects.filter(school=school, user=actor, is_active=True).first()
    session_date = today - timedelta(days=1)
    session = AttendanceSession.objects.filter(
        school=school, class_section=section, date=session_date,
    ).first()
    if session is None:
        session = _track(batch, AttendanceSession.objects.create(
            school=school, class_section=section, date=session_date,
            marked_by=marker,
        ), counts)
    for index, student in enumerate(students):
        if not AttendanceRecord.objects.filter(session=session, student=student).exists():
            _track(batch, AttendanceRecord.objects.create(
                session=session, student=student,
                status="absent" if index % 9 == 0 else ("late" if index % 7 == 0 else "present"),
                notes="Demo attendance record",
            ), counts)

    # HR sample master data. Payroll runs, payments and statutory calculations are never created.
    from hr.models import Department, Employee, JobPosition
    department = Department.objects.filter(school=school, code="DEMO-OPS").first()
    if department is None:
        department = _track(batch, Department.objects.create(
            school=school, campus=campus, code="DEMO-OPS",
            name="Demo School Operations", description="Synthetic demo department.",
        ), counts)
    position = JobPosition.objects.filter(school=school, code="DEMO-TEACH").first()
    if position is None:
        position = _track(batch, JobPosition.objects.create(
            school=school, campus=campus, department=department,
            code="DEMO-TEACH", title="Demo Teacher", approved_headcount=3,
            description="Synthetic demo position.",
        ), counts)
    for index, (first_name, last_name) in enumerate([
        ("Demo", "Teacher"), ("Demo", "Bursar"), ("Demo", "Administrator"),
    ], start=1):
        employee_number = f"DEMO-EMP-{school.pk}-{index:03d}"
        if not Employee.objects.filter(school=school, employee_number=employee_number).exists():
            _track(batch, Employee.objects.create(
                school=school, employee_number=employee_number,
                first_name=first_name, last_name=f"{last_name} {index}",
                hire_date=date(today.year, 1, 15), primary_campus=campus,
                department=department, position=position,
                notes="Fictional demo employee record.",
            ), counts)

    # Fee setup only. We intentionally do not issue invoices or create ledger entries.
    from fees.models import FeeStructure
    if not FeeStructure.objects.filter(school=school, academic_year=academic_year, name="Demo Tuition Fee").exists():
        _track(batch, FeeStructure.objects.create(
            school=school, name="Demo Tuition Fee", class_level=level,
            academic_year=academic_year, billing_cycle="termly",
            amount=Decimal("250.00"), currency="USD", is_mandatory=True,
            description="Synthetic demonstration fee structure; no invoice has been issued.",
        ), counts)

    # Timetable configuration only. No timetable or timetable entries are created.
    from timetable.models import Classroom, Period, Subject as TimetableSubject, Teacher
    for label, start, end, order, is_break in [
        ("Demo Period 1", time(8, 0), time(8, 40), 1, False),
        ("Demo Period 2", time(8, 45), time(9, 25), 2, False),
        ("Demo Break", time(9, 25), time(9, 45), 3, True),
        ("Demo Period 3", time(9, 45), time(10, 25), 4, False),
    ]:
        if not Period.objects.filter(school=school, label=label).exists():
            _track(batch, Period.objects.create(
                school=school, label=label, start_time=start, end_time=end,
                order=order, is_break=is_break,
            ), counts)
    if not Classroom.objects.filter(school=school, room_name="Demo Classroom 1").exists():
        _track(batch, Classroom.objects.create(
            school=school, campus=campus, room_name="Demo Classroom 1",
            capacity=40, room_type="standard",
        ), counts)
    timetable_subjects = []
    for academic_subject in subjects:
        timetable_subject = TimetableSubject.objects.filter(school=school, academic_subject=academic_subject).first()
        if timetable_subject is None:
            timetable_subject = _track(batch, TimetableSubject.objects.create(
                school=school, academic_subject=academic_subject, name=academic_subject.name,
                code=academic_subject.code or f"DEMO{academic_subject.pk}", periods_per_week=3,
            ), counts)
        timetable_subjects.append(timetable_subject)

    for index in range(1, 4):
        email = f"demo.teacher{index}.{school.pk}@example.invalid"
        teacher = Teacher.objects.filter(school=school, email=email).first()
        if teacher is None:
            teacher = _track(batch, Teacher.objects.create(
                school=school, name=f"Demo Teacher {index}", email=email,
                available_days=[1, 2, 3, 4, 5], max_periods_per_day=6,
            ), counts)
        teacher.subjects.add(*timetable_subjects)

    batch.counts = counts
    batch.save(update_fields=["records", "counts"])
    return batch, True


@transaction.atomic
def clear_demo_data(*, batch):
    batch = DemoDataBatch.objects.select_for_update().get(pk=batch.pk, status="loaded")
    for item in reversed(batch.records):
        try:
            app_label, model_name = item["model"].split(".", 1)
            content_type = ContentType.objects.get(app_label=app_label, model=model_name)
            model = content_type.model_class()
            if model is not None:
                model._base_manager.filter(pk=item["pk"]).delete()
        except (ContentType.DoesNotExist, KeyError, ValueError):
            continue
    batch.status = "cleared"
    batch.cleared_at = timezone.now()
    batch.records = []
    batch.save(update_fields=["status", "cleared_at", "records"])
    return batch
