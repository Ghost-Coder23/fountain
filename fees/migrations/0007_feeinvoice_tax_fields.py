from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("fees", "0006_feeinvoice_is_void_feeinvoice_replaced_invoice_and_more"),
        ("finance", "0008_opening_balances_tax_configuration"),
    ]

    operations = [
        migrations.AddField(
            model_name="feeinvoice",
            name="tax_rate",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="fee_invoices", to="finance.taxrate"),
        ),
        migrations.AddField(
            model_name="feeinvoice",
            name="tax_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=12),
        ),
    ]
