import django.db.models.deletion
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.utils.timezone

class Migration(migrations.Migration):
 initial=True
 dependencies=[
  ("schools","0011_school_roles_and_granular_permissions"),
  ("academics","0007_admission_application"),
  migrations.swappable_dependency(settings.AUTH_USER_MODEL),
 ]
 operations=[
  migrations.CreateModel(name="LearningCourse",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
   ("title",models.CharField(max_length=180)),("code",models.CharField(max_length=40)),("description",models.TextField(blank=True)),
   ("is_published",models.BooleanField(default=False)),("created_at",models.DateTimeField(auto_now_add=True)),("updated_at",models.DateTimeField(auto_now=True)),
   ("campus",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="learning_courses",to="schools.campus")),
   ("class_section",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="learning_courses",to="academics.classsection")),
   ("school",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="learning_courses",to="schools.school")),
   ("subject",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="learning_courses",to="academics.subject")),
   ("teacher",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="learning_courses",to="schools.schooluser")),
  ],options={"ordering":("class_section__class_level__order","subject__name","title")}),
  migrations.AddConstraint(model_name="learningcourse",constraint=models.UniqueConstraint(fields=("school","code"),name="unique_lms_course_code_per_school")),
  migrations.CreateModel(name="Lesson",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("title",models.CharField(max_length=180)),("content",models.TextField(blank=True)),
   ("resource",models.FileField(blank=True,upload_to="lms/lessons/")),("order",models.PositiveIntegerField(default=1)),("release_at",models.DateTimeField(blank=True,null=True)),
   ("is_published",models.BooleanField(default=False)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("course",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="lessons",to="lms.learningcourse")),
   ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
  ],options={"ordering":("order","id")}),
  migrations.AddConstraint(model_name="lesson",constraint=models.UniqueConstraint(fields=("course","order"),name="unique_lms_lesson_order")),
  migrations.CreateModel(name="Assignment",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("title",models.CharField(max_length=180)),("instructions",models.TextField()),
   ("due_at",models.DateTimeField()),("max_score",models.DecimalField(decimal_places=2,default=100,max_digits=8,validators=[MinValueValidator(0.01)])),
   ("allow_late_submissions",models.BooleanField(default=False)),("is_published",models.BooleanField(default=False)),("created_at",models.DateTimeField(auto_now_add=True)),
   ("course",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="assignments",to="lms.learningcourse")),
   ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
  ],options={"ordering":("-due_at",)}),
  migrations.CreateModel(name="Submission",fields=[
   ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("response_text",models.TextField(blank=True)),
   ("attachment",models.FileField(blank=True,upload_to="lms/submissions/")),("submitted_at",models.DateTimeField(default=django.utils.timezone.now)),
   ("status",models.CharField(choices=[("submitted","Submitted"),("graded","Graded")],default="submitted",max_length=12)),
   ("score",models.DecimalField(blank=True,decimal_places=2,max_digits=8,null=True)),("feedback",models.TextField(blank=True)),("graded_at",models.DateTimeField(blank=True,null=True)),
   ("assignment",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="submissions",to="lms.assignment")),
   ("graded_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="graded_lms_submissions",to="schools.schooluser")),
   ("student",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="lms_submissions",to="academics.student")),
  ],options={"ordering":("-submitted_at",)}),
  migrations.AddConstraint(model_name="submission",constraint=models.UniqueConstraint(fields=("assignment","student"),name="unique_lms_submission_per_student")),
 ]
