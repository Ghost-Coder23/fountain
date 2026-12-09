from django import forms
from .models import AssetCategory, AssetItem, AssetMovement


class AssetCategoryForm(forms.ModelForm):
    class Meta:
        model = AssetCategory
        fields = ['name', 'description']


class AssetItemForm(forms.ModelForm):
    class Meta:
        model = AssetItem
        fields = ['campus', 'category', 'name', 'description', 'quantity', 'minimum_quantity', 'unit_cost', 'condition', 'location']
        widgets = {
            'campus': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'rows': 3}),
        }


class AssetDetailsForm(forms.ModelForm):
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
