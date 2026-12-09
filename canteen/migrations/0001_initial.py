import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
 initial=True
 dependencies=[("schools","0011_school_roles_and_granular_permissions"),("academics","0007_admission_application"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
 operations=[
  migrations.CreateModel(name="MenuItem",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("name",models.CharField(max_length=140)),("category",models.CharField(blank=True,max_length=80)),("description",models.TextField(blank=True)),
   ("price",models.DecimalField(decimal_places=2,max_digits=10)),("is_available",models.BooleanField(default=True)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="canteen_menu_items",to="schools.campus")),
   ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="canteen_menu_items",to="schools.school")),
  ],options={"ordering":("category","name")}),
  migrations.AddConstraint(model_name="menuitem",constraint=models.UniqueConstraint(fields=("school","campus","name"),name="unique_canteen_item_per_campus")),
  migrations.CreateModel(name="MealSale",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("quantity",models.PositiveSmallIntegerField(default=1)),("unit_price",models.DecimalField(decimal_places=2,max_digits=10)),("total",models.DecimalField(decimal_places=2,max_digits=12)),
   ("payment_method",models.CharField(choices=[("cash","Cash"),("mobile_money","Mobile money"),("card","Card"),("voucher","Voucher")],default="cash",max_length=16)),
   ("sold_at",models.DateTimeField(auto_now_add=True)),("notes",models.CharField(blank=True,max_length=240)),
   ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="canteen_sales",to="schools.campus")),
   ("menu_item",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="sales",to="canteen.menuitem")),
   ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="canteen_sales",to="schools.school")),
   ("sold_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="canteen_sales",to=settings.AUTH_USER_MODEL)),
   ("student",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="canteen_purchases",to="academics.student")),
  ],options={"ordering":("-sold_at",)}),
 ]
