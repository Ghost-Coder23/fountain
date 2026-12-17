from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("messaging", "0003_communication_consent"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="messagedelivery",
            constraint=models.UniqueConstraint(
                fields=("campaign", "recipient"),
                name="unique_campaign_recipient_delivery",
            ),
        ),
    ]
