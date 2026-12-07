from datetime import date

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase

from academics.models import AcademicYear
from results.models import Term
from analytics.views import dashboard
from schools.models import Campus, School


class CampusAcademicTermValidationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Test School",
            subdomain="term-validation-test",
            email="office@example.test",
            status="active",
        )
        self.campus = Campus.objects.get(school=self.school, is_default=True)
        self.year = AcademicYear.objects.create(
            school=self.school,
            campus=self.campus,
            name="2027",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
        )

    def test_term_must_fall_inside_academic_year(self):
        with self.assertRaises(ValidationError):
            Term.objects.create(
                academic_year=self.year,
                term_number=1,
                name="First Term",
                start_date=date(2026, 12, 1),
                end_date=date(2027, 3, 31),
            )

    def test_terms_in_same_year_cannot_overlap(self):
        Term.objects.create(
            academic_year=self.year,
            term_number=1,
            name="First Term",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 4, 30),
        )
        with self.assertRaises(ValidationError):
            Term.objects.create(
                academic_year=self.year,
                term_number=2,
                name="Second Term",
                start_date=date(2027, 4, 15),
                end_date=date(2027, 8, 31),
            )


class LegacyDashboardRedirectTests(TestCase):
    def test_legacy_dashboard_redirects_to_academialink_workspace(self):
        user = User.objects.create_user(
            username="workspace-test",
            password="test-password",
        )
        request = RequestFactory().get("/analytics/dashboard/")
        request.user = user
        response = dashboard(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/workspace/")
