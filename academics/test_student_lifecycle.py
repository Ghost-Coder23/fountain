from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from academics.forms import StudentForm
from academics.models import AcademicYear, ClassLevel, ClassSection, ParentStudentLink, Student, Subject, TeacherSubjectAssignment
from academics.campus_services import ensure_student_campus_enrollment
from schools.models import Campus, School, SchoolUser


class StudentLifecycleTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.other_school = School.objects.create(
            name="Other Student School",
            subdomain="other-student-school",
            email="other-students@example.test",
            status="active",
        )
        self.school = School.objects.create(
            name="Student Lifecycle School",
            subdomain="student-lifecycle",
            email="students@example.test",
            status="active",
        )
        self.campus = Campus.objects.get(school=self.school, code="MAIN")
        self.other_campus = Campus.objects.get(school=self.other_school, code="MAIN")
        self.admin = User.objects.create_superuser(
            username="student-lifecycle-admin",
            email="student-admin@example.test",
            password="test-password",
        )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True,
        )
        self.student_user = User.objects.create_user(
            username="lifecycle-student",
            email="learner@example.test",
            password="test-password",
            first_name="Test",
            last_name="Learner",
        )
        self.membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True,
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school,
            school_user=self.membership, admission_number="STU-LIFE-001",
            gender="M", address="Harare",
        )
        ensure_student_campus_enrollment(student=self.student)

    def test_student_form_rejects_a_class_from_another_school(self):
        level = ClassLevel.objects.create(
            school=self.other_school, name="Grade 1", education_stage="primary",
        )
        year = AcademicYear.objects.create(
            school=self.other_school, campus=self.other_campus, name="2026",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        section = ClassSection.objects.create(
            school=self.other_school, campus=self.other_campus,
            class_level=level, academic_year=year, section_name="A",
        )
        form = StudentForm(
            school=self.school,
            data={
                "first_name": "New", "last_name": "Learner",
                "gender": "F", "address": "Harare",
                "current_class": str(section.pk),
            },
        )
        self.assertFalse(form.is_valid())
        self.assertIn("current_class", form.errors)

    def test_student_form_only_offers_classes_from_accessible_campuses(self):
        from academics.models import AcademicYear, ClassLevel, ClassSection

        other_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        year = AcademicYear.objects.create(
            school=self.school, campus=other_campus, name="2027",
            education_stage="primary", start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
        )
        level = ClassLevel.objects.create(
            school=self.school, name="Grade 1", education_stage="primary",
        )
        north_section = ClassSection.objects.create(
            school=self.school, campus=other_campus, class_level=level,
            academic_year=year, section_name="A",
        )

        form = StudentForm(
            school=self.school,
            campuses=Campus.objects.filter(pk=self.campus.pk),
        )

        self.assertFalse(form.fields["current_class"].queryset.filter(
            pk=north_section.pk
        ).exists())

    def test_archiving_preserves_student_and_disables_school_membership(self):
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school), patch(
            "academics.views.get_accessible_campuses",
            return_value=Campus.objects.filter(school=self.school),
        ):
            response = self.client.post(
                reverse("academics:student_delete", args=[self.student.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.membership.refresh_from_db()
        self.assertFalse(self.student.is_active)
        self.assertFalse(self.membership.is_active)
        self.assertTrue(Student.all_objects.filter(pk=self.student.pk).exists())

    def test_restoring_archived_student_reenables_school_membership(self):
        self.student.is_active = False
        self.student.save(update_fields=["is_active", "updated_at"])
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active", "updated_at"])
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_restore", args=[self.student.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.membership.refresh_from_db()
        self.assertTrue(self.student.is_active)
        self.assertTrue(self.membership.is_active)

    def test_student_directory_and_profile_render_in_academialink_shell(self):
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school), patch(
            "academics.views.get_accessible_campuses",
            return_value=Campus.objects.filter(school=self.school),
        ):
            listing = self.client.get(reverse("academics:student_list"))
            profile = self.client.get(
                reverse("academics:student_detail", args=[self.student.pk])
            )
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "Students")
        self.assertContains(listing, "Test Learner")
        self.assertEqual(profile.status_code, 200)
        self.assertContains(profile, "Student profile")
        self.assertContains(profile, "STU-LIFE-001")

    def test_student_directory_status_filter_shows_archived_records(self):
        self.student.is_active = False
        self.student.save(update_fields=["is_active", "updated_at"])
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active", "updated_at"])
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school), patch(
            "academics.views.get_accessible_campuses",
            return_value=Campus.objects.filter(school=self.school),
        ):
            response = self.client.get(
                reverse("academics:student_list"), {"status": "inactive"}
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Learner")
        self.assertContains(response, "Archived students")

    @patch("academics.views.send_welcome_email")
    def test_admin_can_manually_register_student_and_create_campus_enrollment(self, send_email):
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            with patch("academics.views.get_default_school", return_value=self.school):
                response = self.client.post(
                    reverse("academics:student_add"),
                    {
                        "first_name": "Manual",
                        "last_name": "Admission",
                        "email": "manual.admission@example.test",
                        "gender": "F",
                        "address": "Harare",
                        "phone": "0771234567",
                        "current_class": "",
                        "parent_name": "Guardian",
                        "parent_phone": "0777654321",
                        "parent_email": "guardian@example.test",
                        "date_of_birth": "",
                    },
                )

        self.assertEqual(response.status_code, 302)
        student = Student.objects.get(user__email="manual.admission@example.test")
        self.assertEqual(student.user.get_full_name(), "Manual Admission")
        self.assertEqual(student.school_user.role, "student")
        self.assertTrue(student.admission_number.startswith(str(date.today().year)))
        self.assertTrue(student.campus_enrollments.filter(
            campus=self.campus, is_current=True,
        ).exists())
        self.assertEqual(self.client.session["last_student_password"]["email"], student.user.email)
        send_email.assert_called_once()

    def test_manual_student_registration_rejects_an_existing_account_email(self):
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_add"),
                {
                    "first_name": "Duplicate",
                    "last_name": "Account",
                    "email": self.student_user.email,
                    "gender": "F",
                    "address": "Harare",
                    "phone": "",
                    "current_class": "",
                    "parent_name": "",
                    "parent_phone": "",
                    "parent_email": "",
                    "date_of_birth": "",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already in use")
        self.assertEqual(Student.objects.filter(school=self.school).count(), 1)

    def test_non_admin_cannot_restore_archived_student(self):
        teacher = get_user_model().objects.create_user(
            username="student-lifecycle-teacher", password="test-password",
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True,
        )
        self.student.is_active = False
        self.student.save(update_fields=["is_active", "updated_at"])
        self.client.force_login(teacher)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_restore", args=[self.student.pk])
            )
        self.assertEqual(response.status_code, 403)

    def test_parent_link_rejects_parent_from_another_school(self):
        other_parent_user = get_user_model().objects.create_user(
            username="other-school-parent", password="test-password",
        )
        other_parent = SchoolUser.objects.create(
            user=other_parent_user, school=self.other_school,
            role="parent", is_active=True,
        )
        with self.assertRaises(ValidationError):
            ParentStudentLink.objects.create(
                school=self.school, parent=other_parent, student=self.student,
            )

    def test_parent_link_rejects_non_parent_membership(self):
        with self.assertRaises(ValidationError):
            ParentStudentLink.objects.create(
                school=self.school, parent=self.membership, student=self.student,
            )


class StudentAutocompleteAccessTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Autocomplete School",
            subdomain="autocomplete-school",
            email="autocomplete@example.test",
            status="active",
        )
        self.campus = self.school.campuses.get(code="MAIN")
        self.year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 5", education_stage="primary",
        )
        self.assigned_class = ClassSection.objects.create(
            school=self.school, campus=self.campus, class_level=self.level,
            academic_year=self.year, section_name="A",
        )
        self.other_class = ClassSection.objects.create(
            school=self.school, campus=self.campus, class_level=self.level,
            academic_year=self.year, section_name="B",
        )
        self.subject = Subject.objects.create(
            school=self.school, name="Mathematics",
        )
        self.teacher_user = User.objects.create_user(
            username="autocomplete-teacher", password="test-password",
        )
        self.teacher_membership = SchoolUser.objects.create(
            user=self.teacher_user, school=self.school, role="teacher",
            is_active=True,
        )
        TeacherSubjectAssignment.objects.create(
            school=self.school, teacher=self.teacher_membership,
            subject=self.subject, class_section=self.assigned_class,
            academic_year=self.year,
        )
        self.assigned_student = self._student(
            User, "assigned-learner", "Assigned", "Learner",
            "AUTO-001", self.assigned_class,
        )
        self.unassigned_student = self._student(
            User, "unassigned-learner", "Unassigned", "Learner",
            "AUTO-002", self.other_class,
        )

    def _student(self, User, username, first_name, last_name, admission_number, section):
        user = User.objects.create_user(
            username=username, password="test-password",
            first_name=first_name, last_name=last_name,
        )
        membership = SchoolUser.objects.create(
            user=user, school=self.school, role="student", is_active=True,
        )
        return Student.objects.create(
            user=user, school=self.school, school_user=membership,
            admission_number=admission_number, gender="F", address="Harare",
            current_class=section,
        )

    def _autocomplete(self, user, query="Learner"):
        self.client.force_login(user)
        with patch("academics.views.get_default_school", return_value=self.school), patch(
            "academics.views.get_accessible_campuses",
            return_value=Campus.objects.filter(pk=self.campus.pk),
        ):
            return self.client.get(
                reverse("academics:student_autocomplete"), {"q": query},
            )

    def test_teacher_autocomplete_only_returns_students_in_assigned_classes(self):
        response = self._autocomplete(self.teacher_user)
        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.json()}
        self.assertIn(str(self.assigned_student.pk), returned_ids)
        self.assertNotIn(str(self.unassigned_student.pk), returned_ids)

    def test_parent_autocomplete_only_returns_explicitly_linked_children(self):
        parent_user = get_user_model().objects.create_user(
            username="autocomplete-parent", password="test-password",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership,
            student=self.assigned_student,
        )
        response = self._autocomplete(parent_user)
        self.assertEqual(response.status_code, 200)
        returned_ids = {item["id"] for item in response.json()}
        self.assertEqual(returned_ids, {str(self.assigned_student.pk)})

    def test_student_autocomplete_only_returns_the_signed_in_students_record(self):
        response = self._autocomplete(self.assigned_student.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.json()},
            {str(self.assigned_student.pk)},
        )


    def test_teacher_student_profile_does_not_expose_fee_data_without_fee_permission(self):
        from fees.models import FeeInvoice
        FeeInvoice.objects.create(
            school=self.school, student=self.assigned_student,
            invoice_number="PRIVATE-FEE-001", amount="125.00", currency="USD",
        )
        self.client.force_login(self.teacher_user)
        with patch("academics.views.get_default_school", return_value=self.school), patch(
            "academics.views.get_accessible_campuses",
            return_value=Campus.objects.filter(pk=self.campus.pk),
        ), patch(
            "core.module_access_middleware.get_default_school",
            return_value=self.school,
        ), patch(
            "core.module_access_middleware.user_can_access_module",
            return_value=True,
        ):
            response = self.client.get(
                reverse("academics:student_detail", args=[self.assigned_student.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Fee Invoices")
        self.assertNotContains(response, "PRIVATE-FEE-001")
