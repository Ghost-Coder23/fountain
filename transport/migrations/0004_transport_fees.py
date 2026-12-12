import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("transport", "0003_maintenance_and_incidents"),
        ("fees", "0007_feeinvoice_tax_fields"),
        ("schools", "0011_school_roles_and_granular_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="TransportFeeSchedule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("currency", models.CharField(choices=[("USD", "USD"), ("ZWG", "ZiG")], default="USD", max_length=3)),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("due_day", models.PositiveSmallIntegerField(default=5)),
                ("prorate_partial_months", models.BooleanField(default=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_transport_fee_schedules", to="schools.schooluser")),
                ("route", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="fee_schedules", to="transport.transportroute")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transport_fee_schedules", to="schools.school")),
            ],
            options={"ordering": ("route__name", "-effective_from")},
        ),
        migrations.AddConstraint(
            model_name="transportfeeschedule",
            constraint=models.UniqueConstraint(fields=("route", "effective_from"), name="unique_transport_fee_schedule_start"),
        ),
        migrations.AddConstraint(
            model_name="transportfeeschedule",
            constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="transport_fee_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="transportfeeschedule",
            constraint=models.CheckConstraint(condition=models.Q(("due_day__gte", 1), ("due_day__lte", 28)), name="transport_fee_due_day_valid"),
        ),
        migrations.CreateModel(
            name="TransportFeeCharge",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("period_start", models.DateField()),
                ("period_end", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("currency", models.CharField(choices=[("USD", "USD"), ("ZWG", "ZiG")], max_length=3)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("allocation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="fee_charges", to="transport.studenttransportallocation")),
                ("invoice", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="transport_fee_charge", to="fees.feeinvoice")),
                ("schedule", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="charges", to="transport.transportfeeschedule")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="transport_fee_charges", to="schools.school")),
            ],
            options={"ordering": ("-period_start", "allocation__student__admission_number")},
        ),
        migrations.AddConstraint(
            model_name="transportfeechargE".lower(),
            constraint=models.UniqueConstraint(fields=("allocation", "period_start"), name="unique_transport_fee_charge_period"),
        ),
        migrations.AddConstraint(
            model_name="transportfeechargE".lower(),
            constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="transport_fee_charge_positive"),
        ),
        migrations.AddConstraint(
            model_name="transportfeechargE".lower(),
            constraint=models.CheckConstraint(condition=models.Q(("period_end__gte", models.F("period_start"))), name="transport_fee_charge_period_valid"),
        ),
    ]
