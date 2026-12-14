from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0013_overtime_calculation_configuration")]

    operations = [
        migrations.AddField(
            model_name="statutoryruleitem",
            name="taxable",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="statutoryruleitem",
            name="pensionable",
            field=models.BooleanField(default=True),
        ),
    ]
