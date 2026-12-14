from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from schools.models import Campus, CampusUserAssignment, School, SchoolUser
from schools.campus_services import assign_user_to_campus, get_accessible_campuses


class CampusFoundationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Campus Test School", subdomain="campus-test",
            email="campus@example.test", status="active",
        )
        self.other_school = School.objects.create(
            name="Other School", subdomain="other-campus-test",
            email="other@example.test", status="active",
        )
        self.main_campus = Campus.objects.get(school=self.school, code="MAIN")
        self.other_campus = Campus.objects.get(school=self.other_school, code="MAIN")
        User = get_user_model()
        self.teacher = User.objects.create_user(username="campus-teacher", password="test")
        self.admin = User.objects.create_user(username="campus-admin", password="test")
        self.teacher_membership = SchoolUser.objects.create(
            user=self.teacher, school=self.school, role="teacher"
        )
        self.admin_membership = SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin"
        )

    def test_new_school_gets_default_main_campus(self):
        self.assertTrue(self.main_campus.is_default)
        self.assertTrue(self.main_campus.is_active)

    def test_staff_only_sees_assigned_campuses(self):
        second = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH"
        )
        assign_user_to_campus(
            school_user=self.teacher_membership,
            campus=self.main_campus,
            role="teacher",
            is_primary=True,
        )
        self.assertEqual(
            list(get_accessible_campuses(self.teacher, self.school)),
            [self.main_campus],
        )
        assign_user_to_campus(
            school_user=self.teacher_membership,
            campus=second,
            role="teacher",
        )
        self.assertEqual(
            set(get_accessible_campuses(self.teacher, self.school)),
            {self.main_campus, second},
        )

    def test_school_admin_sees_all_school_campuses(self):
        Campus.objects.create(school=self.school, name="South Campus", code="SOUTH")
        self.assertEqual(get_accessible_campuses(self.admin, self.school).count(), 2)

    def test_cross_school_assignment_is_rejected(self):
        with self.assertRaises(ValidationError):
            assign_user_to_campus(
                school_user=self.teacher_membership,
                campus=self.other_campus,
                role="teacher",
            )

    def test_campus_assignment_model_rejects_cross_school_records(self):
        assignment = CampusUserAssignment(
            school_user=self.teacher_membership,
            campus=self.other_campus,
            role="teacher",
        )
        with self.assertRaises(ValidationError):
            assignment.save()


    def test_central_bursar_can_see_all_campuses(self):
        Campus.objects.create(school=self.school, name="East Campus", code="EAST")
        central_bursar = get_user_model().objects.create_user(
            username="central-bursar", password="test"
        )
        SchoolUser.objects.create(
            user=central_bursar, school=self.school, role="central_bursar"
        )
        self.assertEqual(
            get_accessible_campuses(central_bursar, self.school).count(), 2
        )


class CampusManagementViewTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Campus Admin Test", subdomain="campus-admin-test",
            email="admin@example.test", status="active",
        )
        User = get_user_model()
        self.admin = User.objects.create_user(username="campus-manager", password="test")
        self.admin_membership = SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin"
        )
        self.teacher = User.objects.create_user(username="campus-staff", password="test")
        self.teacher_membership = SchoolUser.objects.create(
            user=self.teacher, school=self.school, role="teacher"
        )

    def test_admin_can_open_campus_management(self):
        from unittest.mock import patch
        from django.core.cache import cache
        cache.clear()
        self.client.force_login(self.admin)
        with patch("schools.campus_views.get_default_school", return_value=self.school):
            response = self.client.get("/school/campuses/")
        self.assertEqual(response.status_code, 200)

    def test_non_admin_cannot_manage_campuses(self):
        from unittest.mock import patch
        self.client.force_login(self.teacher)
        with patch("schools.campus_views.get_default_school", return_value=self.school):
            response = self.client.get("/school/campuses/")
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_additional_campus(self):
        from unittest.mock import patch
        self.client.force_login(self.admin)
        with patch("schools.campus_views.get_default_school", return_value=self.school):
            response = self.client.post("/school/campuses/add/", {
            "name": "North Campus",
            "code": "north",
            "address": "North district",
            "phone": "",
            "email": "",
                "is_active": "on",
            })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Campus.objects.filter(
            school=self.school, code="NORTH", name="North Campus"
        ).exists())

    def test_admin_can_assign_staff_to_campus(self):
        campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH"
        )
        from unittest.mock import patch
        self.client.force_login(self.admin)
        with patch("schools.campus_views.get_default_school", return_value=self.school):
            response = self.client.post(f"/school/campuses/{campus.pk}/assign/", {
            "school_user": str(self.teacher_membership.pk),
            "role": "teacher",
            "is_primary": "on",
                "is_active": "on",
            })
        self.assertEqual(response.status_code, 302)
        assignment = CampusUserAssignment.objects.get(
            school_user=self.teacher_membership, campus=campus
        )
        self.assertEqual(assignment.role, "teacher")
        from audittrail.models import AuditEvent
        event = AuditEvent.objects.get(object_type="CampusUserAssignment", object_id=str(assignment.pk))
        self.assertEqual(event.action, "access")
        self.assertEqual(event.campus, campus)
        self.assertEqual(event.changes["after"]["role"], "teacher')
