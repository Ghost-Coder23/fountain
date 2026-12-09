from django.core.exceptions import ValidationError
from django.test import TestCase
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
