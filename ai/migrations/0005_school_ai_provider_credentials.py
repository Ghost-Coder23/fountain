from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0004_ai_monthly_token_limit")]
    operations = [
        migrations.AddField(
            model_name="aiworkspaceaccess",
            name="provider_api_key_encrypted",
            field=models.TextField(blank=True, editable=False),
        ),
        migrations.AddField(
            model_name="aiworkspaceaccess",
            name="provider_model",
            field=models.CharField(default="openai/gpt-4o-mini", max_length=120),
        ),
        migrations.AddField(
            model_name="aiworkspaceaccess",
            name="provider_name",
            field=models.CharField(default="openrouter", max_length=40),
        ),
    ]
