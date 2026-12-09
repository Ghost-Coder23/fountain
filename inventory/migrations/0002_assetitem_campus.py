from django.db import migrations, models
import django.db.models.deletion


def assign_existing_assets_to_default_campus(apps, schema_editor):
    AssetItem = apps.get_model("inventory", "AssetItem")
    Campus = apps.get_model("schools", "Campus")
    db_alias = schema_editor.connection.alias
    school_ids = AssetItem.objects.using(db_alias).values_list("school_id", flat=True).distinct()
    for school_id in school_ids:
        campus = Campus.objects.using(db_alias).filter(
            school_id=school_id, is_default=True
        ).first()
        if campus is None:
            campus = Campus.objects.using(db_alias).filter(
                school_id=school_id, is_active=True
            ).order_by("id").first()
        if campus is None:
            raise RuntimeError(
                f"Cannot assign existing inventory assets: school {school_id} has no active campus."
            )
        AssetItem.objects.using(db_alias).filter(
            school_id=school_id, campus__isnull=True
        ).update(campus_id=campus.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
        ("schools", "0011_school_roles_and_granular_permissions"),
    ]

    operations = [
        migrations.AddField(
            model_name="assetitem",
            name="campus",
            field=models.ForeignKey(
                null=True, blank=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="inventory_assets", to="schools.campus",
            ),
        ),
        migrations.RunPython(assign_existing_assets_to_default_campus, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="assetitem",
            name="campus",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="inventory_assets", to="schools.campus",
            ),
        ),
        migrations.AddIndex(
            model_name="assetitem",
            index=models.Index(fields=["school", "campus"], name="inventory_school_campus_idx"),
        ),
    ]
