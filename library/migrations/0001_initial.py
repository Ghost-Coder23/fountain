import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
import django.utils.timezone

class Migration(migrations.Migration):
    initial=True
    dependencies=[("schools","0011_school_roles_and_granular_permissions"),("academics","0007_admission_application"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
      migrations.CreateModel(name="LibraryBook",fields=[
       ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
       ("title",models.CharField(max_length=240)),("authors",models.CharField(blank=True,max_length=240)),("isbn",models.CharField(blank=True,max_length=24)),
       ("publisher",models.CharField(blank=True,max_length=160)),("category",models.CharField(blank=True,max_length=100)),("edition",models.CharField(blank=True,max_length=60)),
       ("published_year",models.PositiveSmallIntegerField(blank=True,null=True)),("language",models.CharField(blank=True,default="English",max_length=60)),
       ("description",models.TextField(blank=True)),("created_at",models.DateTimeField(auto_now_add=True)),("updated_at",models.DateTimeField(auto_now=True)),
       ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_books",to="schools.school"))],options={"ordering":("title","authors")}),
      migrations.AddConstraint(model_name="librarybook",constraint=models.UniqueConstraint(condition=~Q(isbn=""),fields=("school","isbn"),name="unique_library_isbn_per_school")),
      migrations.CreateModel(name="LibraryCopy",fields=[
       ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("accession_number",models.CharField(max_length=50)),("barcode",models.CharField(blank=True,max_length=80)),
       ("shelf_location",models.CharField(blank=True,max_length=100)),("condition",models.CharField(choices=[("new","New"),("good","Good"),("fair","Fair"),("damaged","Damaged")],default="good",max_length=12)),
       ("status",models.CharField(choices=[("available","Available"),("issued","On loan"),("lost","Lost"),("damaged","Damaged"),("withdrawn","Withdrawn")],default="available",max_length=12)),
       ("acquired_on",models.DateField(blank=True,null=True)),("unit_cost",models.DecimalField(decimal_places=2,default=0,max_digits=12)),("created_at",models.DateTimeField(auto_now_add=True)),
       ("book",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="copies",to="library.librarybook")),
       ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_copies",to="schools.campus")),
       ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_copies",to="schools.school"))],options={"ordering":("book__title","accession_number")}),
      migrations.AddConstraint(model_name="librarycopy",constraint=models.UniqueConstraint(fields=("school","accession_number"),name="unique_library_accession_per_school")),
      migrations.AddConstraint(model_name="librarycopy",constraint=models.UniqueConstraint(condition=~Q(barcode=""),fields=("school","barcode"),name="unique_library_barcode_per_school")),
      migrations.CreateModel(name="LibraryLoan",fields=[
       ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("issued_at",models.DateTimeField(default=django.utils.timezone.now)),("due_at",models.DateField()),("returned_at",models.DateTimeField(blank=True,null=True)),
       ("status",models.CharField(choices=[("issued","On loan"),("returned","Returned"),("lost","Lost")],default="issued",max_length=12)),("notes",models.TextField(blank=True)),
       ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_loans",to="schools.campus")),
       ("copy",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="loans",to="library.librarycopy")),
       ("issued_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="issued_library_loans",to=settings.AUTH_USER_MODEL)),
       ("received_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="received_library_loans",to=settings.AUTH_USER_MODEL)),
       ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="library_loans",to="schools.school")),
       ("student",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="library_loans",to="academics.student"))],options={"ordering":("-issued_at",)}),
      migrations.AddConstraint(model_name="libraryloan",constraint=models.UniqueConstraint(condition=Q(status="issued"),fields=("copy",),name="one_active_loan_per_library_copy")),
    ]
