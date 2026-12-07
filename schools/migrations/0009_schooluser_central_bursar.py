from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("schools", "0008_campus_foundation"),
    ]

    operations = [
        migrations.AlterField(
            model_name="schooluser",
            name="role",
            field=models.CharField(
                choices=[
                    ("headmaster", "Headmaster"),
                    ("admin", "School Admin"),
                    ("secretary", "Secretary"),
                    ("teacher", "Teacher"),
                    ("student", "Student"),
                    ("parent", "Parent"),
                    ("senior", "Senior"),
                    ("central_bursar", "Central Bursar"),
                ],
                db_index=True,
                max_length=20,
            ),
        ),
    ]
