from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai", "0001_initial")]
    operations = [
        migrations.AlterField(
            model_name="aiworkspaceaccess",
            name="status",
            field=models.CharField(
                choices=[
                    ("not_requested", "Not requested"),
                    ("pending", "Pending platform approval"),
                    ("approved", "Approved"),
                    ("rejected", "Rejected"),
                    ("suspended", "Suspended"),
                ],
                default="not_requested",
                max_length=20,
            ),
        ),
    ]
