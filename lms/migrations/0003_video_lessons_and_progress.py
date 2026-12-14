from django.db import migrations, models
import django.db.models.deletion
from django.conf import settings
from django.core.validators import FileExtensionValidator
import django.utils.timezone

class Migration(migrations.Migration):
    dependencies = [
        ("lms", "0002_quizzes"),
        ("academics", "0007_admission_application"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(
            model_name="lesson",
            name="video_file",
            field=models.FileField(blank=True, upload_to="lms/videos/", validators=[FileExtensionValidator(allowed_extensions=["mp4", "webm", "ogv"])]),
        ),
        migrations.AddField(
            model_name="lesson",
            name="video_url",
            field=models.URLField(blank=True, help_text="Optional YouTube or Vimeo link."),
        ),
        migrations.CreateModel(
            name="LessonProgress",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("completed_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("lesson", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="progress_records", to="lms.lesson")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lms_lesson_progress", to="academics.student")),
            ],
            options={"ordering": ("-completed_at",)},
        ),
        migrations.AddConstraint(
            model_name="lessonprogress",
            constraint=models.UniqueConstraint(fields=("lesson", "student"), name="unique_lms_lesson_progress"),
        ),
    ]
