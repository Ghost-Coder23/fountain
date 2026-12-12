import json

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import RequestFactory, TestCase
from unittest.mock import patch

from schools.models import School, SchoolUser
from .models import Notification
from . import views


class NotificationSchoolBoundaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Notification School", subdomain="notification-school",
            email="notification@example.test", status="active",
        )
        self.other_school = School.objects.create(
            name="Other Notification School", subdomain="other-notification-school",
            email="other-notification@example.test", status="active",
        )
        self.user = User.objects.create_user(username="notification-user")
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="teacher", is_active=True
        )
        self.own_notification = Notification.objects.create(
            school=self.school, recipient=self.user,
            title="Own school", message="A message for this school",
        )
        self.foreign_notification = Notification.objects.create(
            school=self.other_school, recipient=self.user,
            title="Other school", message="A message for another school",
        )
        self.factory = RequestFactory()

    def _post(self, notification):
        request = self.factory.post(f"/notifications/{notification.pk}/read/")
        request.user = self.user
        return request

    def test_member_can_mark_own_school_notification_read(self):
        request = self._post(self.own_notification)
        with patch("notifications.views.get_default_school", return_value=self.school):
            response = views.mark_read(request, self.own_notification.pk)
        self.assertEqual(response.status_code, 200)
        self.own_notification.refresh_from_db()
        self.assertTrue(self.own_notification.is_read)

    def test_user_cannot_mark_notification_from_another_school_read(self):
        request = self._post(self.foreign_notification)
        with patch("notifications.views.get_default_school", return_value=self.school):
            with self.assertRaises(Http404):
                views.mark_read(request, self.foreign_notification.pk)
        self.foreign_notification.refresh_from_db()
        self.assertFalse(self.foreign_notification.is_read)

    def test_inactive_school_member_cannot_mark_notification_read(self):
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])
        request = self._post(self.own_notification)
        with patch("notifications.views.get_default_school", return_value=self.school):
            with self.assertRaises(PermissionDenied):
                views.mark_read(request, self.own_notification.pk)

    def test_notification_read_action_is_post_only(self):
        request = self.factory.get(f"/notifications/{self.own_notification.pk}/read/")
        request.user = self.user
        response = views.mark_read(request, self.own_notification.pk)
        self.assertEqual(response.status_code, 405)
