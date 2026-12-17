from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from academics.models import AcademicYear, AdmissionApplication, ClassLevel, ClassSection, Student, StudentCampusEnrollment, ParentStudentLink
from schools.models import Campus, CampusUserAssignment, School, SchoolUser
from core.models import ModuleDefinition, SchoolModule
from messaging.models import ChannelConfiguration, CommunicationConsent, MessageCampaign


class AdmissionsWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.other_school = School.objects.create(
            name="Other Admissions School", subdomain="other-admissions",
            email="other-admissions@example.test", status="active",
        )
        self.school = School.objects.create(
            name="Admissions Test School", subdomain="admissions-test",
            email="admissions@example.test", status="active",
        )
        self.campus = Campus.objects.get(school=self.school, code="MAIN")
        self.other_campus = Campus.objects.get(school=self.other_school, code="MAIN")
        self.year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2027",
            education_stage="primary", start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31), is_current=True,
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 1", education_stage="primary", order=1,
        )
        self.section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=self.year, campus=self.campus,
        )
        self.admin = User.objects.create_superuser(
            username="admissions-admin", email="admin@admissions.test",
            password="test-password",
        )
        self.students_module, _ = ModuleDefinition.objects.get_or_create(
            key="students",
            defaults={"name": "Students", "app_label": "academics", "is_core": True, "category": "academic"},
        )
        self.fees_module, _ = ModuleDefinition.objects.get_or_create(
            key="fees",
            defaults={"name": "Fees", "app_label": "fees", "category": "finance"},
        )
        self.examinations_module, _ = ModuleDefinition.objects.get_or_create(
            key="examinations",
            defaults={"name": "Examinations", "app_label": "results", "category": "academic"},
        )
        self.attendance_module, _ = ModuleDefinition.objects.get_or_create(
            key="attendance",
            defaults={"name": "Attendance", "app_label": "attendance", "category": "operations"},
        )
        for module in (self.students_module, self.fees_module, self.examinations_module, self.attendance_module):
            SchoolModule.objects.update_or_create(
                school=self.school, module=module,
                defaults={"is_installed": True, "is_enabled": True},
            )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True,
        )
        self.application = AdmissionApplication.objects.create(
            school=self.school, campus=self.campus, academic_year=self.year,
            class_level=self.level, first_name="Amina", last_name="Moyo",
            gender="F", address="Harare", guardian_name="Tendai Moyo",
            guardian_phone="0770000000",
        )

    def _school_scope(self):
        return (
            patch("academics.views.get_default_school", return_value=self.school),
            patch(
                "academics.views.get_accessible_campuses",
                return_value=Campus.objects.filter(school=self.school),
            ),
        )

    def test_publishing_admissions_portal_prepares_campaigns_for_enabled_consented_channels(self):
        recipients = {
            "whatsapp": "263771234567",
            "sms": "+263771234567",
            "email": "guardian@example.test",
        }
        for channel, recipient in recipients.items():
            config = ChannelConfiguration.objects.create(
                school=self.school, channel=channel, provider=channel, is_enabled=True,
            )
            if channel == "whatsapp":
                config.set_credentials('{"admissions_portal_body_url_parameter": true}')
                config.save(update_fields=["encrypted_credentials", "credentials_updated_at", "updated_at"])
            CommunicationConsent.objects.create(
                school=self.school, channel=channel, recipient=recipient,
                is_granted=True, consent_source="Signed parent consent",
                recorded_by=self.admin,
            )

        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:toggle_public_admission_portal"),
                {"enabled": "true"},
            )

        self.assertEqual(response.status_code, 302)
        campaigns = MessageCampaign.objects.filter(school=self.school)
        self.assertEqual(campaigns.count(), 3)
        self.assertEqual(set(campaigns.values_list("channel", flat=True)), set(recipients))
        for campaign in campaigns:
            self.assertEqual(campaign.status, "blocked")
            self.assertEqual(campaign.recipients, [recipients[campaign.channel]])
            self.assertEqual(campaign.deliveries.count(), 0)

    def test_application_number_is_generated_and_unique(self):
        another = AdmissionApplication.objects.create(
            school=self.school, campus=self.campus, academic_year=self.year,
            first_name="Brian", last_name="Dube", gender="M", address="Harare",
            guardian_name="Grace Dube", guardian_phone="0771111111",
        )
        self.assertTrue(self.application.application_number.startswith("APP-"))
        self.assertNotEqual(self.application.application_number, another.application_number)

    def test_application_rejects_cross_school_campus(self):
        invalid = AdmissionApplication(
            school=self.school, campus=self.other_campus, academic_year=self.year,
            first_name="Invalid", last_name="Applicant", gender="F",
            address="Harare", guardian_name="Guardian", guardian_phone="0772222222",
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_rejected_application_requires_a_reason(self):
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_review", args=[self.application.pk]),
                {"status": "rejected", "review_notes": ""},
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "submitted")

    def test_accepted_application_can_be_enrolled_into_student_record(self):
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "enrolled")
        self.assertIsNotNone(self.application.student_id)
        student = Student.objects.get(pk=self.application.student_id)
        self.assertEqual(student.user.get_full_name(), "Amina Moyo")
        self.assertEqual(student.parent_name, "Tendai Moyo")
        self.assertEqual(student.current_class, self.section)
        self.assertTrue(StudentCampusEnrollment.objects.filter(
            student=student, campus=self.campus, is_current=True,
        ).exists())

    def test_repeating_enrolment_does_not_create_a_second_student(self):
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        url = reverse("academics:admission_enrol", args=[self.application.pk])

        with scope, campuses:
            first_response = self.client.post(url)
        self.assertEqual(first_response.status_code, 302)
        self.application.refresh_from_db()
        enrolled_student_id = self.application.student_id
        self.assertIsNotNone(enrolled_student_id)

        with scope, campuses:
            second_response = self.client.post(url)
        self.assertEqual(second_response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "enrolled")
        self.assertEqual(self.application.student_id, enrolled_student_id)
        self.assertEqual(Student.objects.filter(school=self.school).count(), 1)

    def test_rejected_application_cannot_be_enrolled(self):
        self.application.status = "rejected"
        self.application.review_notes = "Admission requirements were not met."
        self.application.save(update_fields=["status", "review_notes", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "rejected")
        self.assertIsNone(self.application.student_id)
        self.assertEqual(Student.objects.filter(school=self.school).count(), 0)

    def test_teacher_cannot_enrol_an_accepted_application(self):
        teacher = get_user_model().objects.create_user(
            username="admissions-enrol-teacher", password="test-password",
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True,
        )
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(teacher)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 403)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "accepted")
        self.assertIsNone(self.application.student_id)

    def test_multiple_eligible_sections_require_an_explicit_choice(self):
        second_section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="B",
            academic_year=self.year, campus=self.campus,
        )
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "accepted")
        self.assertIsNone(self.application.student_id)
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk]),
                {"class_section": str(second_section.pk)},
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.student.current_class, second_section)

    def test_enrolment_rejects_a_section_from_another_campus(self):
        another_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        other_year = AcademicYear.objects.create(
            school=self.school, campus=another_campus, name="2027",
            education_stage="primary", start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31), is_current=True,
        )
        other_section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="X",
            academic_year=other_year, campus=another_campus,
        )
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk]),
                {"class_section": str(other_section.pk)},
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "accepted")
        self.assertIsNone(self.application.student_id)

    def test_enrolment_waits_until_an_eligible_section_exists(self):
        self.section.delete()
        self.application.status = "accepted"
        self.application.save(update_fields=["status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "accepted")
        self.assertIsNone(self.application.student_id)

    def test_enrolment_links_an_existing_parent_account_to_the_student(self):
        parent_user = get_user_model().objects.create_user(
            username="existing-parent", email="guardian@example.test",
            password="test-password", first_name="Tendai", last_name="Moyo",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        self.application.guardian_email = "guardian@example.test"
        self.application.status = "accepted"
        self.application.save(update_fields=["guardian_email", "status", "updated_at"])
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_enrol", args=[self.application.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.application.refresh_from_db()
        self.assertTrue(ParentStudentLink.objects.filter(
            parent=parent_membership, student=self.application.student,
            school=self.school, relationship="guardian",
        ).exists())



    @patch("academics.views.send_welcome_email")
    def test_admin_can_invite_new_parent_and_link_selected_children(self, send_email):
        student_user = get_user_model().objects.create_user(
            username="invite-child", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027010", gender="F", address="Harare",
        )
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            with patch("academics.views.get_default_school", return_value=self.school):
                response = self.client.post(
                    reverse("academics:parent_invite"),
                    {
                        "first_name": "Rudo", "last_name": "Moyo",
                        "email": "rudo.parent@example.test",
                        "relationship": "guardian", "students": [str(student.pk)],
                    },
                )
        self.assertEqual(response.status_code, 302)
        parent_user = get_user_model().objects.get(email="rudo.parent@example.test")
        self.assertFalse(parent_user.has_usable_password())
        parent_membership = SchoolUser.objects.get(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        self.assertTrue(ParentStudentLink.objects.filter(
            parent=parent_membership, student=student, relationship="guardian",
        ).exists())
        send_email.assert_called_once()

    @patch("academics.views.send_welcome_email")
    def test_invite_can_add_existing_account_to_school_as_parent(self, send_email):
        existing_user = get_user_model().objects.create_user(
            username="existing-parent-global", email="global-parent@example.test",
            password="existing-password", first_name="Tariro", last_name="Ncube",
        )
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            with patch("academics.views.get_default_school", return_value=self.school):
                response = self.client.post(
                    reverse("academics:parent_invite"),
                    {"first_name": "Tariro", "last_name": "Ncube",
                     "email": "global-parent@example.test", "relationship": "parent"},
                )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SchoolUser.objects.filter(
            user=existing_user, school=self.school, role="parent", is_active=True,
        ).exists())
        self.assertTrue(existing_user.check_password("existing-password"))
        send_email.assert_called_once()

    def test_parent_invite_rejects_student_from_another_school(self):
        student_user = get_user_model().objects.create_user(
            username="foreign-invite-child", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.other_school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.other_school, school_user=student_membership,
            admission_number="2027999", gender="M", address="Harare",
        )
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:parent_invite"),
                {"first_name": "Foreign", "last_name": "Parent",
                 "email": "foreign-parent@example.test", "students": [str(student.pk)]},
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(
            email="foreign-parent@example.test"
        ).exists())

    def test_admin_can_link_existing_parent_account_by_school_email(self):
        student_user = get_user_model().objects.create_user(
            username="guardian-managed-student", password="test-password",
            first_name="Munashe", last_name="Dube",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027004", gender="M", address="Harare",
        )
        parent_user = get_user_model().objects.create_user(
            username="guardian-managed-parent", email="managed-parent@example.test",
            password="test-password", first_name="Grace", last_name="Dube",
        )
        SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_parent_link", args=[student.pk]),
                {"email": "MANAGED-PARENT@example.test", "relationship": "guardian"},
            )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ParentStudentLink.objects.filter(
            school=self.school, student=student,
            parent__user=parent_user, relationship="guardian",
        ).exists())

    def test_linking_rejects_non_parent_or_cross_school_accounts(self):
        student_user = get_user_model().objects.create_user(
            username="guardian-security-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027005", gender="F", address="Harare",
        )
        outsider = get_user_model().objects.create_user(
            username="outsider-parent", email="outsider@example.test",
            password="test-password",
        )
        SchoolUser.objects.create(
            user=outsider, school=self.other_school, role="parent", is_active=True,
        )
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_parent_link", args=[student.pk]),
                {"email": "outsider@example.test", "relationship": "parent"},
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ParentStudentLink.objects.filter(student=student).exists())

    def test_unlinking_removes_relationship_but_preserves_parent_account(self):
        student_user = get_user_model().objects.create_user(
            username="guardian-unlink-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027006", gender="M", address="Harare",
        )
        parent_user = get_user_model().objects.create_user(
            username="guardian-unlink-parent", email="unlink@example.test",
            password="test-password",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        link = ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=student,
        )
        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_parent_unlink", args=[student.pk, link.pk])
            )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ParentStudentLink.objects.filter(pk=link.pk).exists())
        parent_membership.refresh_from_db()
        self.assertTrue(parent_membership.is_active)
    def test_parent_can_have_children_across_campuses_and_unlink_one_only(self):
        second_campus = Campus.objects.create(
            school=self.school, name="East Campus", code="EAST",
        )
        second_year = AcademicYear.objects.create(
            school=self.school, campus=second_campus, name="2027",
            education_stage="primary", start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31), is_current=True,
        )
        second_section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=second_year, campus=second_campus,
        )

        parent_user = get_user_model().objects.create_user(
            username="multi-campus-parent", email="multi-parent@example.test",
            password="test-password",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )

        first_student_user = get_user_model().objects.create_user(
            username="multi-campus-child-one", password="test-password",
        )
        first_student_membership = SchoolUser.objects.create(
            user=first_student_user, school=self.school, role="student", is_active=True,
        )
        first_student = Student.objects.create(
            user=first_student_user, school=self.school,
            school_user=first_student_membership, current_class=self.section,
            admission_number="2027101", gender="F", address="Harare",
        )
        StudentCampusEnrollment.objects.create(
            school=self.school, student=first_student, campus=self.campus,
        )

        second_student_user = get_user_model().objects.create_user(
            username="multi-campus-child-two", password="test-password",
        )
        second_student_membership = SchoolUser.objects.create(
            user=second_student_user, school=self.school, role="student", is_active=True,
        )
        second_student = Student.objects.create(
            user=second_student_user, school=self.school,
            school_user=second_student_membership, current_class=second_section,
            admission_number="2027102", gender="M", address="Harare",
        )
        StudentCampusEnrollment.objects.create(
            school=self.school, student=second_student, campus=second_campus,
        )

        first_link = ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership,
            student=first_student, relationship="guardian",
        )
        second_link = ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership,
            student=second_student, relationship="parent",
        )
        self.assertEqual(
            ParentStudentLink.objects.filter(
                school=self.school, parent=parent_membership,
            ).count(),
            2,
        )

        self.client.force_login(self.admin)
        with patch("academics.views.get_default_school", return_value=self.school):
            response = self.client.post(
                reverse("academics:student_parent_unlink", args=[first_student.pk, first_link.pk])
            )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(ParentStudentLink.objects.filter(pk=first_link.pk).exists())
        self.assertTrue(ParentStudentLink.objects.filter(pk=second_link.pk).exists())
        parent_membership.refresh_from_db()
        self.assertTrue(parent_membership.is_active)
        self.assertEqual(parent_membership.role, "parent")

    def test_parent_can_only_open_a_linked_student_profile(self):
        student_user = get_user_model().objects.create_user(
            username="linked-student", email="learner@example.test",
            password="test-password", first_name="Amina", last_name="Moyo",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027001", gender="F", address="Harare",
            parent_name="Tendai Moyo", parent_email="guardian@example.test",
        )
        StudentCampusEnrollment.objects.create(
            school=self.school, student=student, campus=self.campus,
        )
        parent_user = get_user_model().objects.create_user(
            username="linked-parent", email="guardian@example.test",
            password="test-password", first_name="Tendai", last_name="Moyo",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=student,
            relationship="guardian",
        )
        self.client.force_login(parent_user)
        scope, campuses = self._school_scope()
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), scope, campuses:
            response = self.client.get(reverse("academics:student_detail", args=[student.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amina Moyo")
        self.assertNotContains(response, "Edit Student")

    def test_parent_cannot_open_an_unlinked_student_profile(self):
        student_user = get_user_model().objects.create_user(
            username="unlinked-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027002", gender="M", address="Harare",
        )
        StudentCampusEnrollment.objects.create(
            school=self.school, student=student, campus=self.campus,
        )
        parent_user = get_user_model().objects.create_user(
            username="unlinked-parent", password="test-password",
        )
        SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        self.client.force_login(parent_user)
        scope, campuses = self._school_scope()
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), scope, campuses:
            response = self.client.get(reverse("academics:student_detail", args=[student.pk]))
        self.assertEqual(response.status_code, 403)

    def test_parent_can_open_linked_child_fee_and_results_pages(self):
        student_user = get_user_model().objects.create_user(
            username="portal-student", password="test-password",
            first_name="Amina", last_name="Moyo",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027003", gender="F", address="Harare",
        )
        StudentCampusEnrollment.objects.create(
            school=self.school, student=student, campus=self.campus,
        )
        parent_user = get_user_model().objects.create_user(
            username="portal-parent", password="test-password",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=student,
            relationship="parent",
        )
        self.client.force_login(parent_user)
        scope, campuses = self._school_scope()
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), \
             patch("fees.views.get_default_school", return_value=self.school), \
             patch("results.views.get_default_school", return_value=self.school), scope, campuses:
            fee_response = self.client.get(
                reverse("fees:student_statement", args=[student.pk])
            )
            results_response = self.client.get(
                reverse("results:student_results", args=[student.pk])
            )
        self.assertEqual(fee_response.status_code, 200)
        self.assertEqual(results_response.status_code, 200)

    def test_parent_can_view_attendance_for_linked_child(self):
        student_user = get_user_model().objects.create_user(
            username="attendance-child", password="test-password",
            first_name="Amina", last_name="Moyo",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027011", gender="F", address="Harare",
        )
        parent_user = get_user_model().objects.create_user(
            username="attendance-parent", password="test-password",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=student,
            relationship="guardian",
        )
        self.client.force_login(parent_user)
        with (
            patch("core.module_access_middleware.get_default_school", return_value=self.school),
            patch("attendance.views.get_default_school", return_value=self.school),
        ):
            response = self.client.get(reverse("attendance:parent_attendance", args=[student.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amina Moyo")
        self.assertContains(response, "Attendance history")

    def test_parent_cannot_view_attendance_for_unlinked_child(self):
        student_user = get_user_model().objects.create_user(
            username="unlinked-attendance-child", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=self.school, school_user=student_membership,
            admission_number="2027012", gender="M", address="Harare",
        )
        parent_user = get_user_model().objects.create_user(
            username="unlinked-attendance-parent", password="test-password",
        )
        SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True,
        )
        self.client.force_login(parent_user)
        with patch("core.module_access_middleware.get_default_school", return_value=self.school):
            response = self.client.get(reverse("attendance:parent_attendance", args=[student.pk]))
        self.assertEqual(response.status_code, 403)

    def test_only_admin_or_headmaster_can_review_applications(self):
        teacher = get_user_model().objects.create_user(
            username="admissions-teacher", password="test-password",
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True,
        )
        self.client.force_login(teacher)
        scope, campuses = self._school_scope()
        with scope, campuses:
            response = self.client.post(
                reverse("academics:admission_review", args=[self.application.pk]),
                {"status": "accepted", "review_notes": ""},
            )
        self.assertEqual(response.status_code, 403)

    def test_secretary_receives_applications_but_does_not_decide_them(self):
        secretary = get_user_model().objects.create_user(username="admissions-secretary")
        membership = SchoolUser.objects.create(user=secretary, school=self.school, role="secretary")
        CampusUserAssignment.objects.create(school_user=membership, campus=self.campus, role="secretary")
        self.client.force_login(secretary)
        scope = self._school_scope()
        with scope[0], scope[1]:
            self.assertEqual(self.client.get(reverse("academics:admission_add")).status_code, 200)
            response = self.client.post(
                reverse("academics:admission_review", args=[self.application.pk]), {"status": "accepted"},
            )
        self.assertEqual(response.status_code, 403)

    def test_admissions_list_and_detail_render(self):
        self.client.force_login(self.admin)
        scope, campuses = self._school_scope()
        with scope, campuses:
            listing = self.client.get(reverse("academics:admission_list"))
            detail = self.client.get(
                reverse("academics:admission_detail", args=[self.application.pk])
            )
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, self.application.application_number)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "Amina Moyo")
