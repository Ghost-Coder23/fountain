from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("timetable", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="teacher",
            name="available_days",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
