"""Fees forms"""
from django import forms
from django.utils import timezone
from datetime import time, datetime
import pytz
from .models import FeeStructure, FeeInvoice, FeePayment, PaymentConfig, Expense, ExpenseCategory
from academics.models import ClassLevel, AcademicYear
from results.models import Term
from finance.models import TaxRate


def _positive_amount(form, label):
    amount = form.cleaned_data.get('amount')
    if amount is not None and amount <= 0:
        raise forms.ValidationError(f"{label} must be greater than zero.")
    return amount


class FeeStructureForm(forms.ModelForm):
    class Meta:
        model = FeeStructure
        fields = ['name', 'class_level', 'academic_year', 'billing_cycle', 'term', 'month', 'amount', 'currency', 'is_mandatory', 'due_date', 'description']
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.currency and self.instance.currency not in dict(self.fields['currency'].choices):
            self.fields['currency'].choices = list(self.fields['currency'].choices) + [(self.instance.currency, self.instance.currency)]
        if school:
            self.fields['class_level'].queryset = ClassLevel.objects.filter(school=school)
            self.fields['class_level'].empty_label = "All Classes"
            self.fields['academic_year'].queryset = AcademicYear.objects.filter(school=school)
            self.fields['term'].queryset = Term.objects.filter(academic_year__school=school)
            self.fields['term'].empty_label = "All Terms"
            self.fields['month'].empty_label = "All Months"
            self.fields['class_level'].required = False
            self.fields['term'].required = False
            self.fields['month'].required = False

    def clean_amount(self):
        return _positive_amount(self, "Fee amount")

    def clean(self):
        cleaned = super().clean()
        term = cleaned.get('term')
        academic_year = cleaned.get('academic_year')
        if term and academic_year and term.academic_year_id != academic_year.pk:
            self.add_error('term', 'Choose a term in the selected academic year.')
        if cleaned.get('billing_cycle') == 'termly':
            cleaned['month'] = None
        return cleaned


class FeeInvoiceForm(forms.ModelForm):
    currency = forms.ChoiceField(choices=FeeStructure.CURRENCY_CHOICES)

    class Meta:
        model = FeeInvoice
        fields = ['student', 'fee_structure', 'academic_year', 'term', 'billing_month', 'billing_year', 'amount', 'currency', 'tax_rate', 'due_date', 'notes']
        labels = {
            'billing_month': 'Billing Month',
            'billing_year': 'Billing Year',
        }
        widgets = {
            'student': forms.Select(attrs={'class': 'searchable-select'}),
            'fee_structure': forms.Select(attrs={'class': 'searchable-select'}),
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'billing_year': forms.NumberInput(attrs={'min': 2000, 'max': 2100}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, school=None, selected_period=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            from academics.models import Student
            self.fields['student'].queryset = Student.objects.filter(school=school, is_active=True).select_related('user')
            self.fields['fee_structure'].queryset = FeeStructure.objects.filter(school=school)
            self.fields['academic_year'].queryset = AcademicYear.objects.filter(school=school)
            self.fields['term'].queryset = Term.objects.filter(academic_year__school=school)
            self.fields['tax_rate'].queryset = TaxRate.objects.filter(school=school, is_active=True, treatment__in=('standard', 'zero', 'exempt'))
            self.fields['tax_rate'].required = False
            self.fields['tax_rate'].label = 'Sales tax treatment (optional)'
            self.fields['tax_rate'].help_text = 'Invoice amount is tax-inclusive. Leave blank for no tax.'
            try:
                tax_config = school.tax_configuration
                if tax_config.is_registered and tax_config.default_sales_tax_id:
                    self.fields['tax_rate'].initial = tax_config.default_sales_tax_id
            except Exception:
                pass
            self.fields['fee_structure'].required = False
            self.fields['academic_year'].required = False
            self.fields['term'].required = False
            self.fields['billing_month'].required = False
            self.fields['billing_year'].required = False

        if selected_period and not self.is_bound:
            if selected_period.get('academic_year'):
                self.fields['academic_year'].initial = selected_period['academic_year']
            if selected_period.get('term'):
                self.fields['term'].initial = selected_period['term']
            if selected_period['scope'] == 'month':
                self.fields['billing_month'].initial = selected_period['month']
                self.fields['billing_year'].initial = selected_period['year']

    def clean_amount(self):
        return _positive_amount(self, "Invoice amount")

    def clean(self):
        cleaned = super().clean()
        month = cleaned.get('billing_month')
        year = cleaned.get('billing_year')
        term = cleaned.get('term')

        if month and not year:
            self.add_error('billing_year', 'Enter a billing year for this month.')
        if year and not month:
            self.add_error('billing_month', 'Select a billing month for this year.')
        if not month and not term:
            raise forms.ValidationError('Select either a billing month/year or a term for this invoice.')
        # The school's default tax is preselected, so clearing it means "no tax".
        self.instance.tax_declined = 'tax_rate' in self.data and not cleaned.get('tax_rate')
        return cleaned


def _clean_payment_reference(form):
    reference = form.cleaned_data.get('reference') or ''
    if reference.strip().lower() == FeePayment.CREDIT_REFERENCE.lower():
        raise forms.ValidationError("This reference is reserved. Use the Apply credit button to spend student credit.")
    return reference


class FeePaymentForm(forms.ModelForm):
    class Meta:
        model = FeePayment
        fields = ['amount', 'currency', 'method', 'reference', 'payment_date', 'notes']
        labels = {
            'reference': 'Receipt Number'
        }
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['payment_date'].required = False

    def clean_amount(self):
        return _positive_amount(self, "Payment amount")

    def clean_reference(self):
        return _clean_payment_reference(self)

    def clean_payment_date(self):
        date_obj = self.cleaned_data.get('payment_date')
        if date_obj:
            tz = pytz.timezone('Africa/Harare')
            dt = tz.localize(datetime.combine(date_obj, time(12, 0)))
            return dt
        return timezone.now()


class PaymentConfigForm(forms.ModelForm):
    class Meta:
        model = PaymentConfig
        # Paynow has no online checkout yet and is not on the settings page, so
        # it must stay out of this form or saving would blank the stored values.
        fields = [
            'accept_cash', 'accept_ecocash', 'ecocash_merchant_code',
            'accept_bank_transfer', 'bank_name', 'bank_account_number', 'bank_branch',
            'auto_generate_invoices', 'invoice_generation_day'
        ]

    def clean_invoice_generation_day(self):
        day = self.cleaned_data['invoice_generation_day']
        if not 1 <= day <= 28:
            raise forms.ValidationError("Choose a day between 1 and 28.")
        return day


class ExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ['name', 'description']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 2}),
        }


