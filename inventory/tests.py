from django.core.exceptions import ValidationError
from django.test import TestCase

from inventory.models import AssetCategory, AssetItem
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
