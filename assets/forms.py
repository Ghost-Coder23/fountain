from django import forms
from django.contrib.auth import get_user_model

from .models import Asset, MaintenanceWorkOrder


class AssetForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = (
            "campus", "asset_tag", "name", "category", "description", "serial_number",
            "location", "assigned_to", "purchase_date", "purchase_cost", "currency",
            "warranty_expires_on", "status", "notes",
        )
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}),
            "warranty_expires_on": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["campus"].queryset = campuses
        from schools.models import SchoolUser
        active_user_ids = SchoolUser.objects.filter(
            school=school, is_active=True
        ).values_list("user_id", flat=True)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(
            pk__in=active_user_ids
        ).order_by("first_name", "last_name", "username")

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.school = self.school
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class MaintenanceWorkOrderForm(forms.ModelForm):
    class Meta:
        model = MaintenanceWorkOrder
        fields = ("campus", "asset", "title", "description", "priority")
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["campus"].queryset = campuses
        self.fields["asset"].queryset = Asset.objects.filter(
            school=school, campus__in=campuses, status__in=[Asset.Status.ACTIVE, Asset.Status.MAINTENANCE]
        ).select_related("campus")

    def clean(self):
        cleaned = super().clean()
        campus, asset = cleaned.get("campus"), cleaned.get("asset")
        if campus and asset and asset.campus_id != campus.pk:
            self.add_error("asset", "Choose an asset at the selected campus.")
        return cleaned