class ExpenseForm(forms.ModelForm):
    currency = forms.ChoiceField(choices=FeeStructure.CURRENCY_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.currency and self.instance.currency not in dict(self.fields['currency'].choices):
            self.fields['currency'].choices = list(self.fields['currency'].choices) + [(self.instance.currency, self.instance.currency)]

    class Meta:
        model = Expense
        fields = ['category', 'title', 'amount', 'currency', 'date', 'reference', 'notes']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            self.fields['category'].queryset = ExpenseCategory.objects.filter(school=school)

    def clean_amount(self):
        return _positive_amount(self, "Expense amount")


class QuickPaymentForm(forms.Form):
    """Combines invoice creation and payment in one step"""
    student = forms.ModelChoiceField(queryset=None, widget=forms.Select(attrs={'class': 'searchable-select'}))
    fee_structure = forms.ModelChoiceField(queryset=None, required=False, help_text="Select a fee structure to auto-fill details", widget=forms.Select(attrs={'class': 'searchable-select'}))
    academic_year = forms.ModelChoiceField(queryset=None, required=False)
    term = forms.ModelChoiceField(queryset=None, required=False)
    billing_month = forms.ChoiceField(choices=[('', 'Whole Term')] + FeeStructure.MONTH_CHOICES, required=False, label='Billing Month')
    billing_year = forms.IntegerField(required=False, min_value=2000, max_value=2100, label='Billing Year')
    amount = forms.DecimalField(max_digits=12, decimal_places=2)
    currency = forms.ChoiceField(choices=FeeStructure.CURRENCY_CHOICES)
    method = forms.ChoiceField(choices=FeePayment.METHOD_CHOICES)
    reference = forms.CharField(max_length=100, required=False, label="Receipt Number")
    payment_date = forms.DateField(initial=timezone.now, widget=forms.DateInput(attrs={'type': 'date'}))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, school=None, selected_period=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.currency and self.instance.currency not in dict(self.fields['currency'].choices):
            self.fields['currency'].choices = list(self.fields['currency'].choices) + [(self.instance.currency, self.instance.currency)]
        if school:
            from academics.models import Student
            self.fields['student'].queryset = Student.objects.filter(school=school, is_active=True).select_related('user')
            self.fields['fee_structure'].queryset = FeeStructure.objects.filter(school=school)
            self.fields['academic_year'].queryset = AcademicYear.objects.filter(school=school)
            self.fields['term'].queryset = Term.objects.filter(academic_year__school=school)

        if selected_period and not self.is_bound:
            if selected_period.get('academic_year'):
                self.fields['academic_year'].initial = selected_period['academic_year']
            if selected_period.get('term'):
                self.fields['term'].initial = selected_period['term']
            if selected_period['scope'] == 'month':
                self.fields['billing_month'].initial = selected_period['month']
                self.fields['billing_year'].initial = selected_period['year']

    def clean_amount(self):
        return _positive_amount(self, "Payment amount")

    def clean_reference(self):
        return _clean_payment_reference(self)

    def clean(self):
        cleaned = super().clean()
        month = cleaned.get('billing_month')
        year = cleaned.get('billing_year')
        term = cleaned.get('term')
        structure = cleaned.get('fee_structure')
        currency = cleaned.get('currency')
        if structure and currency and structure.currency != currency:
            self.add_error('currency', f'{structure.name} is billed in {structure.currency}. Record the payment in {structure.currency}.')
        if month:
            cleaned['billing_month'] = int(month)
            if not year:
                self.add_error('billing_year', 'Enter a billing year for this month.')
        elif year:
            self.add_error('billing_month', 'Select a billing month for this year.')
        elif not term:
            raise forms.ValidationError('Select either a billing month/year or a term for this payment invoice.')
        return cleaned
