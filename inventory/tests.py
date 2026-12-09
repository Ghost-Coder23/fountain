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
