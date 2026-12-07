from django.contrib.auth import get_user_model
from django.test import TestCase

from schools.models import School
from .models import AuditEvent
from .services import record_event


class AuditTrailTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Audit Test School",
            subdomain="audit-test",
            email="audit@example.test",
            status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="audit-admin", email="audit-admin@example.test",
            password="test-password",
        )

    def test_record_event_captures_actor_and_redacts_secrets(self):
        event = record_event(
            school=self.school,
            actor=self.user,
            action="update",
            module="settings",
            summary="Changed account settings",
            changes={
                "theme_color": {"before": "#ffffff", "after": "#123456"},
                "password": {"before": "old-secret", "after": "new-secret"},
            },
        )
        self.assertEqual(event.school, self.school)
        self.assertEqual(event.actor, self.user)
        self.assertEqual(event.changes["theme_color"]["after"], "#123456")
        self.assertEqual(event.changes["password"], "[redacted]")

    def test_audit_events_cannot_be_edited_or_deleted(self):
        event = record_event(
            school=self.school, actor=self.user, action="create",
            module="students", summary="Created a student record",
        )
        event.summary = "Tampered event"
        with self.assertRaises(ValueError):
            event.save()
        with self.assertRaises(ValueError):
            event.delete()
        with self.assertRaises(ValueError):
            AuditEvent.objects.filter(pk=event.pk).update(summary="Tampered")
        with self.assertRaises(ValueError):
            AuditEvent.objects.filter(pk=event.pk).delete()
        self.assertEqual(AuditEvent.objects.get(pk=event.pk).summary, "Created a student record")


    def test_audit_dashboard_renders_for_school_admin(self):
        from django.urls import reverse
        from schools.models import SchoolUser

        SchoolUser.objects.create(user=self.user, school=self.school, role="admin")
        record_event(
            school=self.school, actor=self.user, action="create",
            module="students", summary="Created a student record",
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse("audittrail:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Created a student record")

    def test_audit_dashboard_rejects_teacher(self):
        from django.urls import reverse
        from schools.models import SchoolUser

        SchoolUser.objects.create(user=self.user, school=self.school, role="teacher")
        self.client.force_login(self.user)
        response = self.client.get(reverse("audittrail:dashboard"))
        self.assertEqual(response.status_code, 403)
