from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase, RequestFactory
from django.urls import reverse
from unittest.mock import patch

from analytics.views import _analytics_campus_scope

from results.test_results_access import ResultsAccessTestCase
from schools.models import School, SchoolUser
from academics.models import Student, ParentStudentLink
from analytics.views import parent_dashboard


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


class ParentPortalLinkSecurityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Parent Portal School",
            subdomain="parent-portal-security",
            email="portal@example.test",
            status="active",
        )
        self.parent_user = User.objects.create_user(
            username="portal-parent", email="parent@example.test", password="test-pass"
        )
        self.parent_membership = SchoolUser.objects.create(
            user=self.parent_user, school=self.school, role="parent", is_active=True
        )
        self.student_user = User.objects.create_user(
            username="unlinked-child", first_name="Unlinked", last_name="Child", password="test-pass"
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True
        )
        self.student = Student.objects.create(
            user=self.student_user,
            school=self.school,
            school_user=self.student_membership,
            admission_number="PORTAL-001",
            gender="F",
            address="",
            parent_email=self.parent_user.email,
        )

    def _parent_response(self):
        request = RequestFactory().get("/workspace/")
        request.user = self.parent_user
        return parent_dashboard(request, self.school, self.parent_membership)

    def test_matching_parent_email_alone_does_not_grant_child_access(self):
        response = self._parent_response()
        self.assertNotContains(response, "Unlinked Child")

    def test_explicit_parent_student_link_grants_child_access(self):
        ParentStudentLink.objects.create(
            school=self.school,
            parent=self.parent_membership,
            student=self.student,
        )
        response = self._parent_response()
        self.assertContains(response, "Unlinked Child")

    def test_parent_dashboard_lists_multiple_explicitly_linked_children(self):
        second_user = User.objects.create_user(
            username="second-linked-child", first_name="Second", last_name="Child",
            password="test-pass",
        )
        second_membership = SchoolUser.objects.create(
            user=second_user, school=self.school, role="student", is_active=True
        )
        second_student = Student.objects.create(
            user=second_user, school=self.school, school_user=second_membership,
            admission_number="PORTAL-002", gender="M", address="",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=self.parent_membership, student=self.student
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=self.parent_membership, student=second_student
        )
        response = self._parent_response()
        self.assertContains(response, "Unlinked Child")
        self.assertContains(response, "Second Child")
        self.assertEqual(len(response.context["children_data"]), 2)

    def test_link_from_another_parent_does_not_grant_access(self):
        other_parent_user = User.objects.create_user(
            username="another-parent", email="another-parent@example.test", password="test-pass"
        )
        other_parent = SchoolUser.objects.create(
            user=other_parent_user, school=self.school, role="parent", is_active=True
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=other_parent, student=self.student
        )
        response = self._parent_response()
        self.assertNotContains(response, "Unlinked Child")

    def test_parent_student_link_cannot_cross_school_boundary(self):
        other_school = School.objects.create(
            name="Separate School", subdomain="separate-parent-school",
            email="separate@example.test", status="active",
        )
        other_student_user = User.objects.create_user(
            username="separate-child", password="test-pass"
        )
        other_student_membership = SchoolUser.objects.create(
            user=other_student_user, school=other_school, role="student", is_active=True
        )
        other_student = Student.objects.create(
            user=other_student_user, school=other_school,
            school_user=other_student_membership, admission_number="OTHER-PORTAL-001",
            gender="M", address="",
        )
        with self.assertRaises(ValidationError):
            ParentStudentLink.objects.create(
                school=self.school, parent=self.parent_membership, student=other_student
            )


class StudentPortalMembershipScopeTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Student Portal School", subdomain="student-portal-scope",
            email="student-portal@example.test", status="active",
        )
        self.student_user = User.objects.create_user(
            username="portal-student", password="test-pass"
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school,
            school_user=self.student_membership, admission_number="STUDENT-PORTAL-001",
            gender="F", address="",
        )

    def test_student_dashboard_resolves_student_from_active_school_membership(self):
        from analytics.views import student_dashboard
        request = RequestFactory().get("/workspace/")
        request.user = self.student_user
        response = student_dashboard(request, self.school, self.student_membership)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context_data["student"], self.student)

    def test_unrelated_membership_cannot_open_another_students_dashboard(self):
        from analytics.views import student_dashboard
        parent_user = User.objects.create_user(
            username="not-the-student", password="test-pass"
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent", is_active=True
        )
        request = RequestFactory().get("/workspace/")
        request.user = parent_user
        response = student_dashboard(request, self.school, parent_membership)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")
