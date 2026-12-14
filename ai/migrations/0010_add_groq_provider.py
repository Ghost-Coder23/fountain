from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0009_staff_roster_import_target")]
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
