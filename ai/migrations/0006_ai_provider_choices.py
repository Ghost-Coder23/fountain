from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0005_school_ai_provider_credentials")]
    operations = [
        migrations.AlterField(
            model_name="aiworkspaceaccess",
            name="provider_name",
            field=models.CharField(
                choices=[("openrouter", "OpenRouter"), ("openai", "OpenAI"), ("anthropic", "Anthropic"), ("gemini", "Google Gemini")],
                default="openrouter",
                max_length=40,
            ),
        ),
    ]
