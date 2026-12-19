from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.core import mail
from django.test import TestCase, override_settings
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

    def test_change_password_page_renders_with_profile_return_path(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:change_password"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Current password")
        self.assertContains(response, "New password")
        self.assertContains(response, "Confirm new password")
        self.assertContains(response, reverse("accounts:profile"))

    def test_changed_password_keeps_the_current_session_active(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:change_password"), {
            "current_password": "Old-Pass-123", "new_password": "New-Pass-456",
            "confirm_password": "New-Pass-456",
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertIn("_auth_user_id", self.client.session)
        self.client.logout()
        self.assertRedirects(self.login("person@example.test", "New-Pass-456"), "/workspace/")

    def test_profile_page_accepts_profile_picture_uploads(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:profile"))
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="profile_picture"')

    def test_password_change_rejects_a_mismatched_confirmation(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:change_password"), {
            "current_password": "Old-Pass-123", "new_password": "New-Pass-456",
            "confirm_password": "Different-Password-789",
        })
        self.assertContains(response, "New passwords do not match.")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Old-Pass-123"))

    def test_platform_owner_without_membership_can_sign_in(self):
        User.objects.create_superuser("owner", "owner@example.test", "Own-Pass-123")
        self.assertRedirects(self.login("owner@example.test", "Own-Pass-123"), "/workspace/")

    def test_former_member_is_refused(self):
        SchoolUser.objects.filter(user=self.user).update(is_active=False)
        self.assertRedirects(self.login("person@example.test", "Old-Pass-123"), reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)


    def test_password_reset_screen_uses_the_academialink_auth_design(self):
        response = self.client.get(reverse("accounts:password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Forgot your password?")
        self.assertContains(response, "AcademiaLink")
        self.assertNotContains(response, "Fountain Academy")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_sends_a_secure_email_to_the_registered_address(self):
        response = self.client.post(reverse("accounts:password_reset"), {
            "email": "PERSON@example.test",
        })
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password/reset/", mail.outbox[0].body)
        self.assertIn("person", mail.outbox[0].body)


    def test_valid_password_reset_link_changes_password_and_signs_user_in(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        url = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
        # Django first exchanges the emailed token for a one-time session token.
        # Follow that redirect before submitting the new password.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        confirm_url = response.url
        response = self.client.get(confirm_url)
        self.assertEqual(response.status_code, 200)
        response = self.client.post(confirm_url, {
            "new_password1": "Different-Secure-Password-2026!",
            "new_password2": "Different-Secure-Password-2026!",
        })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Different-Secure-Password-2026!"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_invalid_password_reset_token_is_rejected(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        url = reverse("accounts:password_reset_confirm", kwargs={"uidb64": uid, "token": "invalid-token"})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This reset link has expired")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_confirmation_and_completion_use_the_same_auth_shell(self):
        done = self.client.get(reverse("accounts:password_reset_done"))
        complete = self.client.get(reverse("accounts:password_reset_complete"))
        self.assertEqual(done.status_code, 200)
        self.assertEqual(complete.status_code, 200)
        self.assertContains(done, "Check your inbox")
        self.assertContains(complete, "Password updated")
        self.assertNotContains(done, "Fountain Academy")



class SignInMessageTests(TestCase):
    def test_a_username_is_answered_with_what_to_type(self):
        response = self.client.post(reverse("accounts:login"), {"username": "head", "password": "x"})
        self.assertContains(response, "Enter your full email address, such as name@school.com.")
