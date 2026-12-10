import django.db.models.deletion
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies=[("lms","0001_initial"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="Quiz",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("title",models.CharField(max_length=180)),("instructions",models.TextField(blank=True)),
            ("available_from",models.DateTimeField(blank=True,null=True)),("due_at",models.DateTimeField(blank=True,null=True)),
            ("time_limit_minutes",models.PositiveIntegerField(default=0,help_text="Zero means no time limit.")),
            ("max_attempts",models.PositiveIntegerField(default=1)),("is_published",models.BooleanField(default=False)),
            ("created_at",models.DateTimeField(auto_now_add=True)),
            ("course",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="quizzes",to="lms.learningcourse")),
            ("created_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,to=settings.AUTH_USER_MODEL)),
        ],options={"ordering":("-created_at",)}),
        migrations.CreateModel(name="QuizQuestion",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("prompt",models.TextField()),("question_type",models.CharField(choices=[("mcq","Multiple choice"),("written","Written response")],default="mcq",max_length=10)),
            ("points",models.DecimalField(decimal_places=2,default=1,max_digits=7,validators=[MinValueValidator(0.01)])),
            ("order",models.PositiveIntegerField(default=1)),
            ("quiz",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="questions",to="lms.quiz")),
        ],options={"ordering":("order","id")}),
        migrations.AddConstraint(model_name="quizquestion",constraint=models.UniqueConstraint(fields=("quiz","order"),name="unique_lms_quiz_question_order")),
        migrations.CreateModel(name="QuizChoice",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("text",models.CharField(max_length=500)),("is_correct",models.BooleanField(default=False)),("order",models.PositiveIntegerField(default=1)),
            ("question",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="choices",to="lms.quizquestion")),
        ],options={"ordering":("order","id")}),
        migrations.CreateModel(name="QuizAttempt",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("started_at",models.DateTimeField(default=django.utils.timezone.now)),("submitted_at",models.DateTimeField(blank=True,null=True)),
            ("mcq_score",models.DecimalField(decimal_places=2,default=0,max_digits=9)),("written_score",models.DecimalField(blank=True,decimal_places=2,max_digits=9,null=True)),
            ("status",models.CharField(choices=[("in_progress","In progress"),("submitted","Submitted"),("graded","Graded")],default="in_progress",max_length=12)),
            ("quiz",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="attempts",to="lms.quiz")),
            ("student",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="lms_quiz_attempts",to="academics.student")),
        ],options={"ordering":("-started_at",)}),
        migrations.CreateModel(name="QuizAnswer",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("response_text",models.TextField(blank=True)),("awarded_points",models.DecimalField(blank=True,decimal_places=2,max_digits=8,null=True)),("feedback",models.TextField(blank=True)),("graded_at",models.DateTimeField(blank=True,null=True)),
            ("attempt",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name="answers",to="lms.quizattempt")),
            ("graded_by",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="graded_lms_quiz_answers",to="schools.schooluser")),
            ("question",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,related_name="answers",to="lms.quizquestion")),
            ("selected_choice",models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,related_name="selected_answers",to="lms.quizchoice")),
        ]),
        migrations.AddConstraint(model_name="quizanswer",constraint=models.UniqueConstraint(fields=("attempt","question"),name="unique_lms_quiz_answer")),
    ]
