from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from schools.models import School, SchoolUser

User = get_user_model()


class AccountFlowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Account School", subdomain="account-school", email="a@example.test", status="active",
        )
        self.user = User.objects.create_user("person", "person@example.test", "Old-Pass-123")
        SchoolUser.objects.create(user=self.user, school=self.school, role="teacher", is_active=True)

    def login(self, email, password):
        return self.client.post(reverse("accounts:login"), {"username": email, "password": password})

    def test_profile_email_cannot_collide_with_another_account(self):
        User.objects.create_user("other", "other@example.test", "x")
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:profile"), {
            "first_name": "A", "last_name": "B", "email": "OTHER@example.test",
        })
        self.assertContains(response, "Another account already uses this email address.")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "person@example.test")

    def test_changed_password_works_for_the_next_sign_in(self):
        self.client.force_login(self.user)
        self.client.post(reverse("accounts:change_password"), {
            "current_password": "Old-Pass-123", "new_password": "New-Pass-456",
            "confirm_password": "New-Pass-456",
        })
        self.assertEqual(self.client.get("/workspace/").status_code, 302)
        self.assertRedirects(self.login("person@example.test", "New-Pass-456"), "/workspace/")

    def test_platform_owner_without_membership_can_sign_in(self):
        User.objects.create_superuser("owner", "owner@example.test", "Own-Pass-123")
        self.assertRedirects(self.login("owner@example.test", "Own-Pass-123"), "/workspace/")

    def test_former_member_is_refused(self):
        SchoolUser.objects.filter(user=self.user).update(is_active=False)
        self.assertRedirects(self.login("person@example.test", "Old-Pass-123"), reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class SignInMessageTests(TestCase):
    def test_a_username_is_answered_with_what_to_type(self):
        response = self.client.post(reverse("accounts:login"), {"username": "head", "password": "x"})
        self.assertContains(response, "Enter your full email address, such as name@school.com.")
