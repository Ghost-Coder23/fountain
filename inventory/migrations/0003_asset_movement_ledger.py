import django.core.validators
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0002_assetitem_campus"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="assetitem", name="minimum_quantity",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="assetitem", name="unit_cost",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12, validators=[django.core.validators.MinValueValidator(0)]),
        ),
        migrations.AddField(
            model_name="assetitem", name="is_active",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="assetitem", name="category",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="items", to="inventory.assetcategory"),
        ),
        migrations.CreateModel(
            name="AssetMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("movement_type", models.CharField(choices=[("opening", "Opening balance"), ("receipt", "Stock received"), ("issue", "Stock issued"), ("return", "Stock returned"), ("adjustment_in", "Positive adjustment"), ("adjustment_out", "Negative adjustment")], max_length=20)),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("asset", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="movements", to="inventory.assetitem")),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="asset_movements", to="schools.campus")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="asset_movements", to="schools.school")),
            ],
            options={"ordering": ["-created_at", "-pk"]},
        ),
        migrations.AddIndex(
            model_name="assetmovement",
            index=models.Index(fields=["school", "campus", "created_at"], name="inv_move_scope_date_idx"),
        ),
        migrations.AddIndex(
            model_name="assetmovement",
            index=models.Index(fields=["asset", "created_at"], name="inv_move_asset_date_idx"),
        ),
        migrations.AddConstraint(
            model_name="assetmovement",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="inv_movement_quantity_positive"),
        ),
    ]
