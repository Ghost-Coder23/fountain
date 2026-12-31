from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError, PermissionDenied
from django.test import TestCase, RequestFactory
from unittest.mock import patch

from schools.models import School, SchoolUser
from assets.models import Asset, MaintenanceWorkOrder, MaintenanceSchedule
from core.models import ModuleDefinition, SchoolModule


class AssetMaintenanceIntegrityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Asset Test School", subdomain="asset-test-school",
            email="assets@example.test", status="active",
        )
        assets_module = ModuleDefinition.objects.get(key="assets-maintenance")
        SchoolModule.objects.update_or_create(
            school=self.school, module=assets_module,
            defaults={
                "is_installed": True, "is_enabled": True,
                "entitlement_status": "not_required", "allowed_roles": [],
            },
        )
        self.campus = self.school.campuses.get(is_default=True)
        self.other_school = School.objects.create(
            name="Other Asset School", subdomain="other-asset-school",
            email="other-assets@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="asset-admin", email="asset-admin@example.test", password="test-pass"
        )
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.asset = Asset.objects.create(
            school=self.school, campus=self.campus, asset_tag="SCI-001",
            name="Laboratory microscope", category="Science equipment",
            location="Science lab", purchase_date=date(2025, 1, 10),
            warranty_expires_on=date(2027, 1, 10),
        )

    def test_assets_scope_requires_module_access(self):
        from assets.views import _scope

        request = RequestFactory().get("/assets/")
        request.user = self.user
        with patch("assets.views.get_default_school", return_value=self.school), patch(
            "assets.views.user_can_access_module", return_value=False
        ):
            with self.assertRaises(PermissionDenied):
                _scope(request)

    def test_asset_tag_is_unique_within_school(self):
        duplicate = Asset(
            school=self.school, campus=self.campus, asset_tag="SCI-001",
            name="Second microscope", category="Science equipment",
        )
        with self.assertRaises(ValidationError):
            duplicate.save()

    def test_asset_cannot_be_assigned_to_another_school_campus(self):
        invalid = Asset(
            school=self.school,
            campus=self.other_school.campuses.get(is_default=True),
            asset_tag="BAD-001",
            name="Invalid asset",
            category="Equipment",
        )
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_warranty_cannot_expire_before_purchase(self):
        invalid = Asset(
            school=self.school, campus=self.campus, asset_tag="BAD-002",
            name="Invalid warranty", category="Equipment",
            purchase_date=date(2025, 5, 1), warranty_expires_on=date(2025, 4, 1),
        )
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_work_order_must_match_asset_school_and_campus(self):
        invalid = MaintenanceWorkOrder(
            school=self.school,
            campus=self.other_school.campuses.get(is_default=True),
            asset=self.asset,
            title="Repair microscope",
            description="The focus mechanism is damaged.",
            requested_by=self.user,
        )
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_completed_work_order_gets_completion_timestamp(self):
        order = MaintenanceWorkOrder.objects.create(
            school=self.school, campus=self.campus, asset=self.asset,
            title="Replace lamp", description="Replace failed lamp.",
            requested_by=self.user, status=MaintenanceWorkOrder.Status.COMPLETED,
        )
        self.assertIsNotNone(order.completed_at)


