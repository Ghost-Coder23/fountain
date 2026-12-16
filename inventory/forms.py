from django import forms
from .models import AssetCategory, AssetItem, AssetMovement


class AssetCategoryForm(forms.ModelForm):
    class Meta:
        model = AssetCategory
        fields = ['name', 'description']

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if AssetCategory.objects.filter(
            school=self.instance.school, name__iexact=name
        ).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This asset category already exists.")
        return name


class RequiredAssetDetailsMixin:
    """Apply the school's Inventory settings on every asset form."""

    def clean(self):
        cleaned = super().clean()
        from configcenter.services import get_effective_setting
        for field, key, message in (
            ("location", "inventory.require_asset_location", "A location is required by the Inventory settings."),
            ("condition", "inventory.require_asset_condition", "An asset condition is required by the Inventory settings."),
        ):
            required = get_effective_setting(key=key, school=self.instance.school)[0]
            if required and field not in self.errors and not (cleaned.get(field) or "").strip():
                self.add_error(field, message)
        return cleaned


class AssetItemForm(RequiredAssetDetailsMixin, forms.ModelForm):
    class Meta:
        model = AssetItem
        fields = ['campus', 'category', 'name', 'description', 'quantity', 'minimum_quantity', 'unit_cost', 'condition', 'location']
        widgets = {
            'campus': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'rows': 3}),
        }


class AssetDetailsForm(RequiredAssetDetailsMixin, forms.ModelForm):
    class Meta:
        model = AssetItem
        fields = ['campus', 'category', 'name', 'description', 'minimum_quantity', 'unit_cost', 'condition', 'location', 'is_active']
        widgets = {
            'campus': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'rows': 3}),
        }


class AssetMovementForm(forms.ModelForm):
    class Meta:
        model = AssetMovement
        fields = ['movement_type', 'quantity', 'reference', 'notes']
        widgets = {'notes': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['movement_type'].choices = [
            (key, label) for key, label in AssetMovement.MovementType.choices
            if key != AssetMovement.MovementType.OPENING
        ]
from django import forms
from schools.models import Campus
from .models import AssetStocktake

class AssetStocktakeForm(forms.ModelForm):
    class Meta:
        model=AssetStocktake
        fields=("campus","stocktake_date","notes")
        widgets={"stocktake_date":forms.DateInput(attrs={"type":"date"}),"notes":forms.Textarea(attrs={"rows":2})}
    def __init__(self,*args,**kwargs):
        campuses=kwargs.pop("campuses")
        super().__init__(*args,**kwargs)
        self.fields["campus"].queryset=campuses

    def clean_campus(self):
        campus=self.cleaned_data["campus"]
        # Two open counts of one campus would each post the same variance.
        if AssetStocktake.objects.filter(campus=campus,status="draft").exists():
            raise forms.ValidationError("A draft stocktake is already open for this campus. Post or cancel it first.")
        if not AssetItem.objects.filter(campus=campus,is_active=True).exists():
            raise forms.ValidationError("This campus has no active assets to count. Add assets first.")
        return campus
