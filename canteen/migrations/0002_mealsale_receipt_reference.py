from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("canteen", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="mealsale",
            name="receipt_reference",
            field=models.CharField(blank=True, db_index=True, max_length=24),
        ),
    ]
