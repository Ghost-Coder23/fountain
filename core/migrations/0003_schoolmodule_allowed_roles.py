from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_seed_academialink_modules"),
    ]

    operations = [
        migrations.AddField(
            model_name="schoolmodule",
            name="allowed_roles",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text="School roles allowed to open this module. Empty means all active school members.",
            ),
        ),
    ]
