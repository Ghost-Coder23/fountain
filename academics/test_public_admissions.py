from datetime import date
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from academics.models import AcademicYear, AdmissionApplication, AdmissionDocument, ClassLevel
from schools.models import Campus, School
from configcenter.models import SettingDefinition, SettingValue


class PublicAdmissionsPortalTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Public Admissions School", subdomain="public-admissions",
            email="public@example.test", status="active",
        )
        self.campus = Campus.objects.get(school=self.school, code="MAIN")
        self.year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2027",
            education_stage="primary", start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31), is_current=True,
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 1", education_stage="primary", order=1,
        )
        self.portal_setting = SettingDefinition.objects.create(
            key="admissions.public_portal_enabled",
            module_key="students",
            category="Admissions",
            label="Online admission portal",
            description="Publish the public admissions portal.",
            value_type="boolean",
            default_value=False,
            allowed_scopes=["school"],
            allowed_roles=["admin", "headmaster"],
            is_active=True,
        )
        SettingValue.objects.create(
            school=self.school, definition=self.portal_setting, value=True,
        )

    def payload(self):
        return {
            "campus": str(self.campus.pk),
            "academic_year": str(self.year.pk),
            "class_level": str(self.level.pk),
            "first_name": "Amina",
            "last_name": "Moyo",
            "gender": "F",
            "address": "Harare",
            "phone": "0770000000",
            "email": "amina@example.test",
            "guardian_name": "Tendai Moyo",
            "guardian_phone": "0771111111",
            "guardian_email": "tendai@example.test",
            "previous_school": "Little Stars",
        }

    def test_public_application_form_is_accessible_without_login(self):
        response = self.client.get(reverse(
            "academics:public_admission_apply",
            kwargs={"school_slug": self.school.subdomain},
        ))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Start your application")

    def test_public_submission_creates_application_and_private_tracking_link(self):
        response = self.client.post(
            reverse("academics:public_admission_apply", kwargs={"school_slug": self.school.subdomain}),
            self.payload(),
        )
        self.assertEqual(response.status_code, 302)
        application = AdmissionApplication.objects.get(school=self.school)
        self.assertEqual(application.status, "submitted")
        self.assertIsNone(application.created_by)
        self.assertEqual(response.url, reverse(
            "academics:public_admission_submitted",
            kwargs={"school_slug": self.school.subdomain, "tracking_token": application.tracking_token},
        ))

    def test_public_submission_accepts_multiple_supporting_documents(self):
        payload = self.payload()
        payload["documents"] = [
            SimpleUploadedFile("birth-certificate.pdf", b"%PDF-1.4 birth", content_type="application/pdf"),
            SimpleUploadedFile("school-report.pdf", b"%PDF-1.4 report", content_type="application/pdf"),
            SimpleUploadedFile("guardian-id.jpg", b"fake-image-content", content_type="image/jpeg"),
        ]
        response = self.client.post(
            reverse("academics:public_admission_apply", kwargs={"school_slug": self.school.subdomain}),
            payload,
        )
        self.assertEqual(response.status_code, 302)
        application = AdmissionApplication.objects.get(school=self.school)
        self.assertEqual(AdmissionDocument.objects.filter(application=application).count(), 3)

    def test_public_application_portal_is_closed_when_toggle_is_off(self):
        SettingValue.objects.filter(
            school=self.school, definition=self.portal_setting
        ).update(value=False)
        response = self.client.get(reverse(
            "academics:public_admission_apply",
            kwargs={"school_slug": self.school.subdomain},
        ))
        self.assertEqual(response.status_code, 404)

    def test_public_application_form_exposes_multiple_file_selection(self):
        response = self.client.get(reverse(
            "academics:public_admission_apply",
            kwargs={"school_slug": self.school.subdomain},
        ))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="documents"')
        self.assertContains(response, "multiple")

    def test_tracking_page_does_not_expose_internal_review_notes(self):
        application = AdmissionApplication.objects.create(
            school=self.school, campus=self.campus, academic_year=self.year,
            class_level=self.level, first_name="Amina", last_name="Moyo",
            gender="F", address="Harare", guardian_name="Tendai Moyo",
            guardian_phone="0771111111", review_notes="Confidential staff-only note",
        )
        response = self.client.get(reverse(
            "academics:public_admission_status",
            kwargs={"school_slug": self.school.subdomain, "tracking_token": application.tracking_token},
        ))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, application.application_number)
        self.assertNotContains(response, "Confidential staff-only note")

    def test_public_portal_does_not_open_for_inactive_school(self):
        self.school.status = "suspended"
        self.school.save(update_fields=["status"])
        response = self.client.get(reverse(
            "academics:public_admission_apply",
            kwargs={"school_slug": self.school.subdomain},
        ))
        self.assertEqual(response.status_code, 404)
