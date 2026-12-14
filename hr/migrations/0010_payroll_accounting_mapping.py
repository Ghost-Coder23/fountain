import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0009_immutable_payroll_slips"),
        ("finance", "0009_supplier_bill_tax_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="PayrollAccountingMapping",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("employer_contribution_expense_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hr_employer_expense_mappings", to="finance.account")),
                ("journal", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hr_payroll_mappings", to="finance.journal")),
                ("payroll_payable_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hr_payroll_payable_mappings", to="finance.account")),
                ("salary_expense_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hr_salary_expense_mappings", to="finance.account")),
                ("school", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="hr_payroll_accounting_mapping", to="schools.school")),
                ("statutory_payable_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="hr_statutory_payable_mappings", to="finance.account")),
            ],
        ),
    ]
