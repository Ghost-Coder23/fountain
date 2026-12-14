import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0014_rule_item_tax_pension_flags"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PayrollWorkCalendarDay",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("calendar_date", models.DateField()),
                ("day_type", models.CharField(choices=[("working", "Working day"), ("weekend", "Weekend"), ("holiday", "Public holiday"), ("closure", "School closure")], default="working", max_length=12)),
                ("standard_hours", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("description", models.CharField(blank=True, max_length=160)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="payroll_calendar_days", to="schools.school")),
            ],
            options={"ordering": ("calendar_date",)},
        ),
        migrations.AddConstraint(
            model_name="payrollworkcalendarday",
            constraint=models.UniqueConstraint(fields=("school", "calendar_date"), name="hr_unique_school_payroll_calendar_date"),
        ),
    ]
