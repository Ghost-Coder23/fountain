from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from schools.models import Campus,School
from academics.models import Student

class MenuItem(models.Model):
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="canteen_menu_items")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="canteen_menu_items")
    name=models.CharField(max_length=140)
    category=models.CharField(max_length=80,blank=True)
    description=models.TextField(blank=True)
    price=models.DecimalField(max_digits=10,decimal_places=2)
    is_available=models.BooleanField(default=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("category","name")
        constraints=[models.UniqueConstraint(fields=("school","campus","name"),name="unique_canteen_item_per_campus")]
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.price is not None and self.price<0: raise ValidationError({"price":"Price cannot be negative."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    def __str__(self): return self.name

class MealSale(models.Model):
    PAYMENT_CHOICES=[("cash","Cash"),("mobile_money","Mobile money"),("card","Card"),("voucher","Voucher")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="canteen_sales")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="canteen_sales")
    menu_item=models.ForeignKey(MenuItem,on_delete=models.PROTECT,related_name="sales")
    student=models.ForeignKey(Student,null=True,blank=True,on_delete=models.PROTECT,related_name="canteen_purchases")
    quantity=models.PositiveSmallIntegerField(default=1)
    unit_price=models.DecimalField(max_digits=10,decimal_places=2)
    total=models.DecimalField(max_digits=12,decimal_places=2)
    payment_method=models.CharField(max_length=16,choices=PAYMENT_CHOICES,default="cash")
    sold_at=models.DateTimeField(auto_now_add=True)
    sold_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="canteen_sales")
    notes=models.CharField(max_length=240,blank=True)
    receipt_reference=models.CharField(max_length=24,blank=True,db_index=True)
    class Meta: ordering=("-sold_at",)
    def clean(self):
        if self.menu_item_id and (self.menu_item.school_id!=self.school_id or self.menu_item.campus_id!=self.campus_id): raise ValidationError({"menu_item":"Menu item must belong to this school and campus."})
        if self.student_id and self.student.school_id!=self.school_id: raise ValidationError({"student":"Student must belong to this school."})
        if self.quantity<1: raise ValidationError({"quantity":"Quantity must be at least one."})
        if self.unit_price is not None and self.unit_price<0: raise ValidationError({"unit_price":"Unit price cannot be negative."})
        if self.total is not None and self.unit_price is not None and self.total!=self.unit_price*self.quantity: raise ValidationError({"total":"Sale total must equal quantity multiplied by unit price."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class MealSaleRefund(models.Model):
    REFUND_METHODS=[("cash","Cash"),("mobile_money","Mobile money"),("card","Card reversal"),("voucher","Voucher")]
    sale=models.ForeignKey(MealSale,on_delete=models.PROTECT,related_name="refunds")
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    reason=models.CharField(max_length=240)
    refund_method=models.CharField(max_length=16,choices=REFUND_METHODS,default="cash")
    processed_at=models.DateTimeField(auto_now_add=True)
    processed_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="canteen_refunds")
    class Meta: ordering=("-processed_at",)
    def clean(self):
        if self.amount is None or self.amount<=0: raise ValidationError({"amount":"Refund amount must be greater than zero."})
        if self.sale_id:
            already=self.sale.refunds.exclude(pk=self.pk).aggregate(total=models.Sum("amount"))["total"] or 0
            if already+self.amount>self.sale.total: raise ValidationError({"amount":"Total refunds cannot exceed the original sale amount."})
    def save(self,*args,**kwargs): self.full_clean();return super().save(*args,**kwargs)
