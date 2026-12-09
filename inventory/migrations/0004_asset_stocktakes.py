import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
 dependencies=[("inventory","0003_asset_movement_ledger"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
 operations=[
  migrations.CreateModel(name="AssetStocktake",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("stocktake_date",models.DateField()),("status",models.CharField(choices=[("draft","Draft"),("posted","Posted")],default="draft",max_length=12)),
   ("notes",models.TextField(blank=True)),("posted_at",models.DateTimeField(blank=True,null=True)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="asset_stocktakes",to="schools.campus")),
   ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="created_asset_stocktakes",to=settings.AUTH_USER_MODEL)),
   ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="asset_stocktakes",to="schools.school")),
  ],options={"ordering":("-stocktake_date","-created_at")}),
  migrations.CreateModel(name="AssetStocktakeLine",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("system_quantity",models.PositiveIntegerField()),("counted_quantity",models.PositiveIntegerField(blank=True,null=True)),("notes",models.CharField(blank=True,max_length=240)),
   ("asset",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="stocktake_lines",to="inventory.assetitem")),
   ("stocktake",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="lines",to="inventory.assetstocktake")),
  ],options={"ordering":("asset__category__name","asset__name")}),
  migrations.AddConstraint(model_name="assetstocktakeline",constraint=models.UniqueConstraint(fields=("stocktake","asset"),name="unique_asset_per_stocktake")),
 ]
