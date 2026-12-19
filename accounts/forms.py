"""Accounts forms"""
from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from .models import UserProfile


class CustomAuthenticationForm(AuthenticationForm):
    """Authenticate using the account email address."""

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "That email and password don't match an account. Check both and try again.",
    }

    username = forms.EmailField(
        label="Email address",
        error_messages={"invalid": "Enter your full email address, such as name@school.com."},
        widget=forms.EmailInput(attrs={
            "class": "form-control",
            "placeholder": "Email address",
            "autocomplete": "username",
        }),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "Password",
            "autocomplete": "current-password",
        })
    )

    def clean_username(self):
        email = self.cleaned_data["username"].strip()
        matches = User.objects.filter(email__iexact=email)
        if matches.count() > 1:
            raise forms.ValidationError(
                "This email is linked to more than one account. Contact your administrator."
            )
        user = matches.first()
        if user is None:
            return email
        return user.get_username()


class UserProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    email = forms.EmailField()

    class Meta:
        model = UserProfile
        fields = ["phone", "address", "bio", "date_of_birth", "profile_picture"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "bio": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("Another account already uses this email address.")
        return email


class PasswordChangeForm(forms.Form):
    """Validate the current password and apply configured Django password rules."""
    current_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
        label="Current Password"
    )
    new_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
        label="New Password",
        min_length=8
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
        label="Confirm New Password"
    )

    def __init__(self, user=None, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        current = self.cleaned_data.get("current_password")
        if not self.user or not self.user.check_password(current):
            raise forms.ValidationError("Current password is incorrect.")
        return current

    def clean_new_password(self):
        password = self.cleaned_data.get("new_password")
        if password:
            validate_password(password, user=self.user)
        return password

    def clean(self):
        cleaned_data = super().clean()
        new = cleaned_data.get("new_password")
        confirm = cleaned_data.get("confirm_password")
        if new and confirm and new != confirm:
            self.add_error("confirm_password", "New passwords do not match.")
        return cleaned_data
