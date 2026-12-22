from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("schools", "0012_school_branding_assets_and_colours")]

    operations = [
        migrations.AlterField(
            model_name="school",
            name="theme_color",
            field=models.CharField(
                default="#4F46E5",
                help_text="Primary brand colour in hexadecimal format.",
                max_length=7,
            ),
        ),
    ]