class MaintenanceManagementFormTests(AssetMaintenanceIntegrityTests):
    def setUp(self):
        super().setUp()
        from assets.forms import MaintenanceManagementForm
        self.form_class = MaintenanceManagementForm
        self.order = MaintenanceWorkOrder.objects.create(
            school=self.school, campus=self.campus, asset=self.asset,
            title="Repair microscope", description="Focus mechanism needs repair.",
            requested_by=self.user,
        )

    def test_scheduled_work_order_requires_a_scheduled_date(self):
        form = self.form_class(
            data={
                "status": MaintenanceWorkOrder.Status.SCHEDULED,
                "assigned_to": "", "scheduled_for": "", "cost": "0",
                "currency": "USD", "resolution_notes": "",
            },
            instance=self.order, school=self.school,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("scheduled_for", form.errors)

    def test_management_form_accepts_assignment_schedule_and_cost(self):
        form = self.form_class(
            data={
                "status": MaintenanceWorkOrder.Status.SCHEDULED,
                "assigned_to": str(self.user.pk), "scheduled_for": "2026-12-28",
                "cost": "125.00", "currency": "USD",
                "resolution_notes": "Replacement part ordered.",
            },
            instance=self.order, school=self.school,
        )
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save(commit=False)
        self.assertEqual(updated.assigned_to, self.user)
        self.assertEqual(updated.cost, 125)
        self.assertEqual(updated.scheduled_for, date(2026, 12, 28))


class PreventiveMaintenanceScheduleTests(AssetMaintenanceIntegrityTests):
    def test_schedule_must_match_asset_campus(self):
        invalid = MaintenanceSchedule(
            school=self.school,
            campus=self.other_school.campuses.get(is_default=True),
            asset=self.asset,
            title="Annual inspection",
            frequency=MaintenanceSchedule.Frequency.ANNUAL,
            next_due_date=date(2027, 1, 10),
        )
        with self.assertRaises(ValidationError):
            invalid.save()

    def test_valid_preventive_schedule_is_persisted(self):
        schedule = MaintenanceSchedule.objects.create(
            school=self.school, campus=self.campus, asset=self.asset,
            title="Quarterly safety inspection",
            frequency=MaintenanceSchedule.Frequency.QUARTERLY,
            next_due_date=date(2027, 1, 10),
        )
        self.assertTrue(schedule.is_active)
        self.assertEqual(schedule.next_due_date, date(2027, 1, 10))

    def test_due_schedule_generates_only_one_work_order_for_its_due_date(self):
        from unittest.mock import patch
        from django.urls import reverse
        from django.utils import timezone
        schedule = MaintenanceSchedule.objects.create(
            school=self.school, campus=self.campus, asset=self.asset,
            title="Annual safety check",
            frequency=MaintenanceSchedule.Frequency.ANNUAL,
            next_due_date=timezone.localdate() - timedelta(days=1),
        )
        self.client.force_login(self.user)
        # This test covers scheduled work-order generation, not the shared
        # module-access middleware (covered by dedicated access-control tests).
        with patch("assets.views.get_default_school", return_value=self.school), patch(
            "assets.views.user_can_access_module", return_value=True
        ), patch(
            "assets.views.get_accessible_campuses", return_value=self.school.campuses.all()
        ), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school
        ), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True
        ):
            response = self.client.post(
                reverse("assets:schedule_generate", kwargs={"pk": schedule.pk})
            )
            self.assertEqual(response.status_code, 302)
            self.assertEqual(MaintenanceWorkOrder.objects.filter(asset=self.asset).count(), 1)
            schedule.refresh_from_db()
            self.assertGreater(schedule.next_due_date, timezone.localdate())
            response = self.client.post(
                reverse("assets:schedule_generate", kwargs={"pk": schedule.pk})
            )
            self.assertEqual(response.status_code, 302)
            self.assertEqual(MaintenanceWorkOrder.objects.filter(asset=self.asset).count(), 1)

    def test_month_end_schedule_date_advances_without_invalid_calendar_day(self):
        from assets.views import _advance_schedule_date
        self.assertEqual(
            _advance_schedule_date(date(2027, 1, 31), 1),
            date(2027, 2, 28),
        )


class AssetMaintenanceWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Asset Workflow School", subdomain="asset-workflow-school",
            email="asset-workflow@example.test", status="active",
        )
        assets_module = ModuleDefinition.objects.get(key="assets-maintenance")
        SchoolModule.objects.update_or_create(
            school=self.school, module=assets_module,
            defaults={
                "is_installed": True, "is_enabled": True,
                "entitlement_status": "not_required", "allowed_roles": [],
            },
        )
        self.campus = self.school.campuses.get(is_default=True)
        self.user = get_user_model().objects.create_user(
            username="asset-workflow-admin", password="test-pass"
        )
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="admin", is_active=True
        )
        self.asset = Asset.objects.create(
            school=self.school, campus=self.campus, asset_tag="WF-001",
            name="Classroom projector", category="ICT",
        )
        self.module_patches = (
            patch("assets.views.get_default_school", return_value=self.school),
            patch("assets.views.user_can_access_module", return_value=True),
            patch("assets.views.get_accessible_campuses", return_value=self.school.campuses.all()),
            # Route-level module enforcement resolves the school independently
            # from the view; keep that tenant context explicit in workflow tests.
            patch("core.module_access_middleware.get_default_school", return_value=self.school),
            patch("core.module_access_middleware.user_can_access_module", return_value=True),
        )

    def _login(self, role=None):
        if role:
            self.membership.role = role
            self.membership.save(update_fields=["role"])
        self.client.force_login(self.user)

    def test_admin_can_register_asset_through_workspace(self):
        from django.urls import reverse
        self._login()
        data = {
            "campus": str(self.campus.pk), "asset_tag": "WF-002",
            "name": "Library laptop", "category": "ICT", "description": "",
            "serial_number": "", "location": "Library", "assigned_to": "",
            "purchase_date": "", "purchase_cost": "0", "currency": "USD",
            "warranty_expires_on": "", "status": Asset.Status.ACTIVE, "notes": "",
        }
        with self.module_patches[0], self.module_patches[1], self.module_patches[2], self.module_patches[3], self.module_patches[4]:
            response = self.client.post(reverse("assets:asset_create"), data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Asset.objects.filter(school=self.school, asset_tag="WF-002").exists())

    def test_staff_can_submit_maintenance_request_and_asset_is_flagged(self):
        from django.urls import reverse
        self._login(role="teacher")
        data = {
            "campus": str(self.campus.pk), "asset": str(self.asset.pk),
            "title": "Projector not displaying", "description": "No image from HDMI input.",
            "priority": MaintenanceWorkOrder.Priority.HIGH,
        }
        with self.module_patches[0], self.module_patches[1], self.module_patches[2], self.module_patches[3], self.module_patches[4]:
            response = self.client.post(reverse("assets:work_order_create"), data)
        self.assertEqual(response.status_code, 302)
        order = MaintenanceWorkOrder.objects.get(asset=self.asset)
        self.assertEqual(order.requested_by, self.user)
        self.asset.refresh_from_db()
        self.assertEqual(self.asset.status, Asset.Status.MAINTENANCE)

    def test_asset_edit_hides_records_outside_accessible_campus(self):
        from django.urls import reverse
        from schools.models import Campus

        other_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        other_asset = Asset.objects.create(
            school=self.school, campus=other_campus, asset_tag="NORTH-001",
            name="North campus generator", category="Facilities",
        )
        self._login()
        with patch("assets.views.get_default_school", return_value=self.school), patch(
            "assets.views.user_can_access_module", return_value=True
        ), patch(
            "assets.views.get_accessible_campuses",
            return_value=self.school.campuses.filter(pk=self.campus.pk),
        ):
            response = self.client.get(
                reverse("assets:asset_edit", kwargs={"pk": other_asset.pk})
            )
        self.assertEqual(response.status_code, 404)

    def test_manager_cannot_skip_required_work_order_states(self):
        from django.urls import reverse
        self._login()
        order = MaintenanceWorkOrder.objects.create(
            school=self.school, campus=self.campus, asset=self.asset,
            title="Repair projector", description="Replace HDMI board.",
            requested_by=self.user,
        )
        data = {
            "status": MaintenanceWorkOrder.Status.COMPLETED,
            "assigned_to": "", "scheduled_for": "", "cost": "0",
            "currency": "USD", "resolution_notes": "Completed without approval.",
        }
        with self.module_patches[0], self.module_patches[1], self.module_patches[2], self.module_patches[3], self.module_patches[4]:
            response = self.client.post(
                reverse("assets:work_order_manage", kwargs={"pk": order.pk}), data
            )
        self.assertEqual(response.status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, MaintenanceWorkOrder.Status.REQUESTED)

