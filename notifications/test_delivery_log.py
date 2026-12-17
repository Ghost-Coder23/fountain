from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from notifications.models import Notification
from schools.models import School, SchoolUser


class NotificationDeliveryLogTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Notification Log School", subdomain="notification-log",
            email="notify@example.test", status="active",
        )
        self.admin = User.objects.create_user(username="notify-admin", password="test")
        self.parent = User.objects.create_user(
            username="notify-parent", password="test",
            first_name="Tendai", last_name="Moyo", email="tendai@example.test",
        )
        SchoolUser.objects.create(user=self.admin, school=self.school, role="admin", is_active=True)
        SchoolUser.objects.create(user=self.parent, school=self.school, role="parent", is_active=True)
        self.notification = Notification.objects.create(
            school=self.school, recipient=self.parent,
            title="Application portal is open", message="Apply online.",
            notification_type="announcement",
        )

    def test_admin_can_see_exact_notification_recipient_and_role(self):
        self.client.force_login(self.admin)
        with patch("notifications.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("notifications:delivery_log"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tendai Moyo")
        self.assertContains(response, "Parent")

    def test_parent_cannot_view_school_wide_delivery_history(self):
        self.client.force_login(self.parent)
        with patch("notifications.views.get_default_school", return_value=self.school):
            response = self.client.get(reverse("notifications:delivery_log"))
        self.assertEqual(response.status_code, 403)
