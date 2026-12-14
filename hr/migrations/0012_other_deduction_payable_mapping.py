import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("hr", "0011_employee_loans_and_repayments")]

    operations = [
        migrations.AddField(
            model_name="payrollaccountingmapping",
            name="other_deduction_payable_account",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="hr_other_deduction_payable_mappings",
                to="finance.account",
                default=1,
            ),
            preserve_default=False,
        ),
    ]
