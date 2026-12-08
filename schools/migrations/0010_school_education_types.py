from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("schools", "0009_schooluser_central_bursar"),
    ]

    operations = [
        migrations.AddField(
            model_name="school",
            name="education_types",
            field=models.JSONField(
                default=list,
                blank=True,
                help_text="Select primary, secondary, or both education types offered by this school.",
            ),
        ),
    ]
