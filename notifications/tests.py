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


class AnnouncementWorkflowTests(TestCase):
    def setUp(self):
        from core.services import ensure_core_modules
        self.school = School.objects.create(
            name="Notice School", subdomain="notice-school", email="notice@example.test", status="active",
        )
        ensure_core_modules(self.school)
        self.admin = self.member("notice-admin", "admin")
        self.teacher = self.member("notice-teacher", "teacher")
        self.student = self.member("notice-student", "student")

    def member(self, username, role, **extra):
        user = get_user_model().objects.create_user(username=username, **extra)
        SchoolUser.objects.create(user=user, school=self.school, role=role, is_active=True)
        return user

    def publish(self, **changes):
        self.client.force_login(self.admin)
        return self.client.post("/notifications/announcements/create/", {
            "title": "Staff briefing", "content": "Monday 07:00", "audience": "teachers", **changes,
        })

    def titles(self, user):
        self.client.force_login(user)
        return [item.title for item in self.client.get("/notifications/announcements/").context["announcements"]]

    def test_announcement_reaches_only_its_audience(self):
        self.assertRedirects(self.publish(), "/notifications/announcements/")
        self.assertEqual(
            list(Notification.objects.values_list("recipient__username", flat=True)), ["notice-teacher"]
        )
        self.assertEqual(self.titles(self.teacher), ["Staff briefing"])
        self.assertEqual(self.titles(self.student), [])

    def test_incomplete_announcement_keeps_what_was_typed(self):
        response = self.publish(title=" ")
        self.assertContains(response, "Enter a title and a message before publishing.")
        self.assertContains(response, "Monday 07:00")
        self.assertFalse(Notification.objects.exists())

    def test_disabled_announcements_are_explained(self):
        with patch("configcenter.services.get_effective_setting", return_value=(False, None)):
            self.assertEqual(self.publish().status_code, 302)
        self.assertFalse(Notification.objects.exists())

    def test_administrator_withdraws_an_announcement(self):
        from .models import Announcement
        self.publish()
        url = f"/notifications/announcements/{Announcement.objects.get().pk}/withdraw/"
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(url)
        self.assertEqual(self.titles(self.teacher), [])

    def test_unread_notification_is_marked_new_once(self):
        self.publish()
        self.client.force_login(self.teacher)
        self.assertEqual([n.is_read for n in self.client.get("/notifications/").context["notifications"]], [False])
        self.assertEqual([n.is_read for n in self.client.get("/notifications/").context["notifications"]], [True])

    def test_absence_notice_reaches_linked_parent_and_ignores_blank_emails(self):
        from datetime import date
        from types import SimpleNamespace
        from academics.models import ParentStudentLink, Student
        from .utils import notify_absences
        parent = self.member("notice-parent", "parent")
        pupils = [self.student, self.member("notice-student-2", "student")]
        records = [Student.objects.create(
            user=user, school=self.school, school_user=user.school_memberships.get(),
            admission_number=user.username, gender="F", address="Harare",
        ) for user in pupils]
        ParentStudentLink.objects.create(
            school=self.school, parent=parent.school_memberships.get(), student=records[0],
        )
        # Several accounts have no email address; none of them is this parent.
        notify_absences(self.school, SimpleNamespace(date=date(2026, 1, 12)), records)
        notice = Notification.objects.get()
        self.assertEqual(notice.recipient, parent)
        self.assertIn(str(records[0].pk), notice.link)
