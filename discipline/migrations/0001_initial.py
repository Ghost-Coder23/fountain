import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
 initial=True
 dependencies=[("schools","0011_school_roles_and_granular_permissions"),("academics","0007_admission_application"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
 operations=[
  migrations.CreateModel(name="DisciplineCase",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("incident_date",models.DateField()),("category",models.CharField(choices=[("attendance","Attendance"),("behaviour","Behaviour"),("bullying","Bullying"),("property","Property damage"),("academic","Academic misconduct"),("safeguarding","Safeguarding"),("other","Other")],max_length=16)),
   ("severity",models.CharField(choices=[("low","Low"),("medium","Medium"),("high","High"),("critical","Critical")],default="low",max_length=12)),
   ("description",models.TextField()),("immediate_action",models.TextField(blank=True)),("status",models.CharField(choices=[("open","Open"),("in_review","Under review"),("resolved","Resolved")],default="open",max_length=12)),
   ("restricted",models.BooleanField(default=True)),("guardian_notified",models.BooleanField(default=False)),("guardian_notified_at",models.DateTimeField(blank=True,null=True)),
   ("resolved_at",models.DateTimeField(blank=True,null=True)),("resolution_notes",models.TextField(blank=True)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="discipline_cases",to="schools.campus")),
   ("reported_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="reported_discipline_cases",to=settings.AUTH_USER_MODEL)),
   ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="discipline_cases",to="schools.school")),
   ("student",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="discipline_cases",to="academics.student")),
  ],options={"ordering":("-incident_date","-created_at")}),
  migrations.CreateModel(name="DisciplineIntervention",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("action_type",models.CharField(max_length=100)),("notes",models.TextField(blank=True)),("due_date",models.DateField(blank=True,null=True)),
   ("completed_at",models.DateTimeField(blank=True,null=True)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("assigned_to",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="discipline_interventions",to=settings.AUTH_USER_MODEL)),
   ("case",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="interventions",to="discipline.disciplinecase")),
  ],options={"ordering":("due_date","created_at")}),
 ]
