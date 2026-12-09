import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [
        ("hostel", "0002_hostel_operations"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="HostelInspection",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("inspection_date", models.DateField(default=django.utils.timezone.localdate)),
                ("overall_status", models.CharField(choices=[("good","Satisfactory"),("attention","Needs attention"),("urgent","Urgent action")],default="good",max_length=12)),
                ("cleanliness", models.CharField(choices=[("good","Satisfactory"),("attention","Needs attention"),("urgent","Urgent action")],default="good",max_length=12)),
                ("safety", models.CharField(choices=[("good","Satisfactory"),("attention","Needs attention"),("urgent","Urgent action")],default="good",max_length=12)),
                ("maintenance", models.CharField(choices=[("good","Satisfactory"),("attention","Needs attention"),("urgent","Urgent action")],default="good",max_length=12)),
                ("notes", models.TextField(blank=True)),
                ("follow_up_required", models.BooleanField(default=False)),
                ("follow_up_due", models.DateField(blank=True,null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("building", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="inspections",to="hostel.hostelbuilding")),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="hostel_inspections",to="schools.campus")),
                ("inspected_by", models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="hostel_inspections",to=settings.AUTH_USER_MODEL)),
                ("room", models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="inspections",to="hostel.hostelroom")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="hostel_inspections",to="schools.school")),
            ],
            options={"ordering":("-inspection_date","-created_at")},
        ),
        migrations.CreateModel(
            name="HostelIncident",
            fields=[
                ("id", models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("category", models.CharField(choices=[("medical","Medical"),("injury","Injury"),("behaviour","Behaviour"),("safeguarding","Safeguarding"),("property","Property / Damage"),("other","Other")],max_length=16)),
                ("severity", models.CharField(choices=[("low","Low"),("medium","Medium"),("high","High"),("critical","Critical")],default="low",max_length=12)),
                ("occurred_at", models.DateTimeField()),
                ("location", models.CharField(blank=True,max_length=160)),
                ("description", models.TextField()),
                ("immediate_action", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("open","Open"),("in_review","Under review"),("resolved","Resolved")],default="open",max_length=12)),
                ("restricted", models.BooleanField(default=False)),
                ("resolved_at", models.DateTimeField(blank=True,null=True)),
                ("resolution_notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("allocation", models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="incidents",to="hostel.boardingallocation")),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="hostel_incidents",to="schools.campus")),
                ("reported_by", models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="reported_hostel_incidents",to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="hostel_incidents",to="schools.school")),
            ],
            options={"ordering":("-occurred_at",)},
        ),
    ]
