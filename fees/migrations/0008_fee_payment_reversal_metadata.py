from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("fees", "0007_feeinvoice_tax_fields"),
        ("schools", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="feepayment",
            name="reversal_reason",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="feepayment",
            name="reversed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="feepayment",
            name="reversed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="reversed_fee_payments",
                to="schools.schooluser",
            ),
        ),
    ]
