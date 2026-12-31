from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("transport", "0006_trip_progress_tracking")]
    operations = [
        migrations.AddConstraint(
            model_name="transportdriver",
            constraint=models.UniqueConstraint(
                condition=Q(user__isnull=False), fields=("user",),
                name="unique_transport_driver_user",
            ),
        ),
    ]
