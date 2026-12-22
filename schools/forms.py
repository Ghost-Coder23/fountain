"""Schools forms"""
from django import forms
from django.contrib.auth.models import User
from django.db.models import Q
from .models import School, SchoolUser, SchoolRole


class SchoolRegistrationForm(forms.ModelForm):
    """Form for school self-registration"""
    headmaster_first_name = forms.CharField(max_length=100, label="Headmaster First Name")
    headmaster_last_name = forms.CharField(max_length=100, label="Headmaster Last Name")
    headmaster_email = forms.EmailField(label="Headmaster Email")
    headmaster_password = forms.CharField(widget=forms.PasswordInput, label="Password")
    headmaster_password_confirm = forms.CharField(widget=forms.PasswordInput, label="Confirm Password")

    class Meta:
        model = School
        fields = ['name', 'subdomain']
        widgets = {
            'subdomain': forms.TextInput(attrs={
                'placeholder': 'e.g., greenwood',
                'help_text': 'This will create greenwood.educore.com'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')

    def clean_headmaster_password(self):
        from django.contrib.auth.password_validation import validate_password
        password = self.cleaned_data['headmaster_password']
        validate_password(password)
        return password

    def clean_subdomain(self):
        subdomain = self.cleaned_data['subdomain'].lower()
        if School.objects.filter(subdomain=subdomain).exists():
            raise forms.ValidationError("This subdomain is already taken.")
        if not subdomain.replace('-', '').isalnum():
            raise forms.ValidationError("Subdomain can only contain letters, numbers, and hyphens.")
        return subdomain

    def clean_headmaster_email(self):
        email = self.cleaned_data['headmaster_email']
        # People sign in by email, so it must not match any account's email either.
        if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('headmaster_password')
        password_confirm = cleaned_data.get('headmaster_password_confirm')

        if password and password_confirm and password != password_confirm:
            raise forms.ValidationError("Passwords do not match.")

        return cleaned_data


class SchoolLoginForm(forms.Form):
    """Form for school login"""
    email = forms.EmailField()
    password = forms.CharField(widget=forms.PasswordInput)


class SchoolBrandingForm(forms.ModelForm):
    """Form for customizing school branding and settings"""
    education_types = forms.MultipleChoiceField(
        choices=(("primary", "Primary education"), ("secondary", "Secondary education")),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        help_text="Select one or both education types offered by your school.",
    )

    class Meta:
        model = School
        fields = ['logo', 'logo_dark', 'favicon', 'theme_color', 'secondary_color', 'accent_color', 'motto', 'address', 'phone', 'email', 'website', 'education_types', 'grading_system', 'ca_weight', 'exam_weight']
        widgets = {
            'theme_color': forms.TextInput(attrs={'type': 'color'}),
            'secondary_color': forms.TextInput(attrs={'type': 'color'}),
            'accent_color': forms.TextInput(attrs={'type': 'color'}),
            'ca_weight': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
            'exam_weight': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("logo", "logo_dark", "favicon"):
            self.fields[name].required = False
            self.fields[name].widget.attrs.update({"accept": "image/png,image/jpeg,image/webp,image/x-icon,image/vnd.microsoft.icon"})
        for name in ("theme_color", "secondary_color", "accent_color"):
            self.fields[name].required = False
            self.fields[name].widget.attrs.update({"type": "color"})

    def clean(self):
        cleaned_data = super().clean()
        for name, fallback in (("theme_color", "#4F46E5"), ("secondary_color", "#172B4D"), ("accent_color", "#3978C5")):
            value = (cleaned_data.get(name) or getattr(self.instance, name, "") or fallback).strip()
            cleaned_data[name] = value
            if not __import__("re").fullmatch(r"#[0-9A-Fa-f]{6}", value):
                self.add_error(name, "Enter a valid six-digit hexadecimal colour.")
        for name in ("logo", "logo_dark", "favicon"):
            uploaded = cleaned_data.get(name)
            if uploaded and uploaded.size > 2 * 1024 * 1024:
                self.add_error(name, "Branding images must be 2 MB or smaller.")
        grading_system = cleaned_data.get('grading_system')
        ca_weight = cleaned_data.get('ca_weight')
        exam_weight = cleaned_data.get('exam_weight')
        
        if grading_system == 'custom_weights' and ca_weight is not None and exam_weight is not None:
            total = ca_weight + exam_weight
            if total != 100.0:
                raise forms.ValidationError(f"Total weight must be 100%. Current total: {total}%")
        
        return cleaned_data


class AddSchoolUserForm(forms.Form):
    """Form to add a new user to a school"""
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    email = forms.EmailField()
    role = forms.ChoiceField(choices=SchoolUser.ROLE_CHOICES)

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        # People sign in with their email address, so it must identify one
        # account. An account outside this school is linked, not duplicated.
        matches = list(User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email))[:2])
        if len(matches) > 1:
            raise forms.ValidationError("More than one account already uses this email address.")
        if matches and SchoolUser.objects.filter(user=matches[0], school=self.school).exists():
            raise forms.ValidationError("This person is already a member of this school. Edit the existing account instead.")
        return email


class SchoolUserEditForm(forms.ModelForm):
    """Edit a member and optionally assign a custom permissions profile."""
    custom_role = forms.ModelChoiceField(queryset=SchoolRole.objects.none(), required=False, label="Custom permissions role", empty_label="Use standard role permissions")
    first_name = forms.CharField(max_length=100, label="First Name")
    last_name = forms.CharField(max_length=100, label="Last Name")
    email = forms.EmailField(label="Email")

    class Meta:
        model = SchoolUser
        fields = ['role', 'custom_role', 'is_active']
        widgets = {
            'role': forms.Select(choices=SchoolUser.ROLE_CHOICES),
        }

    def __init__(self, *args, **kwargs):
        self.user_form = None
        school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)
        if school is not None:
            self.fields['custom_role'].queryset = SchoolRole.objects.filter(school=school).filter(Q(is_active=True) | Q(pk=self.instance.custom_role_id))

    def save(self, commit=True):
        school_user = super().save(commit=False)
        if self.user_form:
            user = self.user_form.save(commit=False)
            user.first_name = self.user_form.cleaned_data['first_name']
            user.last_name = self.user_form.cleaned_data['last_name']
            user.email = self.user_form.cleaned_data['email']
            if commit:
                user.save()
        if commit:
            school_user.save()
        return school_user


class ParentRegistrationForm(forms.Form):
    """Form for parent self-registration"""
    student_admission = forms.CharField(max_length=20, label="Student Admission Number")
    parent_first_name = forms.CharField(max_length=100)
    parent_last_name = forms.CharField(max_length=100)
    parent_email = forms.EmailField()
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm Password")

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)

    def clean_student_admission(self):
        admission = self.cleaned_data['student_admission']
        from academics.models import Student
        if not Student.objects.filter(
            school=self.school, admission_number=admission, is_active=True, is_deleted=False
        ).exists():
            raise forms.ValidationError("Student admission number not found in this school.")
        return admission

    def clean_parent_email(self):
        email = self.cleaned_data['parent_email']
        # Check if user already has a membership in THIS school
        if SchoolUser.objects.filter(user__email__iexact=email, school=self.school).exists():
            raise forms.ValidationError("You are already registered with this school. Please login to your dashboard.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('password1')
        p2 = cleaned_data.get('password2')
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError("Passwords do not match.")
        return cleaned_data


class SchoolUserSignatureForm(forms.ModelForm):
    """Form to upload a signature image for SchoolUser"""
    class Meta:
        model = SchoolUser
        fields = ['signature']
