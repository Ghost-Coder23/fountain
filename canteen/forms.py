from django import forms
from academics.models import Student
from schools.models import Campus
from .models import MenuItem, MealSale


class MenuItemForm(forms.ModelForm):
    class Meta:
        model = MenuItem
        fields = ("campus", "name", "category", "description", "price", "is_available")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses


class CartSaleForm(forms.Form):
    campus = forms.ModelChoiceField(queryset=Campus.objects.none())
    student = forms.ModelChoiceField(queryset=Student.objects.none(), required=False)
    payment_method = forms.ChoiceField(choices=MealSale.PAYMENT_CHOICES)
    notes = forms.CharField(max_length=240, required=False, widget=forms.TextInput(attrs={"placeholder": "Optional order note"}))

    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["student"].queryset = Student.objects.filter(
            school=school, is_active=True, is_deleted=False
        ).select_related("user")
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

    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["student"].queryset = Student.objects.filter(
            school=school, is_active=True, is_deleted=False
        ).select_related("user", "current_class__campus")
        self.fields["campus"].queryset = campuses
