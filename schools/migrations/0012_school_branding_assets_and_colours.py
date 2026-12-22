from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("schools", "0011_school_roles_and_granular_permissions")]

    operations = [
        migrations.AddField(model_name="school", name="logo_dark", field=models.ImageField(blank=True, help_text="Optional logo variant for dark backgrounds.", null=True, upload_to="school_logos/")),
        migrations.AddField(model_name="school", name="favicon", field=models.ImageField(blank=True, null=True, upload_to="school_branding/favicons/")),
        migrations.AddField(model_name="school", name="secondary_color", field=models.CharField(default="#172B4D", help_text="Secondary brand colour in hexadecimal format.", max_length=7)),
        migrations.AddField(model_name="school", name="accent_color", field=models.CharField(default="#3978C5", help_text="Accent brand colour in hexadecimal format.", max_length=7)),
    ]
