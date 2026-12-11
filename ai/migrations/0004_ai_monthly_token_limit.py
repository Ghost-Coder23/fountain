from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0003_ai_usage_event")]
    operations = [
        migrations.AddField(
            model_name="aiworkspaceaccess",
            name="monthly_token_limit",
            field=models.PositiveIntegerField(default=200000, help_text="Maximum AI tokens for this school per calendar month. Set to 0 for unlimited use."),
        ),
    ]
