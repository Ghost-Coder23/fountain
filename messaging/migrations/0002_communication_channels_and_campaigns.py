import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0001_initial"),
        ("schools", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ChannelConfiguration",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("channel", models.CharField(choices=[("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")], max_length=16)),
                ("provider", models.CharField(blank=True, max_length=80)),
                ("sender_identity", models.CharField(blank=True, max_length=180)),
                ("is_enabled", models.BooleanField(default=False)),
                ("encrypted_credentials", models.TextField(blank=True, editable=False)),
                ("credentials_updated_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="message_channels", to="schools.school")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ("channel",)},
        ),
        migrations.AddConstraint(
            model_name="channelconfiguration",
            constraint=models.UniqueConstraint(fields=("school", "channel"), name="unique_school_message_channel"),
        ),
        migrations.CreateModel(
            name="MessageTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120)),
                ("channel", models.CharField(choices=[("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")], max_length=16)),
                ("subject", models.CharField(blank=True, max_length=180)),
                ("body", models.TextField()),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="message_templates", to="schools.school")),
            ],
            options={"ordering": ("name",)},
        ),
        migrations.AddConstraint(
            model_name="messagetemplate",
            constraint=models.UniqueConstraint(fields=("school", "name", "channel"), name="unique_school_message_template"),
        ),
        migrations.CreateModel(
            name="MessageCampaign",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=160)),
                ("channel", models.CharField(choices=[("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")], max_length=16)),
                ("recipients", models.JSONField(default=list, help_text="Explicit recipient addresses supplied by an authorised user.")),
                ("status", models.CharField(choices=[("draft", "Draft"), ("blocked", "Blocked: provider not ready"), ("queued", "Queued")], default="draft", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_message_campaigns", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="message_campaigns", to="schools.school")),
                ("template", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="campaigns", to="messaging.messagetemplate")),
            ],
            options={"ordering": ("-created_at",)},
        ),
        migrations.CreateModel(
            name="MessageDelivery",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("recipient", models.CharField(max_length=254)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("sent", "Sent"), ("delivered", "Delivered"), ("failed", "Failed")], default="pending", max_length=16)),
                ("provider_reference", models.CharField(blank=True, max_length=180)),
                ("error_message", models.CharField(blank=True, max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("campaign", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="deliveries", to="messaging.messagecampaign")),
            ],
            options={"ordering": ("-created_at",)},
        ),
    ]
