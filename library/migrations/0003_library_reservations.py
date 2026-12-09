import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[("library","0002_library_policy_and_renewals")]
    operations=[
        migrations.AlterField(
            model_name="librarycopy",name="status",
            field=models.CharField(choices=[("available","Available"),("reserved","Reserved for collection"),("issued","On loan"),("lost","Lost"),("damaged","Damaged"),("withdrawn","Withdrawn")],default="available",max_length=12),
        ),
        migrations.CreateModel(
            name="LibraryReservation",
            fields=[
                ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
                ("requested_at",models.DateTimeField(auto_now_add=True)),("ready_at",models.DateTimeField(blank=True,null=True)),
                ("expires_at",models.DateTimeField(blank=True,null=True)),("fulfilled_at",models.DateTimeField(blank=True,null=True)),
                ("status",models.CharField(choices=[("pending","Waiting"),("ready","Ready for collection"),("fulfilled","Collected"),("cancelled","Cancelled"),("expired","Expired")],default="pending",max_length=12)),
                ("book",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="reservations",to="library.librarybook")),
                ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_reservations",to="schools.campus")),
                ("copy",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="reservations",to="library.librarycopy")),
                ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_reservations",to="schools.school")),
                ("student",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_reservations",to="academics.student")),
            ],
            options={"ordering":("requested_at",)},
        ),
        migrations.AddConstraint(
            model_name="libraryreservation",
            constraint=models.UniqueConstraint(condition=Q(status__in=("pending","ready")),fields=("student","book"),name="one_active_library_reservation_per_student_book"),
        ),
    ]
