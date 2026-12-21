from django.db import migrations, models
import django.utils.timezone


def populate_progress_timestamps(apps, schema_editor):
    LessonProgress = apps.get_model("lms", "LessonProgress")
    LessonProgress.objects.filter(updated_at__isnull=True).update(
        updated_at=django.utils.timezone.now()
    )


class Migration(migrations.Migration):
    dependencies = [("lms", "0003_video_lessons_and_progress")]

    operations = [
        migrations.AddField(
            model_name="lessonprogress",
            name="watched_seconds",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="lessonprogress",
            name="duration_seconds",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="lessonprogress",
            name="is_completed",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="lessonprogress",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, null=True),
        ),
        migrations.RunPython(populate_progress_timestamps, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="lessonprogress",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="lessonprogress",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AlterField(
            model_name="lessonprogress",
            name="is_completed",
            field=models.BooleanField(default=False),
        ),
        migrations.AlterModelOptions(
            name="lessonprogress",
            options={"ordering": ("-updated_at",)},
        ),
    ]
