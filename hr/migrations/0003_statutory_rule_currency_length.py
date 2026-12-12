from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0002_salary_and_statutory_configuration"),
    ]

    operations = [
        migrations.AlterField(
            model_name="statutoryruleitem",
            name="currency",
            field=models.CharField(
                choices=[("USD", "USD"), ("ZWG", "ZiG"), ("BOTH", "Both")],
                default="USD",
                max_length=8,
            ),
        ),
    ]
