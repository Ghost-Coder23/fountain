from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from schools.models import School


class PlatformSchoolPagesTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Platform School", subdomain="platform-school", email="p@example.test", status="pending",
        )
        self.owner = get_user_model().objects.create_superuser("owner", "owner@example.test", "x")
        self.client.force_login(self.owner)

    def test_list_and_detail_show_their_own_content(self):
        detail = self.client.get(reverse("superadmin:school_detail", args=[self.school.pk]))
        self.assertContains(detail, "School Info")
        self.assertContains(self.client.get(reverse("superadmin:school_list")), "All Statuses")

    def test_status_changes_only_by_post(self):
        approve = reverse("superadmin:approve_school", args=[self.school.pk])
        self.assertEqual(self.client.get(approve).status_code, 405)
        self.school.refresh_from_db()
        self.assertEqual(self.school.status, "pending")
        self.client.post(approve)
        self.school.refresh_from_db()
        self.assertEqual(self.school.status, "active")
        self.client.post(reverse("superadmin:suspend_school", args=[self.school.pk]))
        self.school.refresh_from_db()
        self.assertEqual(self.school.status, "suspended")
