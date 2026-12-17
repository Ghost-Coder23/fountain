from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0004_unique_campaign_recipient_delivery"),
    ]

    operations = [
        migrations.AlterField(
            model_name="messagecampaign",
            name="status",
            field=models.CharField(
                choices=[
                    ("draft", "Draft - awaiting approval"),
                    ("blocked", "Blocked - consent or provider issue"),
                    ("queued", "Queued"),
                    ("sending", "Sending"),
                    ("sent", "Sent"),
                    ("partial", "Partially sent"),
                    ("failed", "Failed"),
                ],
                default="draft",
                max_length=16,
            ),
        ),
    ]
