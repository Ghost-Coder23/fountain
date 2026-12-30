from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("fees", "0008_fee_payment_reversal_metadata"),
    ]

    operations = [
        migrations.AlterField(
            model_name="feestructure",
            name="currency",
            field=models.CharField(
                choices=[("USD", "USD"), ("ZWG", "ZWG")],
                default="USD",
                max_length=3,
            ),
        ),
    ]
