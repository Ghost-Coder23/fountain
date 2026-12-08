from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("results", "0002_assessmentcomponent_studentresultcomponent"),
    ]

    operations = [
        migrations.AddField(
            model_name="gradescale",
            name="education_stage",
            field=models.CharField(
                choices=[("early_years", "Early Years"), ("primary", "Primary"), ("secondary", "Secondary"), ("other", "Other")],
                default="other",
                max_length=20,
            ),
        ),
    ]
