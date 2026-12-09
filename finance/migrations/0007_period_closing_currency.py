import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finance", "0006_accounting_periods")]
    operations = [
        migrations.CreateModel(
            name="AccountingPeriodClosing",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("currency", models.CharField(max_length=3)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("entry", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="period_closing_records", to="finance.journalentry")),
                ("period", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="closings", to="finance.accountingperiod")),
            ],
            options={"ordering": ("currency", "revision")},
        ),
        migrations.AddConstraint(
            model_name="accountingperiodclosing",
            constraint=models.UniqueConstraint(fields=("period", "currency", "revision"), name="finance_unique_period_closing_revision"),
        ),
    ]
