from django import forms
from .models import AssetCategory, AssetItem
from schools.models import Campus


class AssetCategoryForm(forms.ModelForm):
    class Meta:
        model = AssetCategory
        fields = ['name', 'description']


class AssetItemForm(forms.ModelForm):
    class Meta:
        model = AssetItem
        fields = ['campus', 'category', 'name', 'description', 'quantity', 'condition', 'location']
        widgets = {
            'campus': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
        }
