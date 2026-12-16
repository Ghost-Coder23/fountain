from decimal import Decimal

from django import forms
from .models import Account, Journal
from .services import CURRENCIES, DEFAULT_ACCOUNTS

CURRENCY_CHOICES = [(code, code) for code in CURRENCIES]
SYSTEM_ACCOUNT_CODES = {row[0] for row in DEFAULT_ACCOUNTS}


def _style(fields):
    for field in fields.values():
        is_checkbox = isinstance(field.widget, forms.CheckboxInput)
        field.widget.attrs.update({"class": "form-check-input" if is_checkbox else "form-control"})


class SimpleTransactionForm(forms.Form):
    KIND = [("income", "Money received"), ("expense", "Money spent")]
    kind = forms.ChoiceField(choices=KIND)
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(max_length=240)
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_digits=14, decimal_places=2)
    currency = forms.ChoiceField(choices=CURRENCY_CHOICES)
    payment_account = forms.ModelChoiceField(queryset=Account.objects.none(), label="Received / paid through")
    category_account = forms.ModelChoiceField(queryset=Account.objects.none(), label="Category")
    reference = forms.CharField(max_length=80, required=False)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["payment_account"].queryset = Account.objects.filter(school=school, is_active=True, is_cash_account=True)
        self.fields["category_account"].queryset = Account.objects.filter(school=school, is_active=True, account_type__in=("income", "expense"))
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        self.fields["kind"].widget.attrs["class"] = "form-select"
        self.fields["currency"].widget.attrs["class"] = "form-select"
        self.fields["payment_account"].widget.attrs["class"] = "form-select"
        self.fields["category_account"].widget.attrs["class"] = "form-select"


class AccountForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ("code", "name", "account_type", "description", "is_cash_account", "allow_reconciliation", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        _style(self.fields)
        self.fields["account_type"].widget.attrs["class"] = "form-select"

    def clean_code(self):
        code = self.cleaned_data["code"]
        qs = Account.objects.filter(school=self.school, code=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("An account with this code already exists.")
        return code

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_cash_account") and cleaned.get("account_type") not in (None, "", "asset"):
            self.add_error("is_cash_account", "Only an asset account can be a cash or bank account.")
        if self.instance.pk:
            original = Account.objects.get(pk=self.instance.pk)
            is_system = original.code in SYSTEM_ACCOUNT_CODES
            locked = ["code", "account_type"] if is_system or original.journal_lines.exists() else []
            if is_system:
                locked.append("is_cash_account")
                if not cleaned.get("is_active"):
                    self.add_error("is_active", "Automatic postings use this account, so it cannot be archived.")
            for name in locked:
                if name in cleaned and cleaned[name] != getattr(original, name):
                    self.add_error(name, "This cannot be changed because the account is used by postings.")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.school = self.school
        if commit:
            obj.save()
        return obj


class JournalEntryForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    journal = forms.ModelChoiceField(queryset=Journal.objects.none())
    reference = forms.CharField(max_length=80, required=False)
    description = forms.CharField(max_length=240)
    currency = forms.ChoiceField(choices=CURRENCY_CHOICES)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["journal"].queryset = Journal.objects.filter(school=school, is_active=True)
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        self.fields["journal"].widget.attrs["class"] = "form-select"
        self.fields["currency"].widget.attrs["class"] = "form-select"


class JournalLineForm(forms.Form):
    account = forms.ModelChoiceField(queryset=Account.objects.none(), required=False)
    description = forms.CharField(max_length=240, required=False)
    debit = forms.DecimalField(min_value=0, max_digits=14, decimal_places=2, required=False)
    credit = forms.DecimalField(min_value=0, max_digits=14, decimal_places=2, required=False)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = Account.objects.filter(school=school, is_active=True)
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        self.fields["account"].widget.attrs["class"] = "form-select"

    def clean(self):
        cleaned = super().clean()
        debit = cleaned.get("debit") or 0
        credit = cleaned.get("credit") or 0
        account = cleaned.get("account")
        if debit and credit:
            raise forms.ValidationError("A line can be either a debit or a credit, not both.")
        if (debit or credit) and not account:
            self.add_error("account", "Choose an account for this amount.")
        return cleaned


class BankReconciliationForm(forms.Form):
    account = forms.ModelChoiceField(queryset=Account.objects.none(), label="Bank or cash account")
    period_start = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    period_end = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    currency = forms.ChoiceField(choices=CURRENCY_CHOICES)
    opening_balance = forms.DecimalField(max_digits=16, decimal_places=2)
    statement_balance = forms.DecimalField(max_digits=16, decimal_places=2)
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = Account.objects.filter(
            school=school, is_active=True, is_cash_account=True, allow_reconciliation=True,
        )
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        self.fields["account"].widget.attrs["class"] = "form-select"
        self.fields["currency"].widget.attrs["class"] = "form-select"

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("period_start") and cleaned.get("period_end") and cleaned["period_start"] > cleaned["period_end"]:
            raise forms.ValidationError("The period start must be on or before the period end.")
        return cleaned


from .models import Supplier, SupplierBill, SupplierPayment


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ("name", "contact_person", "email", "phone", "tax_number", "address", "is_active")
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        _style(self.fields)

    def clean_name(self):
        name = self.cleaned_data["name"]
        qs = Supplier.objects.filter(school=self.school, name=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A supplier with this name already exists.")
        return name

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.school = self.school
        if commit:
            obj.save()
        return obj


class SupplierBillForm(forms.ModelForm):
    currency = forms.ChoiceField(choices=CURRENCY_CHOICES)

    class Meta:
        model = SupplierBill
        fields = ("supplier", "bill_number", "issue_date", "due_date", "currency", "description", "expense_account", "amount", "tax_rate")
        widgets = {
            "issue_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.instance.school = school
        self.fields["supplier"].queryset = Supplier.objects.filter(school=school, is_active=True)
        self.fields["expense_account"].queryset = Account.objects.filter(school=school, account_type="expense", is_active=True)
        from .models import TaxRate
        self.fields["tax_rate"].queryset = TaxRate.objects.filter(school=school, is_active=True, treatment__in=("standard", "zero", "exempt"))
        self.fields["tax_rate"].required = False
        self.fields["tax_rate"].label = "Purchase tax treatment (optional)"
        self.fields["tax_rate"].help_text = "Bill amount is tax-inclusive. Leave blank when no recoverable tax is charged."
        try:
            tax_config = school.tax_configuration
            if tax_config.is_registered and tax_config.default_purchase_tax_id:
                self.fields["tax_rate"].initial = tax_config.default_purchase_tax_id
        except Exception:
            pass
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        for name in ("supplier", "currency", "expense_account", "tax_rate"):
            self.fields[name].widget.attrs["class"] = "form-select"

    def clean(self):
        cleaned = super().clean()
        supplier = cleaned.get("supplier")
        account = cleaned.get("expense_account")
        if supplier and supplier.school_id != self.school.pk:
            self.add_error("supplier", "Choose a supplier from this school.")
        if account and account.school_id != self.school.pk:
            self.add_error("expense_account", "Choose an account from this school.")
        if supplier and cleaned.get("bill_number") and SupplierBill.objects.filter(
            school=self.school, supplier=supplier, bill_number=cleaned["bill_number"],
        ).exists():
            self.add_error("bill_number", "A bill with this number is already recorded for this supplier.")
        if cleaned.get("due_date") and cleaned.get("issue_date") and cleaned["due_date"] < cleaned["issue_date"]:
            self.add_error("due_date", "The due date cannot be before the issue date.")
        # The school's default is preselected, so a blank choice means "no tax".
        self.instance.tax_declined = not cleaned.get("tax_rate")
        return cleaned

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.school = self.school
        if commit:
            obj.save()
        return obj


class SupplierPaymentForm(forms.Form):
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_digits=16, decimal_places=2)
    payment_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    payment_account = forms.ModelChoiceField(queryset=Account.objects.none())
    reference = forms.CharField(max_length=100, required=False)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["payment_account"].queryset = Account.objects.filter(
            school=school, is_active=True, is_cash_account=True,
        )
        for field in self.fields.values():
            field.widget.attrs.update({"class": "form-control"})
        self.fields["payment_account"].widget.attrs["class"] = "form-select"
