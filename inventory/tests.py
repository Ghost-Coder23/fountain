from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import date

from inventory.models import AssetCategory, AssetItem, AssetStocktake, AssetStocktakeLine
from schools.models import Campus, School


class InventoryCampusOwnershipTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Campus Inventory School",
            subdomain="campus-inventory-test",
            email="inventory@example.test",
        )
        self.campus = self.school.campuses.get(is_default=True)
        self.other_school = School.objects.create(
            name="Other Inventory School",
            subdomain="other-inventory-test",
            email="other-inventory@example.test",
        )
        self.category = AssetCategory.objects.create(
            school=self.school, name="Furniture"
        )

    def test_asset_must_belong_to_same_school_as_campus(self):
        asset = AssetItem(
            school=self.school,
            campus=self.other_school.campuses.get(is_default=True),
            category=self.category,
            name="Desk",
            quantity=1,
        )
        with self.assertRaises(ValidationError):
            asset.save()

    def test_asset_requires_school_owned_category(self):
        other_category = AssetCategory.objects.create(
            school=self.other_school, name="Other furniture"
        )
        asset = AssetItem(
            school=self.school,
            campus=self.campus,
            category=other_category,
            name="Desk",
            quantity=1,
        )
        with self.assertRaises(ValidationError):
            asset.save()

    def test_asset_saves_with_matching_campus_and_category(self):
        asset = AssetItem.objects.create(
            school=self.school,
            campus=self.campus,
            category=self.category,
            name="Library desk",
            quantity=12,
        )
        self.assertEqual(asset.campus, self.campus)


class AssetMovementLedgerTests(InventoryCampusOwnershipTests):
    def setUp(self):
        super().setUp()
        self.asset = AssetItem.objects.create(
            school=self.school, campus=self.campus, category=self.category,
            name="Science microscope", quantity=8, minimum_quantity=2,
            unit_cost="125.50",
        )

    def test_movement_is_bound_to_asset_school_and_campus(self):
        from inventory.models import AssetMovement
        movement = AssetMovement(
            school=self.school, campus=self.campus, asset=self.asset,
            movement_type=AssetMovement.MovementType.RECEIPT, quantity=3,
        )
        movement.full_clean()
        self.assertEqual(movement.asset.school_id, movement.school_id)

    def test_movement_rejects_cross_campus_asset(self):
        from inventory.models import AssetMovement
        movement = AssetMovement(
            school=self.school, campus=self.other_school.campuses.get(is_default=True),
            asset=self.asset, movement_type=AssetMovement.MovementType.ISSUE, quantity=1,
        )
        with self.assertRaises(ValidationError):
            movement.full_clean()

    def test_movement_quantity_must_be_positive(self):
        from inventory.models import AssetMovement
        movement = AssetMovement(
            school=self.school, campus=self.campus, asset=self.asset,
            movement_type=AssetMovement.MovementType.RECEIPT, quantity=0,
        )
        with self.assertRaises(ValidationError):
            movement.full_clean()

    def test_low_stock_and_valuation_are_derived_from_current_quantity(self):
        self.assertFalse(self.asset.is_low_stock)
        self.assertEqual(self.asset.stock_value, 1004)
        self.asset.quantity = 2
        self.assertTrue(self.asset.is_low_stock)

class AssetStocktakeTests(InventoryCampusOwnershipTests):
    def setUp(self):
        super().setUp()
        self.asset=AssetItem.objects.create(school=self.school,campus=self.campus,category=self.category,name="Projector",quantity=10)
        self.stocktake=AssetStocktake.objects.create(school=self.school,campus=self.campus,stocktake_date=date.today())
    def test_stocktake_line_captures_variance(self):
        line=AssetStocktakeLine.objects.create(stocktake=self.stocktake,asset=self.asset,system_quantity=10,counted_quantity=8)
        self.assertEqual(line.variance,-2)
    def test_stocktake_line_rejects_asset_from_another_campus(self):
        other_category=AssetCategory.objects.create(school=self.other_school,name="Other")
        other_asset=AssetItem.objects.create(school=self.other_school,campus=self.other_school.campuses.get(is_default=True),category=other_category,name="Other asset",quantity=1)
        line=AssetStocktakeLine(stocktake=self.stocktake,asset=other_asset,system_quantity=1,counted_quantity=1)
        with self.assertRaises(ValidationError):
            line.save()
    def test_posted_stocktake_is_immutable(self):
        self.stocktake.status="posted"
        self.stocktake.posted_at=timezone.now()
        self.stocktake.save()
        self.stocktake.notes="Changed after posting"
        with self.assertRaises(ValidationError):
            self.stocktake.save()


class InventoryScreenTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.core.cache import cache
        from core.models import ModuleDefinition, SchoolModule
        from schools.models import SchoolUser
        cache.clear()
        self.school = School.objects.create(name="Stock School", subdomain="stock-school", email="stock@example.test")
        self.campus = self.school.campuses.get(is_default=True)
        module, _ = ModuleDefinition.objects.get_or_create(key="inventory", defaults={"name": "Inventory"})
        SchoolModule.objects.update_or_create(
            school=self.school, module=module, defaults={"is_installed": True, "is_enabled": True},
        )
        user = get_user_model().objects.create_user(username="stock-admin", password="test")
        SchoolUser.objects.create(user=user, school=self.school, role="admin")
        self.client.force_login(user)
        self.category = AssetCategory.objects.create(school=self.school, name="Furniture")

    def _asset(self, quantity=10):
        self.client.post(reverse("inventory:add_item"), {
            "campus": self.campus.pk, "category": self.category.pk, "name": "Desk",
            "quantity": quantity, "minimum_quantity": 0, "unit_cost": "5",
        })
        return AssetItem.objects.get(name="Desk")

    def _start(self):
        return self.client.post(reverse("inventory:stocktake_start"), {"campus": self.campus.pk, "stocktake_date": "2026-06-01"})

    def test_duplicate_category_shows_an_error(self):
        response = self.client.post(reverse("inventory:add_category"), {"name": "furniture"})
        self.assertContains(response, "already exists")

    def test_unknown_campus_filter_is_refused_without_an_error_page(self):
        self.assertEqual(self.client.get(reverse("inventory:dashboard"), {"campus": "abc"}).status_code, 403)

    def test_stocktake_posts_the_counts_on_screen(self):
        asset = self._asset()
        self.assertEqual(self._start().status_code, 302)
        stocktake = AssetStocktake.objects.get()
        line = stocktake.lines.get()
        self.client.post(reverse("inventory:stocktake_post", args=[stocktake.pk]), {f"counted_{line.pk}": "7"})
        asset.refresh_from_db()
        stocktake.refresh_from_db()
        self.assertEqual((asset.quantity, stocktake.status), (7, "posted"))
        self.assertEqual(asset.movements.first().quantity, 3)

    def test_invalid_count_is_explained(self):
        self._asset()
        self._start()
        stocktake = AssetStocktake.objects.get()
        response = self.client.post(reverse("inventory:stocktake_detail", args=[stocktake.pk]), {f"counted_{stocktake.lines.get().pk}": "x"})
        self.assertContains(response, "Enter a valid non-negative count for Desk.")

    def test_one_open_stocktake_per_campus_and_drafts_can_be_cancelled(self):
        self.assertContains(self._start(), "no active assets")
        asset = self._asset()
        self._start()
        self.assertContains(self._start(), "already open")
        self.client.post(reverse("inventory:stocktake_cancel", args=[AssetStocktake.objects.get().pk]))
        self.assertFalse(AssetStocktake.objects.exists())
        asset.refresh_from_db()
        self.assertEqual(asset.quantity, 10)

    def test_stock_cannot_go_negative_or_be_recorded_twice(self):
        asset = self._asset()
        url = reverse("inventory:movement", args=[asset.pk])
        self.assertContains(self.client.post(url, {"movement_type": "issue", "quantity": 11}), "Only 10 unit(s)")
        self.client.post(url, {"movement_type": "issue", "quantity": 4})
        self.assertContains(self.client.post(url, {"movement_type": "issue", "quantity": 4}), "identical movement")
        asset.refresh_from_db()
        self.assertEqual(asset.quantity, 6)

    def test_campus_change_is_kept_in_the_movement_history(self):
        asset = self._asset()
        north = Campus.objects.create(school=self.school, name="North", code="NORTH")
        self.client.post(reverse("inventory:edit_item", args=[asset.pk]), {
            "campus": north.pk, "category": self.category.pk, "name": "Desk", "minimum_quantity": 0, "unit_cost": "5", "is_active": "on",
        })
        asset.refresh_from_db()
        self.assertEqual((asset.campus, asset.quantity), (north, 10))
        self.assertEqual(
            list(asset.movements.order_by("pk").values_list("movement_type", "campus__name", "quantity"))[1:],
            [("adjustment_out", self.campus.name, 10), ("adjustment_in", "North", 10)],
        )

    def test_archived_asset_takes_no_movements(self):
        asset = self._asset()
        AssetItem.objects.filter(pk=asset.pk).update(is_active=False)
        self.client.post(reverse("inventory:movement", args=[asset.pk]), {"movement_type": "receipt", "quantity": 4})
        self.assertEqual(asset.movements.count(), 1)
        self.assertNotContains(self.client.get(reverse("inventory:dashboard")), reverse("inventory:movement", args=[asset.pk]))

    def test_required_details_also_apply_when_editing(self):
        from unittest.mock import patch
        asset = self._asset()
        with patch("configcenter.services.get_effective_setting", return_value=(True, "school")):
            response = self.client.post(reverse("inventory:edit_item", args=[asset.pk]), {
                "campus": self.campus.pk, "category": self.category.pk, "name": "Desk", "minimum_quantity": 0, "unit_cost": "5", "is_active": "on",
            })
        self.assertContains(response, "A location is required")
