from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [("lms", "0001_initial")]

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
