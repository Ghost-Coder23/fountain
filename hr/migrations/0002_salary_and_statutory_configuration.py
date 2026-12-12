import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0001_initial"),
        ("schools", "0011_school_roles_and_granular_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SalaryComponent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32)), ("name", models.CharField(max_length=120)),
                ("category", models.CharField(choices=[("earning", "Earning"), ("deduction", "Employee deduction"), ("employer", "Employer contribution")], max_length=12)),
                ("taxable", models.BooleanField(default=True)), ("pensionable", models.BooleanField(default=False)),
                ("recurring_default", models.BooleanField(default=True)), ("active", models.BooleanField(default=True)),
                ("description", models.TextField(blank=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_salary_components", to="schools.school")),
            ],
            options={"ordering": ("category", "name")},
        ),
        migrations.CreateModel(
            name="SalaryStructure",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=32)), ("name", models.CharField(max_length=120)),
                ("pay_frequency", models.CharField(choices=[("monthly", "Monthly"), ("fortnightly", "Fortnightly"), ("weekly", "Weekly"), ("daily", "Daily"), ("hourly", "Hourly")], default="monthly", max_length=12)),
                ("description", models.TextField(blank=True)), ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_salary_structures", to="schools.school")),
            ],
            options={"ordering": ("name",)},
        ),
        migrations.CreateModel(
            name="StatutoryRuleSet",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("authority", models.CharField(choices=[("zimra", "ZIMRA"), ("nssa", "NSSA"), ("nec", "NEC"), ("apwcs", "APWCS"), ("other", "Other")], max_length=12)),
                ("code", models.CharField(max_length=48)), ("name", models.CharField(max_length=160)),
                ("version", models.CharField(max_length=40)),
                ("currency_scope", models.CharField(choices=[("USD", "USD"), ("ZWG", "ZiG"), ("BOTH", "Both"), ("ANY", "Not currency-specific")], default="ANY", max_length=8)),
                ("effective_from", models.DateField()), ("effective_to", models.DateField(blank=True, null=True)),
                ("source_title", models.CharField(max_length=200)), ("source_reference", models.CharField(blank=True, max_length=120)),
                ("source_url", models.URLField(blank=True)), ("publication_date", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")], db_index=True, default="draft", max_length=12)),
                ("approved_at", models.DateTimeField(blank=True, null=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="approved_hr_rule_sets", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_statutory_rule_sets", to="schools.school")),
            ],
            options={"ordering": ("-effective_from", "authority", "code")},
        ),
        migrations.CreateModel(
            name="PayrollExchangeRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("base_currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("quote_currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("effective_date", models.DateField()),
                ("rate", models.DecimalField(decimal_places=8, help_text="Quote currency units for one unit of base currency.", max_digits=20, validators=[django.core.validators.MinValueValidator(Decimal("0.00000001"))])),
                ("source", models.CharField(max_length=160)), ("source_url", models.URLField(blank=True)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("approved", "Approved"), ("retired", "Retired")], default="draft", max_length=12)),
                ("approved_at", models.DateTimeField(blank=True, null=True)), ("created_at", models.DateTimeField(auto_now_add=True)),
                ("approved_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="approved_hr_exchange_rates", to=settings.AUTH_USER_MODEL)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="hr_exchange_rates", to="schools.school")),
            ],
            options={"ordering": ("-effective_date",)},
        ),
        migrations.CreateModel(
            name="SalaryStructureLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sequence", models.PositiveSmallIntegerField(default=10)),
                ("amount_type", models.CharField(choices=[("fixed", "Fixed amount"), ("percent_basic", "Percentage of basic salary")], default="fixed", max_length=16)),
                ("amount", models.DecimalField(decimal_places=4, default=Decimal("0.0000"), max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], default="USD", max_length=3)),
                ("effective_from", models.DateField()), ("effective_to", models.DateField(blank=True, null=True)),
                ("active", models.BooleanField(default=True)),
                ("component", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="structure_lines", to="hr.salarycomponent")),
                ("structure", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="hr.salarystructure")),
            ],
            options={"ordering": ("sequence", "id")},
        ),
        migrations.CreateModel(
            name="EmployeePayItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=16, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("currency", models.CharField(choices=[("USD", "US Dollar"), ("ZWG", "Zimbabwe Gold (ZiG)")], max_length=3)),
                ("start_date", models.DateField()), ("end_date", models.DateField(blank=True, null=True)),
                ("is_recurring", models.BooleanField(default=True)), ("active", models.BooleanField(default=True)),
                ("reference", models.CharField(blank=True, max_length=80)), ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("component", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="employee_items", to="hr.salarycomponent")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_hr_pay_items", to=settings.AUTH_USER_MODEL)),
                ("employee", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pay_items", to="hr.employee")),
            ],
            options={"ordering": ("-start_date", "component__name")},
        ),
        migrations.CreateModel(
            name="StatutoryRuleItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=48)), ("label", models.CharField(max_length=160)),
                ("rule_type", models.CharField(choices=[("tax_band", "Tax band"), ("contribution", "Contribution"), ("levy", "Levy"), ("credit", "Tax credit"), ("ceiling", "Insurable earnings ceiling"), ("minimum_wage", "Minimum wage"), ("fixed", "Fixed amount")], max_length=16)),
                ("currency", models.CharField(choices=[("USD", "USD"), ("ZWG", "ZiG"), ("BOTH", "Both")], default="USD", max_length=3)),
                ("threshold_from", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("threshold_to", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("rate_percent", models.DecimalField(blank=True, decimal_places=5, max_digits=9, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("employee_rate_percent", models.DecimalField(blank=True, decimal_places=5, max_digits=9, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("employer_rate_percent", models.DecimalField(blank=True, decimal_places=5, max_digits=9, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("fixed_amount", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("ceiling_amount", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True, validators=[django.core.validators.MinValueValidator(Decimal("0"))])),
                ("institution_classification", models.CharField(blank=True, max_length=100)), ("grade", models.CharField(blank=True, max_length=32)),
                ("sequence", models.PositiveSmallIntegerField(default=10)), ("notes", models.TextField(blank=True)),
                ("rule_set", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="items", to="hr.statutoryruleset")),
            ],
            options={"ordering": ("sequence", "threshold_from", "id")},
        ),
        migrations.AddField(model_name="employmentcontract", name="salary_structure", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="contracts", to="hr.salarystructure")),
        migrations.AddConstraint(model_name="salarycomponent", constraint=models.UniqueConstraint(fields=("school", "code"), name="hr_unique_salary_component_code")),
        migrations.AddConstraint(model_name="salarystructure", constraint=models.UniqueConstraint(fields=("school", "code"), name="hr_unique_salary_structure_code")),
        migrations.AddConstraint(model_name="statutoryruleset", constraint=models.UniqueConstraint(fields=("school", "authority", "code", "version", "currency_scope"), name="hr_unique_statutory_rule_version")),
        migrations.AddConstraint(model_name="payrollexchangerate", constraint=models.UniqueConstraint(fields=("school", "base_currency", "quote_currency", "effective_date"), name="hr_unique_exchange_rate_date")),
        migrations.AddConstraint(model_name="salarystructureline", constraint=models.UniqueConstraint(fields=("structure", "component", "effective_from"), name="hr_unique_structure_component_date")),
        migrations.AddIndex(model_name="employeepayitem", index=models.Index(fields=["employee", "active", "start_date"], name="hr_employee_pay_item_idx")),
        migrations.AddConstraint(model_name="statutoryruleitem", constraint=models.UniqueConstraint(fields=("rule_set", "code", "currency", "institution_classification", "grade"), name="hr_unique_statutory_rule_item")),
    ]
