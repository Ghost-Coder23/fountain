from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0006_ai_provider_choices")]
    operations = [
        migrations.AlterField(
            model_name="aiworkspaceaccess",
            name="provider_name",
            field=models.CharField(
                choices=[
                    ("openrouter", "OpenRouter"),
                    ("openai", "OpenAI"),
                    ("groq", "Groq"),
                    ("anthropic", "Anthropic"),
                    ("gemini", "Google Gemini"),
                ],
                default="openrouter",
                max_length=40,
            ),
        ),
    ]
