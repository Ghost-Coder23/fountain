from django.core.exceptions import ValidationError
from django.db import models
from schools.models import School, Campus
from core.models import TenantManager


class AssetCategory(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='asset_categories')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        unique_together = ('school', 'name')
        ordering = ['name']

    def __str__(self):
        return self.name


class AssetItem(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='assets')
    campus = models.ForeignKey(
        Campus, on_delete=models.PROTECT, related_name='inventory_assets'
    )
    category = models.ForeignKey(AssetCategory, on_delete=models.CASCADE, related_name='items')
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    quantity = models.PositiveIntegerField(default=0)
    condition = models.CharField(max_length=50, blank=True)
    location = models.CharField(max_length=100, blank=True)
    date_added = models.DateField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['category', 'name']
        indexes = [models.Index(fields=['school', 'campus'], name='inventory_school_campus_idx')]

    def clean(self):
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Choose a campus belonging to this school."})
        if self.category_id and self.school_id and self.category.school_id != self.school_id:
            raise ValidationError({"category": "Choose a category belonging to this school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.category.name})"
