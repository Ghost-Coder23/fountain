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

class MaintenanceManagementForm(forms.ModelForm):
    class Meta:
        model = MaintenanceWorkOrder
        fields = ("status", "assigned_to", "scheduled_for", "cost", "currency", "resolution_notes")
        widgets = {
            "scheduled_for": forms.DateInput(attrs={"type": "date"}),
            "resolution_notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        from schools.models import SchoolUser
        active_user_ids = SchoolUser.objects.filter(
            school=school, is_active=True
        ).values_list("user_id", flat=True)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(
            pk__in=active_user_ids
        ).order_by("first_name", "last_name", "username")
        self.fields["currency"].help_text = "Use the currency of the maintenance cost (for example USD or ZiG)."

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("status") == MaintenanceWorkOrder.Status.SCHEDULED and not cleaned.get("scheduled_for"):
            self.add_error("scheduled_for", "Choose a date for scheduled maintenance.")
        return cleaned


class MaintenanceScheduleForm(forms.ModelForm):
    class Meta:
        from .models import MaintenanceSchedule
        model = MaintenanceSchedule
        fields = (
            "campus", "asset", "title", "description", "frequency",
            "next_due_date", "assigned_to", "is_active", "notes",
        )
        widgets = {
            "next_due_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, school, campuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = school
        self.fields["campus"].queryset = campuses
        self.fields["asset"].queryset = Asset.objects.filter(
            school=school, campus__in=campuses
        ).exclude(status__in=[Asset.Status.RETIRED, Asset.Status.DISPOSED]).select_related("campus")
        from schools.models import SchoolUser
        active_user_ids = SchoolUser.objects.filter(
            school=school, is_active=True
        ).values_list("user_id", flat=True)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(
            pk__in=active_user_ids
        ).order_by("first_name", "last_name", "username")

    def clean(self):
        cleaned = super().clean()
        campus, asset = cleaned.get("campus"), cleaned.get("asset")
        if campus and asset and asset.campus_id != campus.pk:
            self.add_error("asset", "Choose an asset at the selected campus.")
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.school = self.school
        if commit:
            instance.save()
            self.save_m2m()
        return instance
