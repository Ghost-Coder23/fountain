from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("ai", "0010_add_groq_provider")]
    operations = [
        migrations.AlterField(
            model_name="aiworkspaceaccess", name="provider_name",
            field=models.CharField(
                choices=[("openrouter", "OpenRouter"), ("openai", "OpenAI"), ("groq", "Groq"),
                         ("anthropic", "Anthropic"), ("gemini", "Google Gemini"), ("deepseek", "DeepSeek")],
                default="openrouter", max_length=40,
            ),
        ),
        migrations.CreateModel(
            name="AIProviderCredential",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(choices=[("openrouter", "OpenRouter"), ("openai", "OpenAI"), ("groq", "Groq"), ("anthropic", "Anthropic"), ("gemini", "Google Gemini"), ("deepseek", "DeepSeek")], max_length=40)),
                ("model", models.CharField(max_length=120)),
                ("api_key_encrypted", models.TextField(blank=True, editable=False)),
                ("priority", models.PositiveIntegerField(default=100)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="provider_credentials", to="ai.aiworkspaceaccess")),
            ],
            options={"ordering": ("priority", "created_at")},
        ),
    ]
