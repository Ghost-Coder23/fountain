from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0008_student_roster_import_target"),
    ]

    operations = [
        migrations.AlterField(
            model_name="aiimportbatch",
            name="target_module",
            field=models.CharField(
                choices=[
                    ("subjects", "Academic subjects"),
                    ("class_levels", "Class / grade levels"),
                    ("students", "Student roster"),
                    ("staff", "Staff and teacher roster"),
                ],
                max_length=30,
            ),
        ),
    ]
