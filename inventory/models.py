from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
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
    category = models.ForeignKey(AssetCategory, on_delete=models.PROTECT, related_name='items')
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    quantity = models.PositiveIntegerField(default=0)
    minimum_quantity = models.PositiveIntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    condition = models.CharField(max_length=50, blank=True)
    location = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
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

    @property
    def is_low_stock(self):
        return self.minimum_quantity > 0 and self.quantity <= self.minimum_quantity

    @property
    def stock_value(self):
        return self.quantity * self.unit_cost

    def __str__(self):
        return f"{self.name} ({self.category.name})"


class AssetMovement(models.Model):
    class MovementType(models.TextChoices):
        OPENING = "opening", "Opening balance"
        RECEIPT = "receipt", "Stock received"
        ISSUE = "issue", "Stock issued"
        RETURN = "return", "Stock returned"
        ADJUSTMENT_IN = "adjustment_in", "Positive adjustment"
        ADJUSTMENT_OUT = "adjustment_out", "Negative adjustment"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="asset_movements")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="asset_movements")
    asset = models.ForeignKey(AssetItem, on_delete=models.PROTECT, related_name="movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["school", "campus", "created_at"], name="inv_move_scope_date_idx"),
            models.Index(fields=["asset", "created_at"], name="inv_move_asset_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="inv_movement_quantity_positive"),
        ]

    def clean(self):
        if self.asset_id and self.school_id and self.asset.school_id != self.school_id:
            raise ValidationError({"asset": "Asset must belong to the selected school."})
        if self.asset_id and self.campus_id and self.asset.campus_id != self.campus_id:
            raise ValidationError({"campus": "Movement campus must match the asset campus."})
        if self.campus_id and self.school_id and self.campus.school_id != self.school_id:
            raise ValidationError({"campus": "Campus must belong to the selected school."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_movement_type_display()} · {self.asset.name} · {self.quantity}"

class AssetStocktake(models.Model):
    STATUS_CHOICES=[("draft","Draft"),("posted","Posted")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="asset_stocktakes")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="asset_stocktakes")
    stocktake_date=models.DateField()
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="draft")
    notes=models.TextField(blank=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="created_asset_stocktakes")
    posted_at=models.DateTimeField(null=True,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=("-stocktake_date","-created_at")
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.status=="posted" and not self.posted_at: raise ValidationError({"posted_at":"Posted stocktakes need a posting timestamp."})
    def save(self,*args,**kwargs):
        if self.pk and AssetStocktake.objects.filter(pk=self.pk,status="posted").exists():
            raise ValidationError("Posted stocktakes are immutable.")
        self.full_clean()
        return super().save(*args,**kwargs)


class AssetStocktakeLine(models.Model):
    stocktake=models.ForeignKey(AssetStocktake,on_delete=models.CASCADE,related_name="lines")
    asset=models.ForeignKey(AssetItem,on_delete=models.PROTECT,related_name="stocktake_lines")
    system_quantity=models.PositiveIntegerField()
    counted_quantity=models.PositiveIntegerField(null=True,blank=True)
    notes=models.CharField(max_length=240,blank=True)
    class Meta:
        ordering=("asset__category__name","asset__name")
        constraints=[models.UniqueConstraint(fields=("stocktake","asset"),name="unique_asset_per_stocktake")]
    @property
    def variance(self):
        return None if self.counted_quantity is None else self.counted_quantity-self.system_quantity
    def clean(self):
        if self.asset_id and self.stocktake_id and (self.asset.school_id!=self.stocktake.school_id or self.asset.campus_id!=self.stocktake.campus_id):
            raise ValidationError({"asset":"Asset must belong to the stocktake school and campus."})
        if self.stocktake_id and self.stocktake.status=="posted":
            raise ValidationError("Posted stocktake lines are immutable.")
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)
