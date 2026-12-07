from django import forms
from .models import Account, Journal


class SimpleTransactionForm(forms.Form):
    KIND = [("income", "Money received"), ("expense", "Money spent")]
    kind = forms.ChoiceField(choices=KIND)
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    description = forms.CharField(max_length=240)
    amount = forms.DecimalField(min_value="0.01", max_digits=14, decimal_places=2)
    currency = forms.ChoiceField(choices=[("USD", "USD"), ("ZWG", "ZWG"), ("ZAR", "ZAR"), ("BWP", "BWP")])
    payment_account = forms.ModelChoiceField(queryset=Account.objects.none(), label="Received / paid through")
    category_account = forms.ModelChoiceField(queryset=Account.objects.none(), label="Category")
    reference = forms.CharField(max_length=80, required=False)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["payment_account"].queryset = Account.objects.filter(school=school, is_active=True, is_cash_account=True)
        self.fields["category_account"].queryset = Account.objects.filter(school=school, is_active=True, account_type__in=("income", "expense"))


class AccountForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ("code", "name", "account_type", "description", "is_cash_account", "allow_reconciliation", "is_active")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school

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
    currency = forms.ChoiceField(choices=[("USD", "USD"), ("ZWG", "ZWG"), ("ZAR", "ZAR"), ("BWP", "BWP")])
    debit_account = forms.ModelChoiceField(queryset=Account.objects.none())
    credit_account = forms.ModelChoiceField(queryset=Account.objects.none())
    amount = forms.DecimalField(min_value="0.01", max_digits=14, decimal_places=2)

    def __init__(self, school, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["journal"].queryset = Journal.objects.filter(school=school, is_active=True)
        self.fields["debit_account"].queryset = Account.objects.filter(school=school, is_active=True)
        self.fields["credit_account"].queryset = Account.objects.filter(school=school, is_active=True)
