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

    # Two synthetic parent accounts demonstrate family access across siblings.
    from academics.models import ParentStudentLink
    parent_users = []
    for parent_index in range(1, 3):
        username = f"academialink_demo_parent{school.pk}_{parent_index:02d}"
        parent_user = User.objects.filter(username=username).first()
        if parent_user is None:
            parent_user = User.objects.create_user(
                username=username, email=f"{username}@example.invalid",
                first_name="Demo", last_name=f"Parent {parent_index}",
            )
            parent_user.set_unusable_password()
            parent_user.save(update_fields=["password"])
            _track(batch, parent_user, counts)
        parent_users.append(parent_user)
        parent_member = SchoolUser.objects.filter(school=school, user=parent_user).first()
        if parent_member is None:
            parent_member = _track(batch, SchoolUser.objects.create(
                school=school, user=parent_user, role="parent",
            ), counts)
        for child in students[(parent_index - 1) * 2: parent_index * 2]:
            if not ParentStudentLink.objects.filter(parent=parent_member, student=child).exists():
                _track(batch, ParentStudentLink.objects.create(
                    school=school, parent=parent_member, student=child,
                    relationship="parent",
                ), counts)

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

    # Assessment setup and draft results. Demo marks are never approved or locked.
    from results.models import (
        AssessmentComponent, GradeScale, StudentResult, StudentResultComponent, Term,
    )
    term = Term.objects.filter(academic_year=academic_year, term_number=1).first()
    if term is None:
        year_days = (academic_year.end_date - academic_year.start_date).days
        term_end = academic_year.start_date + timedelta(days=min(89, max(1, year_days - 1)))
        term = _track(batch, Term.objects.create(
            academic_year=academic_year, term_number=1, name="Demo First Term",
            start_date=academic_year.start_date, end_date=term_end, is_current=False,
        ), counts)

    stage = academic_year.education_stage
    grade_scales = list(GradeScale.objects.filter(school=school, education_stage=stage))
    if not grade_scales:
        for grade, low, high, description in [
            ("A", 80, 100, "Excellent"), ("B", 70, 79.99, "Very good"),
            ("C", 60, 69.99, "Good"), ("D", 50, 59.99, "Satisfactory"),
            ("E", 0, 49.99, "Needs improvement"),
        ]:
            grade_scales.append(_track(batch, GradeScale.objects.create(
                school=school, education_stage=stage, grade=grade,
                min_score=low, max_score=high, description=description,
            ), counts))

    for student_index, student in enumerate(students):
        for subject_index, subject in enumerate(subjects):
            result = StudentResult.objects.filter(
                student=student, subject=subject, term=term,
            ).first()
            if result is None:
                ca_score = float(55 + ((student_index * 7 + subject_index * 9) % 41))
                exam_score = float(50 + ((student_index * 11 + subject_index * 13) % 46))
                result = _track(batch, StudentResult.objects.create(
                    student=student, subject=subject, term=term, class_section=section,
                    continuous_assessment=ca_score, exam_score=exam_score,
                    total_score=round(ca_score * 0.3 + exam_score * 0.7, 2),
                    status="draft", entered_by=marker,
                    teacher_comment="Synthetic draft result for demonstration; not approved.",
                ), counts)
                result.grade = StudentResult.grade_for(result.total_score, grade_scales)
                result.save(update_fields=["grade"])
            # If the school's scheme uses components, populate the configured
            # component records with deterministic sample marks without changing weights.
            applicable = list(result.get_assessment_components())
            if not applicable and school.grading_system in ("multiple_components", "subject_specific"):
                for component_name, weight, order in (("Demo Continuous Assessment", 30, 1), ("Demo Examination", 70, 2)):
                    component = _track(batch, AssessmentComponent.objects.create(
                        school=school, subject=subject, name=component_name,
                        weight=weight, order=order,
                    ), counts)
                    applicable.append(component)
            if applicable:
                total_weight = sum(component.weight for component in applicable)
                if abs(total_weight - 100.0) < 0.01:
                    for component_index, component in enumerate(applicable):
                        if not StudentResultComponent.objects.filter(
                            student_result=result, component=component,
                        ).exists():
                            score = float(58 + ((student_index * 5 + subject_index * 7 + component_index * 11) % 39))
                            _track(batch, StudentResultComponent.objects.create(
                                student_result=result, component=component, score=score,
                            ), counts)
                    if school.grading_system in ("multiple_components", "subject_specific", "custom_weights"):
                        try:
                            result.calculate_total()
                            result.grade = StudentResult.grade_for(result.total_score, grade_scales)
                            result.save(update_fields=["total_score", "grade"])
                        except ValidationError:
                            # Preserve draft data even when the school's pre-existing
                            # grading configuration needs an administrator's attention.
                            pass

    # Fee setup only. We intentionally do not issue invoices or create ledger entries.
    from fees.models import FeeStructure
    if not FeeStructure.objects.filter(school=school, academic_year=academic_year, name="Demo Tuition Fee").exists():
        _track(batch, FeeStructure.objects.create(
            school=school, name="Demo Tuition Fee", class_level=level,
            academic_year=academic_year, billing_cycle="termly",
            amount=Decimal("250.00"), currency="USD", is_mandatory=True,
            description="Synthetic demonstration fee structure; no invoice has been issued.",
        ), counts)

    # Library catalogue and circulation-ready stock. No fines or purchases are posted.
    from library.models import LibraryBook, LibraryCopy, LibraryPolicy
    if not LibraryPolicy.objects.filter(school=school).exists():
        _track(batch, LibraryPolicy.objects.create(
            school=school, loan_period_days=14, max_renewals=1,
            renewal_extension_days=7, fines_enabled=False, fine_per_day=Decimal("0.00"),
        ), counts)
    for index, (title, author, category) in enumerate([
        ("Demo Mathematics Workbook", "AcademiaLink Demo Press", "Mathematics"),
        ("Demo English Reader", "AcademiaLink Demo Press", "Languages"),
        ("Demo Science Essentials", "AcademiaLink Demo Press", "Science"),
    ], start=1):
        book = LibraryBook.objects.filter(school=school, title=title).first()
        if book is None:
            book = _track(batch, LibraryBook.objects.create(
                school=school, title=title, authors=author, category=category,
                publisher="AcademiaLink Demo Press", edition="Demo edition",
                published_year=today.year, language="English",
                description="Fictional catalogue record for product demonstration.",
            ), counts)
        accession = f"DEMO-LIB-{school.pk}-{index:03d}"
        if not LibraryCopy.objects.filter(school=school, accession_number=accession).exists():
            _track(batch, LibraryCopy.objects.create(
                school=school, campus=campus, book=book, accession_number=accession,
                barcode=f"DEMO-BAR-{school.pk}-{index:03d}", shelf_location=f"A-{index}",
                condition="good", status="available", acquired_on=today,
                unit_cost=Decimal("5.00"),
            ), counts)

    # Transport fleet and route setup. No real driver identity or external tracking is used.
    from transport.models import TransportDriver, TransportVehicle, TransportRoute, RouteStop
    driver_code = f"DEMO-DRIVER-{school.pk}"
    driver = TransportDriver.objects.filter(school=school, notes=driver_code).first()
    if driver is None:
        driver = _track(batch, TransportDriver.objects.create(
            school=school, campus=campus, name="Demo Route Driver",
            phone="+263000000000", licence_number="", notes=driver_code,
        ), counts)
    registration = f"DEMO-{school.pk}-BUS"
    vehicle = TransportVehicle.objects.filter(school=school, registration_number=registration).first()
    if vehicle is None:
        vehicle = _track(batch, TransportVehicle.objects.create(
            school=school, campus=campus, registration_number=registration,
            make_model="Demo School Bus", capacity=40, status="available",
            notes="Fictional demonstration vehicle.",
        ), counts)
    route = TransportRoute.objects.filter(school=school, code=f"DEMO-{school.pk}-R1").first()
    if route is None:
        route = _track(batch, TransportRoute.objects.create(
            school=school, campus=campus, name="Demo North Route",
            code=f"DEMO-{school.pk}-R1", description="Synthetic sample route.",
            vehicle=vehicle, driver=driver, departure_time=time(6, 45),
            return_time=time(16, 30), is_active=True,
        ), counts)
    for sequence, stop_name in enumerate(("Demo North Gate", "Demo Central Stop", "Demo School"), start=1):
        if not route.stops.filter(sequence=sequence).exists():
            _track(batch, RouteStop.objects.create(
                route=route, name=stop_name, sequence=sequence,
                pickup_time=time(7, 0 + (sequence - 1) * 10),
                dropoff_time=time(15, 30 + (sequence - 1) * 10),
            ), counts)

    # Hostel capacity setup with synthetic, mixed-gender accommodation.
    from hostel.models import HostelBuilding, HostelRoom, HostelBed
    building = HostelBuilding.objects.filter(school=school, campus=campus, code=f"DEMO-{school.pk}-HOSTEL").first()
    if building is None:
        building = _track(batch, HostelBuilding.objects.create(
            school=school, campus=campus, name="Demo Boarding House",
            code=f"DEMO-{school.pk}-HOSTEL", gender_policy="mixed",
            description="Synthetic demonstration boarding facility.",
        ), counts)
    room = HostelRoom.objects.filter(building=building, name="Demo Dormitory 1").first()
    if room is None:
        room = _track(batch, HostelRoom.objects.create(
            building=building, name="Demo Dormitory 1", room_type="dormitory",
            floor="Ground", capacity=4, notes="Demonstration room.",
        ), counts)
    for index in range(1, 5):
        if not HostelBed.objects.filter(room=room, bed_number=f"D{index:02d}").exists():
            _track(batch, HostelBed.objects.create(
                room=room, bed_number=f"D{index:02d}", notes="Demo bed",
            ), counts)

    # Inventory catalogue and quantities are sample records only; no accounting postings.
    from inventory.models import AssetCategory, AssetItem
    category = AssetCategory.objects.filter(school=school, name="Demo Teaching Equipment").first()
    if category is None:
        category = _track(batch, AssetCategory.objects.create(
            school=school, name="Demo Teaching Equipment",
            description="Synthetic demo inventory category.",
        ), counts)
    for index, item_name in enumerate(("Demo Classroom Projector", "Demo Laptop", "Demo Whiteboard"), start=1):
        if not AssetItem.objects.filter(school=school, campus=campus, name=item_name).exists():
            _track(batch, AssetItem.objects.create(
                school=school, campus=campus, category=category, name=item_name,
                description="Fictional demonstration asset.", quantity=2,
                minimum_quantity=1, unit_cost=Decimal("150.00"),
                condition="Good", location=f"Demo Store {index}",
            ), counts)

    # Communication templates are prepared for review only. No provider is configured
    # and no message, campaign or delivery is sent by loading demo data.
    from messaging.models import MessageTemplate
    for channel in ("email", "sms", "whatsapp"):
        if not MessageTemplate.objects.filter(
            school=school, name="Demo Attendance Notice", channel=channel,
        ).exists():
            _track(batch, MessageTemplate.objects.create(
                school=school, name="Demo Attendance Notice", channel=channel,
                subject="Attendance update" if channel == "email" else "",
                body="Demo notice: attendance information is available in the AcademiaLink parent portal.",
                is_active=True, created_by=actor,
            ), counts)

    # Timetable configuration only. Seed a complete, connected multi-class
    # scheduling fixture, but never generate or publish timetable entries here.
    from timetable.models import Classroom, Period, Subject as TimetableSubject, Teacher, SchoolClass
    from academics.models import TeacherSubjectAssignment
    from academics.academic_extensions import ClassSubjectOffering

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

    # Three rooms give the solver parallel capacity; one shared room would
    # artificially cap the entire school's schedule at fifteen lessons/week.
    for room_index in range(1, 4):
        room_name = f"Demo Classroom {room_index}"
        if not Classroom.objects.filter(school=school, room_name=room_name).exists():
            _track(batch, Classroom.objects.create(
                school=school, campus=campus, room_name=room_name,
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
        elif timetable_subject.periods_per_week != 3:
            # Preserve pre-existing catalogue settings; only newly created demo
            # subjects receive the demo weekly lesson frequency.
            pass
        timetable_subjects.append(timetable_subject)

    timetable_teachers = []
    teacher_members = []
    for index in range(1, 4):
        email = f"demo.teacher{index}.{school.pk}@example.invalid"
        username = f"academialink_demo_timetable_teacher_{school.pk}_{index}"
        teacher_user = User.objects.filter(username=username).first()
        if teacher_user is None:
            teacher_user = User.objects.create_user(
                username=username, email=email,
                first_name="Demo", last_name=f"Timetable Teacher {index}",
            )
            teacher_user.set_unusable_password()
            teacher_user.save(update_fields=["password"])
            _track(batch, teacher_user, counts)

        teacher_member = SchoolUser.objects.filter(school=school, user=teacher_user).first()
        if teacher_member is None:
            teacher_member = _track(batch, SchoolUser.objects.create(
                school=school, user=teacher_user, role="teacher",
            ), counts)
        teacher_members.append(teacher_member)

        teacher = Teacher.objects.filter(school=school, email=email).first()
        if teacher is None:
            teacher = _track(batch, Teacher.objects.create(
                school=school, name=f"Demo Teacher {index}", email=email,
                available_days=[1, 2, 3, 4, 5], max_periods_per_day=6,
            ), counts)
        teacher.subjects.add(*timetable_subjects)
        timetable_teachers.append(teacher)

    # Three Academics sections are mirrored into the timetable app. The first
    # section remains the existing demo learner class; the other two provide
    # cross-class teacher/room clash scenarios for the school-wide solver.
    demo_class_specs = [
        (level, "DEMO", "Demo Grade 4 DEMO", 4),
    ]
    for grade in (5, 6):
        grade_level_name = f"Demo Grade {grade}"
        grade_level = ClassLevel.objects.filter(school=school, name=grade_level_name).first()
        if grade_level is None:
            grade_level = _track(batch, ClassLevel.objects.create(
                school=school, name=grade_level_name,
                education_stage=academic_year.education_stage, order=grade,
            ), counts)
        demo_class_specs.append((grade_level, "A", f"{grade_level_name} A", grade))

    for class_index, (class_level, section_name, class_name, grade_number) in enumerate(demo_class_specs):
        academic_section = ClassSection.objects.filter(
            school=school, campus=campus, class_level=class_level,
            academic_year=academic_year, section_name=section_name,
        ).first()
        if academic_section is None:
            academic_section = _track(batch, ClassSection.objects.create(
                school=school, campus=campus, class_level=class_level,
                academic_year=academic_year, section_name=section_name,
                class_teacher=teacher_members[class_index % len(teacher_members)],
            ), counts)
        elif academic_section.class_teacher_id is None:
            academic_section.class_teacher = teacher_members[class_index % len(teacher_members)]
            academic_section.save(update_fields=["class_teacher"])

        timetable_class = SchoolClass.objects.filter(
            school=school, campus=campus, class_name=class_name,
        ).first()
        if timetable_class is None:
            timetable_class = _track(batch, SchoolClass.objects.create(
                school=school, campus=campus, class_name=class_name,
                grade_level=grade_number, section=section_name,
                class_teacher=timetable_teachers[class_index % len(timetable_teachers)],
            ), counts)

        for academic_subject, timetable_subject in zip(subjects, timetable_subjects):
            offering = ClassSubjectOffering.objects.filter(
                school=school, class_section=academic_section,
                subject=academic_subject, academic_year=academic_year,
            ).first()
            if offering is None:
                _track(batch, ClassSubjectOffering.objects.create(
                    school=school, class_section=academic_section,
                    subject=academic_subject, academic_year=academic_year,
                    is_compulsory=True, is_active=True,
                ), counts)

            # All three synthetic teachers can cover each demo subject. This
            # deliberately creates overlapping eligibility so the solver must
            # coordinate teachers globally rather than scheduling each class
            # independently and discovering clashes afterwards.
            for teacher_member in teacher_members:
                assignment = TeacherSubjectAssignment.objects.filter(
                    school=school, teacher=teacher_member,
                    subject=academic_subject, class_section=academic_section,
                    academic_year=academic_year,
                ).first()
                if assignment is None:
                    _track(batch, TeacherSubjectAssignment.objects.create(
                        school=school, teacher=teacher_member,
                        subject=academic_subject, class_section=academic_section,
                        academic_year=academic_year,
                    ), counts)


    # In-app notifications, announcements and activity feed. These are internal
    # school records addressed to demo accounts; no email/SMS/WhatsApp is sent.
    from notifications.models import Notification, Announcement, Activity
    for recipient, title, body, kind in [
        (actor, "Demo workspace is ready", "Sample records have been loaded for your AcademiaLink demonstration.", "success"),
        (parent_users[0], "Attendance update", "A demo attendance update is available for your linked learner.", "attendance"),
    ]:
        if not Notification.all_objects.filter(
            school=school, recipient=recipient, title=title,
        ).exists():
            _track(batch, Notification.all_objects.create(
                school=school, recipient=recipient, title=title,
                message=body, notification_type=kind,
                link="",
            ), counts)

    announcement_title = "Demo school announcement"
    if not Announcement.all_objects.filter(school=school, title=announcement_title).exists():
        _track(batch, Announcement.all_objects.create(
            school=school, title=announcement_title,
            content="This is a fictional announcement for the AcademiaLink demonstration.",
            audience="all", is_active=True, created_by=marker,
        ), counts)
    activity_verb = "loaded demo workspace data"
    if not Activity.all_objects.filter(
        school=school, actor=marker, verb=activity_verb,
    ).exists():
        _track(batch, Activity.all_objects.create(
            school=school, actor=marker, verb=activity_verb,
            target_type="DemoDataBatch", target_id=str(batch.pk),
            description="Synthetic demonstration data was loaded; no external messages or financial postings were made.",
            is_public=True,
        ), counts)

    # Internal chat preview between the school administrator and a demo parent.
    # It is not connected to an external messaging provider.
    from messaging.models import Conversation, Message
    # Always create a separate demo thread: never append sample content to
    # an existing real parent conversation.
    conversation = _track(batch, Conversation.objects.create(school=school), counts)
    conversation.participants.add(actor, parent_users[0])
    demo_chat_body = "Hello, this is a sample AcademiaLink parent-portal conversation."
    if not conversation.messages.filter(body=demo_chat_body, sender=actor).exists():
        _track(batch, Message.objects.create(
            conversation=conversation, sender=actor, body=demo_chat_body,
            is_read=False,
        ), counts)

    # Canteen menu catalogue only. Sales, meal-account transactions and refunds
    # are deliberately excluded so demo loading cannot create financial activity.
    from canteen.models import MenuItem
    for item_name, category_name, price in [
        ("Demo Breakfast", "Breakfast", Decimal("2.50")),
        ("Demo Lunch", "Lunch", Decimal("4.00")),
        ("Demo Fruit Snack", "Snacks", Decimal("1.00")),
    ]:
        if not MenuItem.objects.filter(
            school=school, campus=campus, name=item_name,
        ).exists():
            _track(batch, MenuItem.objects.create(
                school=school, campus=campus, name=item_name,
                category=category_name,
                description="Fictional canteen menu item for demonstration.",
                price=price, is_available=True,
            ), counts)


    # A dedicated synthetic teacher membership powers LMS course ownership and
    # preserves the same school-role checks used by real teacher accounts.
    teacher_username = f"academialink_demo_lms_teacher_{school.pk}"
    teacher_user = User.objects.filter(username=teacher_username).first()
    if teacher_user is None:
        teacher_user = User.objects.create_user(
            username=teacher_username, email=f"{teacher_username}@example.invalid",
            first_name="Demo", last_name="Learning Teacher",
        )
        teacher_user.set_unusable_password()
        teacher_user.save(update_fields=["password"])
        _track(batch, teacher_user, counts)
    teacher_member = SchoolUser.objects.filter(
        school=school, user=teacher_user,
    ).first()
    if teacher_member is None:
        teacher_member = _track(batch, SchoolUser.objects.create(
            school=school, user=teacher_user, role="teacher",
        ), counts)

    # LMS sample course and learning activities. The sample course and its
    # resources are published for the demo; learner work remains ungraded.
    from lms.models import (
        LearningCourse, Lesson, Assignment, Submission, Quiz, QuizQuestion,
        QuizChoice, QuizAttempt, QuizAnswer,
    )
    course_code = f"DEMO-LMS-{school.pk}"
    course = LearningCourse.objects.filter(school=school, code=course_code).first()
    if course is None:
        course = _track(batch, LearningCourse.objects.create(
            school=school, campus=campus, class_section=section,
            subject=subjects[0], teacher=teacher_member,
            title="Demo Mathematics: Number Skills", code=course_code,
            description="A fictional course used to demonstrate AcademiaLink learning tools.",
            is_published=True,
        ), counts)
    lesson = course.lessons.filter(title="Demo Lesson: Working with Fractions").first()
    if lesson is None:
        lesson = _track(batch, Lesson.objects.create(
            course=course, title="Demo Lesson: Working with Fractions",
            content="Fractions represent equal parts of a whole. This sample lesson is for demonstration only.",
            order=1, is_published=True, created_by=teacher_user,
        ), counts)
    assignment = course.assignments.filter(title="Demo Fraction Practice").first()
    if assignment is None:
        assignment = _track(batch, Assignment.objects.create(
            course=course, title="Demo Fraction Practice",
            instructions="Write two equivalent fractions and explain how you found them.",
            due_at=timezone.now() + timedelta(days=7),
            max_score=Decimal("20.00"), allow_late_submissions=False,
            is_published=True, created_by=teacher_user,
        ), counts)
    sample_student = students[0]
    if not assignment.submissions.filter(student=sample_student).exists():
        _track(batch, Submission.objects.create(
            assignment=assignment, student=sample_student,
            response_text="Demo response: 1/2 is equivalent to 2/4 because both represent one half.",
            status="submitted",
        ), counts)
    quiz = course.quizzes.filter(title="Demo Number Skills Quiz").first()
    if quiz is None:
        quiz = _track(batch, Quiz.objects.create(
            course=course, title="Demo Number Skills Quiz",
            instructions="Choose the equivalent fraction.",
            available_from=timezone.now() - timedelta(minutes=5),
            due_at=timezone.now() + timedelta(days=7),
            time_limit_minutes=10, max_attempts=1,
            is_published=True, created_by=teacher_user,
        ), counts)
    question = quiz.questions.filter(order=1).first()
    if question is None:
        question = _track(batch, QuizQuestion.objects.create(
            quiz=quiz, prompt="Which fraction is equivalent to 1/2?",
            question_type="mcq", points=Decimal("1.00"), order=1,
        ), counts)
    choice = question.choices.filter(text="2/4").first()
    if choice is None:
        choice = _track(batch, QuizChoice.objects.create(
            question=question, text="2/4", is_correct=True, order=1,
        ), counts)
    if not quiz.attempts.filter(student=sample_student).exists():
        attempt = _track(batch, QuizAttempt.objects.create(
            quiz=quiz, student=sample_student, started_at=timezone.now() - timedelta(minutes=2),
            submitted_at=timezone.now(), mcq_score=Decimal("1.00"),
            status="submitted",
        ), counts)
        _track(batch, QuizAnswer.objects.create(
            attempt=attempt, question=question, selected_choice=choice,
        ), counts)

    # Restricted, low-severity fictional discipline example. No guardian
    # notification is marked as sent and the record remains access-restricted.
    from discipline.models import DisciplineCase, DisciplineIntervention
    case_description = "Fictional demo scenario: learner needed a reminder about classroom routines."
    discipline_case = DisciplineCase.objects.filter(
        school=school, student=sample_student, description=case_description,
    ).first()
    if discipline_case is None:
        discipline_case = _track(batch, DisciplineCase.objects.create(
            school=school, campus=campus, student=sample_student,
            incident_date=today - timedelta(days=2), category="behaviour",
            severity="low", description=case_description,
            immediate_action="Teacher provided a supportive reminder.",
            status="open", restricted=True, guardian_notified=False,
            reported_by=teacher_user,
        ), counts)
    if not discipline_case.interventions.filter(
        action_type="Demo supportive follow-up",
    ).exists():
        _track(batch, DisciplineIntervention.objects.create(
            case=discipline_case, action_type="Demo supportive follow-up",
            notes="Fictional follow-up example for demonstrating the intervention workflow.",
            assigned_to=teacher_user, due_date=today + timedelta(days=3),
        ), counts)

    # Report builder configuration and a report-card layout. No PDFs are
    # generated and no result data is published by this setup.
    from reports.models import ReportCardTemplate, ReportDefinition
    if not ReportCardTemplate.objects.filter(
        school=school, name="Demo Academic Report",
    ).exists():
        _track(batch, ReportCardTemplate.objects.create(
            school=school, name="Demo Academic Report", is_default=False,
            page_size="A4", orientation="portrait",
            report_heading="STUDENT ACADEMIC REPORT",
            footer_text="Demo template · AcademiaLink",
            show_admission_number=True, show_grade=True,
            show_attendance=True, show_teacher_comments=True,
        ), counts)
    for report_name, report_type, columns in [
        ("Demo Student Register", "students", ["admission_number", "student_name", "class"]),
        ("Demo Attendance Register", "attendance", ["date", "student", "status"]),
        ("Demo Academic Results", "results", ["student", "subject", "total_score", "grade"]),
    ]:
        if not ReportDefinition.objects.filter(school=school, name=report_name).exists():
            _track(batch, ReportDefinition.objects.create(
                school=school, name=report_name, report_type=report_type,
                columns=columns, filters={"demo": True},
                page_size="A4", orientation="landscape",
                created_by=actor,
            ), counts)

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
