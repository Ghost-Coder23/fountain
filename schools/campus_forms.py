from django import forms

from .models import Campus, CampusUserAssignment, SchoolUser


class CampusForm(forms.ModelForm):
    class Meta:
        model = Campus
        fields = ("name", "code", "address", "phone", "email", "is_active")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. NORTH"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, school, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        duplicates = Campus.objects.filter(school=self.school, code__iexact=code)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("This campus code is already in use.")
        return code

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk and self.instance.is_default and not cleaned.get("is_active", True):
            self.add_error("is_active", "The default campus must remain active.")
        return cleaned


class CampusAssignmentForm(forms.ModelForm):
    class Meta:
        model = CampusUserAssignment
        fields = ("school_user", "role", "is_primary", "is_active")
        widgets = {
            "school_user": forms.Select(attrs={"class": "form-select"}),
            "role": forms.Select(attrs={"class": "form-select"}),
            "is_primary": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, school, campus, **kwargs):
        self.school = school
        self.campus = campus
        super().__init__(*args, **kwargs)
        self.fields["school_user"].queryset = (
            SchoolUser.objects.filter(school=school, is_active=True)
            .select_related("user").order_by("user__first_name", "user__last_name", "user__username")
        )
        self.fields["school_user"].label_from_instance = (
            lambda member: f"{member.user.get_full_name() or member.user.username} · {member.get_role_display()}"
        )

    def clean_school_user(self):
        member = self.cleaned_data["school_user"]
        if member.school_id != self.school.pk:
            raise forms.ValidationError("Select a user belonging to this school.")
        return member
