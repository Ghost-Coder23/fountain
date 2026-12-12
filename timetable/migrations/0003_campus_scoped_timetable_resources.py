from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("timetable", "0002_teacher_available_days_blank")]

    operations = [
        migrations.AddField(
            model_name="schoolclass",
            name="campus",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="timetable_classes", to="schools.campus",
            ),
        ),
        migrations.AddField(
            model_name="classroom",
            name="campus",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="timetable_classrooms", to="schools.campus",
            ),
        ),
    ]
