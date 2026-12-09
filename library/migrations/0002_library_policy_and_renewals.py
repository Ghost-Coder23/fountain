from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("library", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="libraryloan", name="renewal_count",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.CreateModel(
            name="LibraryPolicy",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("loan_period_days", models.PositiveSmallIntegerField(default=14)),
                ("max_renewals", models.PositiveSmallIntegerField(default=1)),
                ("renewal_extension_days", models.PositiveSmallIntegerField(default=7)),
                ("fines_enabled", models.BooleanField(default=False)),
                ("fine_per_day", models.DecimalField(decimal_places=2, default=0, max_digits=8)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("school", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="library_policy", to="schools.school")),
            ],
        ),
    ]
