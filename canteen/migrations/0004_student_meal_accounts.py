import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("canteen", "0003_mealsalerefund"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="mealsale",
            name="payment_method",
            field=models.CharField(
                choices=[("cash", "Cash"), ("mobile_money", "Mobile money"), ("card", "Card"), ("voucher", "Voucher"), ("student_account", "Student meal account")],
                default="cash", max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="mealsalerefund",
            name="refund_method",
            field=models.CharField(
                choices=[("cash", "Cash"), ("mobile_money", "Mobile money"), ("card", "Card reversal"), ("voucher", "Voucher"), ("student_account", "Student meal account")],
                default="cash", max_length=16,
            ),
        ),
        migrations.CreateModel(
            name="MealAccount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("campus", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="meal_accounts", to="schools.campus")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="meal_accounts", to="schools.school")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="meal_accounts", to="academics.student")),
            ],
            options={"ordering": ("student__admission_number",)},
        ),
        migrations.AddConstraint(
            model_name="mealaccount",
            constraint=models.UniqueConstraint(fields=("school", "student"), name="unique_meal_account_per_student_school"),
        ),
        migrations.CreateModel(
            name="MealAccountTransaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("transaction_type", models.CharField(choices=[("credit", "Credit"), ("debit", "Debit")], max_length=8)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("description", models.CharField(max_length=240)),
                ("reference", models.CharField(blank=True, db_index=True, max_length=32)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transactions", to="canteen.mealaccount")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="meal_account_transactions", to=settings.AUTH_USER_MODEL)),
                ("refund", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="account_transactions", to="canteen.mealsalerefund")),
                ("sale", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="account_transactions", to="canteen.mealsale")),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="mealaccounttransaction",
            constraint=models.CheckConstraint(condition=models.Q(amount__gt=0), name="meal_account_transaction_amount_positive"),
        ),
        migrations.AddConstraint(
            model_name="mealaccounttransaction",
            constraint=models.UniqueConstraint(condition=models.Q(sale__isnull=False), fields=("sale",), name="one_meal_account_debit_per_sale_line"),
        ),
        migrations.AddConstraint(
            model_name="mealaccounttransaction",
            constraint=models.UniqueConstraint(condition=models.Q(refund__isnull=False), fields=("refund",), name="one_meal_account_credit_per_refund"),
        ),
    ]
