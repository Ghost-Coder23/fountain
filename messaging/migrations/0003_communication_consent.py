import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0002_communication_channels_and_campaigns"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CommunicationConsent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("channel", models.CharField(choices=[("whatsapp", "WhatsApp"), ("sms", "SMS"), ("email", "Email")], max_length=16)),
                ("recipient", models.CharField(max_length=254)),
                ("is_granted", models.BooleanField(default=False)),
                ("consent_source", models.CharField(blank=True, max_length=180)),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("recorded_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="recorded_communication_consents", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="communication_consents", to="schools.school")),
            ],
            options={"ordering": ("channel", "recipient")},
        ),
        migrations.AddConstraint(
            model_name="communicationconsent",
            constraint=models.UniqueConstraint(fields=("school", "channel", "recipient"), name="unique_school_channel_recipient_consent"),
        ),
    ]
