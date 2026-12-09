import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [
        ("transport", "0002_transport_daily_runs"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(name="VehicleMaintenance",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("service_type",models.CharField(max_length=120)),("description",models.TextField(blank=True)),("vendor",models.CharField(blank=True,max_length=160)),
            ("scheduled_date",models.DateField()),("completed_date",models.DateField(blank=True,null=True)),("odometer",models.PositiveIntegerField(blank=True,null=True)),
            ("cost",models.DecimalField(decimal_places=2,default=0,max_digits=12)),
            ("status",models.CharField(choices=[("scheduled","Scheduled"),("in_progress","In progress"),("completed","Completed"),("cancelled","Cancelled")],default="scheduled",max_length=16)),
            ("notes",models.TextField(blank=True)),("created_at",models.DateTimeField(auto_now_add=True)),
            ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="vehicle_maintenance",to="schools.campus")),
            ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="created_vehicle_maintenance",to=settings.AUTH_USER_MODEL)),
            ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="vehicle_maintenance",to="schools.school")),
            ("vehicle",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="maintenance_records",to="transport.transportvehicle")),
        ],options={"ordering":("-scheduled_date","-created_at")}),
        migrations.CreateModel(name="TransportIncident",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("category",models.CharField(choices=[("breakdown","Vehicle breakdown"),("accident","Accident"),("delay","Delay"),("behaviour","Student behaviour"),("medical","Medical"),("other","Other")],max_length=16)),
            ("severity",models.CharField(choices=[("low","Low"),("medium","Medium"),("high","High"),("critical","Critical")],default="low",max_length=12)),
            ("occurred_at",models.DateTimeField()),("location",models.CharField(blank=True,max_length=160)),("description",models.TextField()),("immediate_action",models.TextField(blank=True)),
            ("status",models.CharField(choices=[("open","Open"),("in_review","Under review"),("resolved","Resolved")],default="open",max_length=12)),
            ("resolved_at",models.DateTimeField(blank=True,null=True)),("resolution_notes",models.TextField(blank=True)),("created_at",models.DateTimeField(auto_now_add=True)),
            ("allocation",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="incidents",to="transport.studenttransportallocation")),
            ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="transport_incidents",to="schools.campus")),
            ("reported_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="reported_transport_incidents",to=settings.AUTH_USER_MODEL)),
            ("route",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="incidents",to="transport.transportroute")),
            ("run",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="incidents",to="transport.transportrun")),
            ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="transport_incidents",to="schools.school")),
        ],options={"ordering":("-occurred_at",)}),
    ]
