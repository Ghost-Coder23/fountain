from django import forms
from django.db.models import Q
from academics.models import Student
from schools.models import Campus
from .models import MenuItem, MealSale


def _campus_students(school, campuses):
    """Active students at the campuses this cashier serves."""
    return Student.objects.filter(
        school=school, is_active=True, is_deleted=False
    ).filter(
        Q(current_class__campus__in=campuses)
        | Q(campus_enrollments__is_current=True, campus_enrollments__campus__in=campuses)
        | Q(current_class__isnull=True, campus_enrollments__isnull=True)
    ).select_related("user", "current_class__campus").distinct()


class MenuItemForm(forms.ModelForm):
    class Meta:
        model = MenuItem
        fields = ("campus", "name", "category", "description", "price", "is_available")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses

    def _get_validation_exclusions(self):
        # The view sets the school, so check the one-name-per-campus rule here too.
        return super()._get_validation_exclusions() - {"school"}


class CartSaleForm(forms.Form):
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    student = forms.ModelChoiceField(queryset=Student.objects.none(), required=False)
    payment_method = forms.ChoiceField(choices=MealSale.PAYMENT_CHOICES)
    notes = forms.CharField(max_length=240, required=False, widget=forms.TextInput(attrs={"placeholder": "Optional order note"}))
    # Issued with the page and stored as the receipt number, so a form sent twice is saved once.
    token = forms.RegexField(r"^[0-9A-F]{12}$", required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["student"].queryset = _campus_students(school, campuses)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-select" if isinstance(field.widget, forms.Select) else "form-control")

from .models import MealSaleRefund
class MealSaleRefundForm(forms.ModelForm):
 class Meta:
  model=MealSaleRefund
  fields=("amount","reason","refund_method")


class MealAccountTopUpForm(forms.Form):
    student = forms.ModelChoiceField(queryset=Student.objects.none())
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01)
    description = forms.CharField(max_length=240, initial="Meal account top-up")
    token = forms.RegexField(r"^[0-9A-F]{12}$", required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = _campus_students(school, campuses)
        self.fields["campus"].queryset = campuses
