from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from analytics.views import _analytics_campus_scope

from results.test_results_access import ResultsAccessTestCase
from schools.models import School, SchoolUser


class CreateSeniorAccountTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name='Test School',
            subdomain='test',
            email='school@example.com',
            status='active',
        )
        self.url = reverse('analytics:create_senior_account')

    def test_headmaster_can_create_senior_account(self):
        director = User.objects.create_user(username='director', password='pass12345')
        SchoolUser.objects.create(
            user=director,
            school=self.school,
            role='headmaster',
            is_active=True,
        )
        self.client.force_login(director)

        response = self.client.post(self.url, {'email': 'senior@example.com'})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['ok'])
        senior_user = User.objects.get(email='senior@example.com')
        self.assertTrue(
            SchoolUser.objects.filter(
                user=senior_user,
                school=self.school,
                role='senior',
                is_active=True,
            ).exists()
        )

    def test_existing_account_is_never_reset(self):
        director = User.objects.create_user(username='director', password='pass12345')
        SchoolUser.objects.create(user=director, school=self.school, role='headmaster', is_active=True)
        existing = User.objects.create_user(username='owner', email='owner@example.com', password='keep-me-123')
        self.client.force_login(director)

        response = self.client.post(self.url, {'email': 'Owner@example.com'})

        self.assertEqual(response.status_code, 400)
        existing.refresh_from_db()
        self.assertTrue(existing.check_password('keep-me-123'))
        self.assertFalse(SchoolUser.objects.filter(user=existing).exists())

    def test_non_director_cannot_create_senior_account(self):
        teacher = User.objects.create_user(username='teacher', password='pass12345')
        SchoolUser.objects.create(
            user=teacher,
            school=self.school,
            role='teacher',
            is_active=True,
        )
        self.client.force_login(teacher)

        response = self.client.post(self.url, {'email': 'senior@example.com'})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['error'], 'Permission denied')


class AnalyticsCampusScopeTests(TestCase):
    def test_campus_scope_uses_report_builder_scope_resolver(self):
        request = object()
        school = object()
        with patch(
            "reports.report_builder_views._accessible_campus_ids", return_value=[3, 8]
        ) as resolver:
            self.assertEqual(_analytics_campus_scope(request, school), [3, 8])
            resolver.assert_called_once_with(request, school)


class ChartAccessTests(ResultsAccessTestCase):
    def test_fee_totals_are_hidden_from_roles_without_fees_access(self):
        for user in (self.teacher, self.student_a_user, self.parent):
            with self.subTest(user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse('analytics:api_fees')).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('analytics:api_fees')).status_code, 200)
