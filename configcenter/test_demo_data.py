from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from academics.models import Student, ParentStudentLink
from configcenter.models import DemoDataBatch
from schools.models import School, SchoolUser
from timetable.models import Timetable, TimetableEntry
from hr.models import Employee
from fees.models import FeeInvoice
from library.models import LibraryBook, LibraryCopy
from transport.models import TransportRoute, TransportVehicle
from hostel.models import HostelBuilding, HostelRoom, HostelBed
from inventory.models import AssetCategory, AssetItem
from messaging.models import MessageTemplate, Conversation, Message
from notifications.models import Notification, Announcement, Activity
from canteen.models import MenuItem
from lms.models import LearningCourse, Lesson, Assignment, Submission, Quiz, QuizAttempt
from discipline.models import DisciplineCase, DisciplineIntervention
from reports.models import ReportCardTemplate, ReportDefinition
from results.models import StudentResult, Term, GradeScale


class DemoDataManagerTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Demo Test School", subdomain="demo-test",
            email="demo@example.test", status="active",
        )
        self.admin = get_user_model().objects.create_user(username="demo-admin", password="test")
        SchoolUser.objects.create(school=self.school, user=self.admin, role="admin")
        self.client.force_login(self.admin)

    def test_manager_page_is_available_to_school_admin(self):
        response = self.client.get(reverse("configcenter:demo_data"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Demo Data Manager")
        self.assertContains(response, "never creates a timetable")

    def test_loader_is_idempotent_and_does_not_generate_timetable(self):
        from configcenter.demo_data import load_demo_data
        first, created = load_demo_data(school=self.school, actor=self.admin, size="small")
        second, created_again = load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            Student.objects.filter(
                school=self.school,
                admission_number__startswith=f"DEMO-{self.school.pk}-",
            ).count(),
            8,
        )
        self.assertFalse(Timetable.objects.filter(school=self.school).exists())
        self.assertFalse(TimetableEntry.objects.filter(school=self.school).exists())
        self.assertTrue(Employee.objects.filter(school=self.school, employee_number__startswith="DEMO-EMP-").exists())
        self.assertFalse(FeeInvoice.objects.filter(school=self.school).exists())

    def test_demo_timetable_fixture_maps_multiple_classes_and_generates_without_auto_scheduling(self):
        from academics.academic_extensions import ClassSubjectOffering
        from academics.models import ClassSection, TeacherSubjectAssignment
        from configcenter.demo_data import load_demo_data
        from timetable.models import SchoolClass, Teacher, Classroom, Period
        from timetable.services.schedule import academic_section
        from timetable.services.school_generator import generate_school_timetable

        batch, _ = load_demo_data(school=self.school, actor=self.admin, size="small")
        classes = list(SchoolClass.objects.filter(school=self.school).order_by("grade_level"))
        self.assertEqual(len(classes), 3)
        self.assertEqual(ClassSection.objects.filter(school=self.school, section_name__in=["DEMO", "A"]).count(), 3)
        self.assertEqual(ClassSubjectOffering.objects.filter(school=self.school, is_active=True).count(), 9)
        self.assertEqual(TeacherSubjectAssignment.objects.filter(school=self.school).count(), 27)
        self.assertEqual(Teacher.objects.filter(school=self.school, email__contains="demo.teacher").count(), 3)
        self.assertEqual(Classroom.objects.filter(school=self.school, room_name__startswith="Demo Classroom").count(), 3)
        self.assertEqual(Period.objects.filter(school=self.school, label__startswith="Demo Period").count(), 3)

        for school_class in classes:
            section = academic_section(school_class, batch.records and None)
            self.assertIsNotNone(section, f"{school_class.class_name} must map to an Academics class section")
            self.assertEqual(
                ClassSubjectOffering.objects.filter(
                    class_section=section, academic_year=section.academic_year,
                    is_active=True,
                ).count(),
                3,
            )

        # Loading demo data prepares the scheduler only; it must never create
        # timetable headers or entries behind the administrator's back.
        self.assertFalse(Timetable.objects.filter(school=self.school).exists())
        self.assertFalse(TimetableEntry.objects.filter(school=self.school).exists())

        year_name = classes[0].school.school_academic_years.first().name if hasattr(classes[0].school, "school_academic_years") else None
        if year_name is None:
            from academics.models import AcademicYear
            year_name = AcademicYear.objects.get(school=self.school).name
        outcome = generate_school_timetable(
            school=self.school, academic_year=year_name, term="term1",
            created_by=self.admin,
        )
        self.assertTrue(outcome.success, outcome.message)
        self.assertTrue(outcome.validation_passed)
        self.assertEqual(outcome.classes_scheduled, 3)
        self.assertEqual(outcome.entries_created, 27)
        self.assertEqual(Timetable.objects.filter(school=self.school, academic_year=year_name).count(), 3)
        self.assertEqual(TimetableEntry.objects.filter(school=self.school).count(), 27)

    def test_clear_marks_batch_cleared_and_removes_tracked_demo_students(self):
        from configcenter.demo_data import clear_demo_data, load_demo_data
        batch, _ = load_demo_data(school=self.school, actor=self.admin, size="small")
        batch_id = batch.pk
        clear_demo_data(batch=batch)
        self.assertEqual(
            Student.objects.filter(
                school=self.school,
                admission_number__startswith=f"DEMO-{self.school.pk}-",
            ).count(),
            0,
        )
        self.assertEqual(DemoDataBatch.objects.get(pk=batch_id).status, "cleared")
        from academics.academic_extensions import ClassSubjectOffering
        from academics.models import TeacherSubjectAssignment
        from timetable.models import SchoolClass, Teacher, Classroom, Period
        self.assertFalse(SchoolClass.objects.filter(school=self.school).exists())
        self.assertFalse(ClassSubjectOffering.objects.filter(school=self.school).exists())
        self.assertFalse(TeacherSubjectAssignment.objects.filter(school=self.school).exists())
        self.assertFalse(Teacher.objects.filter(school=self.school, email__contains="demo.teacher").exists())
        self.assertFalse(Classroom.objects.filter(school=self.school, room_name__startswith="Demo Classroom").exists())
        self.assertFalse(Period.objects.filter(school=self.school, label__startswith="Demo Period").exists())
        self.assertFalse(Notification.objects.filter(school=self.school).exists())
        self.assertFalse(Conversation.objects.filter(school=self.school).exists())
        self.assertFalse(MenuItem.objects.filter(school=self.school, name__startswith="Demo ").exists())
        self.assertFalse(LearningCourse.objects.filter(school=self.school, code__startswith="DEMO-LMS-").exists())
        self.assertFalse(DisciplineCase.objects.filter(school=self.school, description__startswith="Fictional demo scenario").exists())
        self.assertFalse(ReportDefinition.objects.filter(school=self.school, name__startswith="Demo ").exists())

    def test_loader_populates_library_transport_hostel_and_inventory(self):
        from configcenter.demo_data import load_demo_data
        load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertEqual(LibraryBook.objects.filter(school=self.school, title__startswith="Demo ").count(), 3)
        self.assertEqual(LibraryCopy.objects.filter(school=self.school, accession_number__startswith=f"DEMO-LIB-{self.school.pk}-").count(), 3)
        self.assertTrue(TransportVehicle.objects.filter(school=self.school, registration_number=f"DEMO-{self.school.pk}-BUS").exists())
        self.assertTrue(TransportRoute.objects.filter(school=self.school, code=f"DEMO-{self.school.pk}-R1").exists())
        self.assertTrue(HostelBuilding.objects.filter(school=self.school, code=f"DEMO-{self.school.pk}-HOSTEL").exists())
        self.assertEqual(HostelRoom.objects.filter(building__school=self.school, name="Demo Dormitory 1").count(), 1)
        self.assertEqual(HostelBed.objects.filter(room__building__school=self.school, notes="Demo bed").count(), 4)
        self.assertEqual(AssetCategory.objects.filter(school=self.school, name="Demo Teaching Equipment").count(), 1)
        self.assertEqual(AssetItem.objects.filter(school=self.school, name__startswith="Demo ").count(), 3)

    def test_loader_creates_parent_links_and_safe_communication_templates(self):
        from configcenter.demo_data import load_demo_data
        load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertEqual(ParentStudentLink.objects.filter(school=self.school).count(), 4)
        self.assertEqual(
            MessageTemplate.objects.filter(
                school=self.school, name="Demo Attendance Notice",
                channel__in=("email", "sms", "whatsapp"),
            ).count(),
            3,
        )
        self.assertFalse(self.school.message_campaigns.exists())
        self.assertFalse(self.school.message_channels.filter(is_enabled=True).exists())

    def test_loader_creates_draft_results_and_does_not_approve_or_lock_them(self):
        from configcenter.demo_data import load_demo_data
        batch, _ = load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertEqual(StudentResult.objects.filter(class_section__school=self.school).count(), 24)
        self.assertEqual(Term.objects.filter(academic_year__school=self.school, term_number=1).count(), 1)
        self.assertTrue(GradeScale.objects.filter(school=self.school).exists())
        self.assertFalse(StudentResult.objects.filter(
            class_section__school=self.school,
        ).exclude(status="draft").exists())
        self.assertFalse(StudentResult.objects.filter(
            class_section__school=self.school, approved_by__isnull=False,
        ).exists())
        self.assertEqual(batch.counts.get("results.studentresult"), 24)

    def test_teacher_cannot_load_demo_data(self):
        teacher = get_user_model().objects.create_user(username="demo-teacher", password="test")
        SchoolUser.objects.create(school=self.school, user=teacher, role="teacher")
        self.client.force_login(teacher)
        response = self.client.post(
            reverse("configcenter:demo_data"),
            {"action": "load", "size": "small"},
        )
        self.assertEqual(response.status_code, 403)

    def test_loader_populates_notifications_chat_and_canteen_catalogue(self):
        from configcenter.demo_data import load_demo_data
        load_demo_data(school=self.school, actor=self.admin, size="small")
        self.assertEqual(Notification.objects.filter(school=self.school).count(), 2)
        self.assertTrue(Announcement.objects.filter(
            school=self.school, title="Demo school announcement",
        ).exists())
        self.assertTrue(Activity.objects.filter(
            school=self.school, verb="loaded demo workspace data",
        ).exists())
        self.assertEqual(Conversation.objects.filter(school=self.school).count(), 1)
        self.assertEqual(Message.objects.filter(
            conversation__school=self.school,
            body__startswith="Hello, this is a sample AcademiaLink",
        ).count(), 1)
        self.assertEqual(MenuItem.objects.filter(
            school=self.school, name__startswith="Demo ",
        ).count(), 3)
        self.assertFalse(self.school.canteen_sales.exists())

    def test_loader_populates_lms_discipline_and_reports(self):
        from configcenter.demo_data import load_demo_data
        load_demo_data(school=self.school, actor=self.admin, size="small")
        course = LearningCourse.objects.get(school=self.school, code=f"DEMO-LMS-{self.school.pk}")
        self.assertTrue(course.is_published)
        self.assertTrue(Lesson.objects.filter(course=course, is_published=True).exists())
        self.assertTrue(Assignment.objects.filter(course=course, is_published=True).exists())
        self.assertTrue(Submission.objects.filter(
            assignment__course=course, status="submitted", score__isnull=True,
        ).exists())
        self.assertTrue(Quiz.objects.filter(course=course, is_published=True).exists())
        self.assertTrue(QuizAttempt.objects.filter(quiz__course=course, status="submitted").exists())
        case = DisciplineCase.objects.get(school=self.school, description__startswith="Fictional demo scenario")
        self.assertTrue(case.restricted)
        self.assertFalse(case.guardian_notified)
        self.assertTrue(DisciplineIntervention.objects.filter(case=case).exists())
        self.assertTrue(ReportCardTemplate.objects.filter(school=self.school, name="Demo Academic Report").exists())
        self.assertEqual(ReportDefinition.objects.filter(school=self.school, name__startswith="Demo ").count(), 3)
