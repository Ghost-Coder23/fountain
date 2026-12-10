import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("canteen","0002_mealsale_receipt_reference"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="MealSaleRefund",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("amount",models.DecimalField(decimal_places=2,max_digits=12)),
            ("reason",models.CharField(max_length=240)),
            ("refund_method",models.CharField(choices=[("cash","Cash"),("mobile_money","Mobile money"),("card","Card reversal"),("voucher","Voucher")],default="cash",max_length=16)),
            ("processed_at",models.DateTimeField(auto_now_add=True)),
            ("processed_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="canteen_refunds",to=settings.AUTH_USER_MODEL)),
            ("sale",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="refunds",to="canteen.mealsale")),
        ],options={"ordering":("-processed_at",)}),
    ]
