from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0008_extension_submission")]

    operations = [
        migrations.AddField(
            model_name="extensionsubmission",
            name="version_history",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
