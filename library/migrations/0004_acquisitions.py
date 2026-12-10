import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[("library","0003_library_reservations"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="LibrarySupplier",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("name",models.CharField(max_length=180)),("contact_person",models.CharField(blank=True,max_length=120)),
            ("email",models.EmailField(blank=True,max_length=254)),("phone",models.CharField(blank=True,max_length=40)),
            ("address",models.TextField(blank=True)),("is_active",models.BooleanField(default=True)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_suppliers",to="schools.school")),
        ],options={"ordering":("name",)}),
        migrations.AddConstraint(model_name="librarysupplier",constraint=models.UniqueConstraint(fields=("school","name"),name="unique_library_supplier_per_school")),
        migrations.CreateModel(name="LibraryPurchaseOrder",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("reference",models.CharField(max_length=40)),("order_date",models.DateField(default=django.utils.timezone.localdate)),
            ("expected_date",models.DateField(blank=True,null=True)),("status",models.CharField(choices=[("draft","Draft"),("ordered","Ordered"),("partial","Partially received"),("received","Received"),("cancelled","Cancelled")],default="draft",max_length=12)),
            ("notes",models.TextField(blank=True)),("created_at",models.DateTimeField(auto_now_add=True)),
            ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_purchase_orders",to="schools.campus")),
            ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
            ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_purchase_orders",to="schools.school")),
            ("supplier",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="purchase_orders",to="library.librarysupplier")),
        ],options={"ordering":("-order_date","-id")}),
        migrations.AddConstraint(model_name="librarypurchaseorder",constraint=models.UniqueConstraint(fields=("school","reference"),name="unique_library_po_reference_per_school")),
        migrations.CreateModel(name="LibraryPurchaseOrderLine",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("quantity",models.PositiveIntegerField()),("received_quantity",models.PositiveIntegerField(default=0)),
            ("unit_cost",models.DecimalField(decimal_places=2,max_digits=12)),
            ("book",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="purchase_order_lines",to="library.librarybook")),
            ("purchase_order",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="lines",to="library.librarypurchaseorder")),
        ],options={"ordering":("id",)}),
    ]
