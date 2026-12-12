from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ai", "0007_aiimportbatch"),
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
                ],
                max_length=30,
            ),
        ),
    ]
