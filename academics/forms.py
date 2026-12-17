"""Academics forms"""
from django import forms
from django.core.exceptions import ValidationError
from .models import (
    AcademicYear, ClassLevel, Subject, ClassSection, 
    Student, TeacherSubjectAssignment, AdmissionApplication
)
from schools.models import Campus, SchoolUser


class AcademicYearForm(forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ['campus', 'education_stage', 'name', 'start_date', 'end_date', 'is_current']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, school=None, campuses=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            self.fields['campus'].queryset = campuses if campuses is not None else Campus.objects.filter(school=school, is_active=True)
        if self.instance.pk and (
            self.instance.sections.exists() or self.instance.terms.exists()
        ):
            self.fields['campus'].disabled = True

    def _get_validation_exclusions(self):
        # "Current" moves from the old year to this one when the form is saved
        # (see release_current_year), so the one-current-year constraint must
        # not reject the form first. It is the only constraint on this field,
        # and save() still checks it once the old year has been released.
        return super()._get_validation_exclusions() | {'education_stage'}

    def release_current_year(self):
        """Unset the year this one replaces. Call inside the saving transaction."""
        if self.cleaned_data.get('is_current'):
            AcademicYear.objects.filter(
                campus=self.cleaned_data['campus'],
                education_stage=self.cleaned_data['education_stage'],
                is_current=True,
            ).exclude(pk=self.instance.pk).update(is_current=False)


class ClassLevelForm(forms.ModelForm):
    class Meta:
        model = ClassLevel
        fields = ['name', 'education_stage', 'order']

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('name') and ClassLevel.objects.filter(
            school_id=self.instance.school_id, name__iexact=cleaned['name'],
            education_stage=cleaned.get('education_stage'),
        ).exclude(pk=self.instance.pk).exists():
            self.add_error('name', "A class level with this name already exists.")
        return cleaned


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'code', 'description']

    def clean(self):
        cleaned = super().clean()
        others = Subject.objects.filter(school_id=self.instance.school_id).exclude(pk=self.instance.pk)
        if cleaned.get('name') and others.filter(name__iexact=cleaned['name']).exists():
            self.add_error('name', "A subject with this name already exists.")
        if cleaned.get('code') and others.filter(code__iexact=cleaned['code']).exists():
            self.add_error('code', "Another subject already uses this code.")
        return cleaned


class ClassSectionForm(forms.ModelForm):
    class Meta:
        model = ClassSection
        fields = ['campus', 'class_level', 'section_name', 'class_teacher', 'academic_year']

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            self.fields['campus'].queryset = Campus.objects.filter(school=school, is_active=True)
            self.fields['class_teacher'].queryset = SchoolUser.objects.filter(
                school=school, role='teacher', is_active=True
            )
            self.fields['class_level'].queryset = ClassLevel.objects.filter(school=school)
            campus_id = self.data.get('campus') if self.is_bound else getattr(self.instance, 'campus_id', None)
            years = AcademicYear.objects.filter(school=school)
            if campus_id:
                years = years.filter(campus_id=campus_id)
            self.fields['academic_year'].queryset = years

    def clean(self):
        cleaned = super().clean()
        campus = cleaned.get('campus')
        level = cleaned.get('class_level')
        year = cleaned.get('academic_year')
        teacher = cleaned.get('class_teacher')
        if level and campus and level.school_id != campus.school_id:
            self.add_error('class_level', "The class level belongs to another school.")
        if year and campus and year.school_id != campus.school_id:
            self.add_error('academic_year', "The academic year belongs to another school.")
        elif year and campus and year.campus_id != campus.pk:
            self.add_error('academic_year', "Choose an academic year belonging to this campus.")
        elif year and level and level.education_stage != "other" and year.education_stage != "other" and level.education_stage != year.education_stage:
            self.add_error('academic_year', "Choose an academic year for the selected education stage.")
        if teacher and campus and teacher.school_id != campus.school_id:
            self.add_error('class_teacher', "The teacher belongs to another school.")
        return cleaned


class StudentForm(forms.ModelForm):
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    email = forms.EmailField(required=False, label='Email (Optional)')

    class Meta:
        model = Student
        fields = [
            'date_of_birth', 'gender', 'address', 'phone',
            'current_class', 'parent_name', 'parent_phone', 'parent_email', 'photo'
        ]
        labels = {
            'parent_name': 'Parent/Guardian Name (Optional)',
            'parent_phone': 'Parent/Guardian Phone (Optional)',
            'parent_email': 'Parent/Guardian Email (Optional)',
            'date_of_birth': 'Date of Birth (Optional)'
        }
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'address': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, school=None, campuses=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make parent/guardian fields optional
        self.fields['parent_name'].required = False
        self.fields['parent_phone'].required = False
        self.fields['parent_email'].required = False
        self.fields['date_of_birth'].required = False
        if school:
            class_sections = ClassSection.objects.filter(
                school=school, campus__is_active=True
            )
            if campuses is not None:
                class_sections = class_sections.filter(campus__in=campuses)
            self.fields['current_class'].queryset = class_sections.select_related(
                'class_level', 'academic_year', 'campus'
            )
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault('class', 'form-select')
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs.setdefault('class', 'form-control')
            elif isinstance(field.widget, forms.ClearableFileInput):
                field.widget.attrs.setdefault('class', 'form-control')
            else:
                field.widget.attrs.setdefault('class', 'form-control')

    def clean_current_class(self):
        class_section = self.cleaned_data.get('current_class')
        if not class_section:
            return class_section
        if self.instance and self.instance.pk:
            current = self.instance.campus_enrollments.filter(is_current=True).first()
            if current and current.campus_id != class_section.campus_id:
                raise ValidationError(
                    "A student's campus cannot be changed by editing their class. Use the campus transfer action."
                )
        return class_section


class AdmissionApplicationForm(forms.ModelForm):
    class Meta:
        model = AdmissionApplication
        fields = [
            "campus", "academic_year", "class_level",
            "first_name", "last_name", "date_of_birth", "gender",
            "address", "phone", "email", "guardian_name",
            "guardian_phone", "guardian_email", "previous_school",
        ]
        widgets = {
            "date_of_birth": forms.DateInput(attrs={"type": "date"}),
            "address": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *, school, campuses=None, **kwargs):
        super().__init__(**kwargs)
        self.school = school
        self.fields["campus"].queryset = (
            campuses if campuses is not None
            else Campus.objects.filter(school=school, is_active=True)
        )
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(school=school)
        self.fields["class_level"].queryset = ClassLevel.objects.filter(school=school)
        campus_id = self.data.get("campus") if self.is_bound else getattr(self.instance, "campus_id", None)
        if campus_id:
            self.fields["academic_year"].queryset = self.fields["academic_year"].queryset.filter(
                campus_id=campus_id
            )
        self.fields["class_level"].required = False
        self.fields["date_of_birth"].required = False
        self.fields["phone"].required = False
        self.fields["email"].required = False
        self.fields["guardian_email"].required = False
        self.fields["previous_school"].required = False
        for field in self.fields.values():
            if isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault("class", "form-select")
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs.setdefault("class", "form-control")
            else:
                field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        campus = cleaned.get("campus")
        year = cleaned.get("academic_year")
        level = cleaned.get("class_level")
        if campus and campus.school_id != self.school.pk:
            self.add_error("campus", "Choose a campus belonging to this school.")
        if year and campus and year.campus_id != campus.pk:
            self.add_error("academic_year", "Choose an academic year for the selected campus.")
        if level and year and level.education_stage != "other" and year.education_stage != "other" and level.education_stage != year.education_stage:
            self.add_error("class_level", "Choose a class level matching the academic year's education stage.")
        return cleaned


class StudentCampusTransferForm(forms.Form):
    campus = forms.ModelChoiceField(queryset=Campus.objects.none(), label="Destination campus")
    destination_class = forms.ModelChoiceField(
        queryset=ClassSection.objects.none(), required=False, label="New class"
    )
    transfer_date = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}),
        help_text="Defaults to today if left blank.",
    )
    reason = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Record the reason for the transfer.",
    )

    def __init__(self, *, school, student, **kwargs):
        super().__init__(**kwargs)
        self.school = school
        self.fields["destination_class"].required = bool(student.current_class_id)
        current = student.campus_enrollments.filter(is_current=True).first()
        campuses = Campus.objects.filter(school=school, is_active=True)
        if current:
            campuses = campuses.exclude(pk=current.campus_id)
        self.fields["campus"].queryset = campuses
        self.fields["destination_class"].queryset = ClassSection.objects.filter(
            school=school, campus__is_active=True
        ).select_related("campus", "class_level", "academic_year")
        for field in self.fields.values():
            if isinstance(field.widget, (forms.Select, forms.DateInput)):
                field.widget.attrs.update({"class": "form-select" if isinstance(field.widget, forms.Select) else "form-control"})
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs.update({"class": "form-control"})

    def clean(self):
        cleaned = super().clean()
        campus = cleaned.get("campus")
        destination_class = cleaned.get("destination_class")
        if destination_class and campus and destination_class.campus_id != campus.pk:
            self.add_error("destination_class", "The selected class must belong to the destination campus.")
        return cleaned


class TeacherForm(forms.ModelForm):
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20, required=False)
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), required=False)

    class Meta:
        model = SchoolUser
        fields = []

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')
        # Teaching assignments of an existing teacher are edited one by one
        # under Teacher assignments, where a class keeps its own subjects.
        if school and self.instance._state.adding:
            self.fields['subjects'] = forms.ModelMultipleChoiceField(
                queryset=Subject.objects.filter(school=school),
                widget=forms.CheckboxSelectMultiple,
                required=False
            )
            self.fields['classes'] = forms.ModelMultipleChoiceField(
                queryset=ClassSection.objects.filter(
                    school=school
                ).select_related('class_level', 'academic_year'),
                widget=forms.CheckboxSelectMultiple,
                required=False
            )

    def save_profile(self, user):
        """Keep the contact details entered with the teacher's account."""
        user.profile.phone = self.cleaned_data.get('phone', '')
        user.profile.address = self.cleaned_data.get('address', '')
        user.profile.save(update_fields=['phone', 'address', 'updated_at'])


class TeacherAssignmentForm(forms.ModelForm):
    class Meta:
        model = TeacherSubjectAssignment
        fields = ['teacher', 'subject', 'class_section', 'academic_year']

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            self.fields['teacher'].queryset = SchoolUser.objects.filter(
                school=school, role='teacher', is_active=True
            )
            self.fields['subject'].queryset = Subject.objects.filter(school=school)
            self.fields['class_section'].queryset = ClassSection.objects.filter(school=school)
            class_id = self.data.get('class_section') if self.is_bound else getattr(self.instance, 'class_section_id', None)
            if class_id:
                class_section = ClassSection.objects.filter(pk=class_id, school=school).first()
                self.fields['academic_year'].queryset = AcademicYear.objects.filter(
                    school=school, campus_id=class_section.campus_id
                ) if class_section else AcademicYear.objects.none()
            else:
                self.fields['academic_year'].queryset = AcademicYear.objects.filter(school=school)



class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Validate each uploaded file independently."""

    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        if len(files) > 10:
            raise ValidationError("Upload no more than 10 supporting documents per application.")
        cleaned = []
        for uploaded in files:
            item = super().clean(uploaded, initial)
            if item.size > 5 * 1024 * 1024:
                raise ValidationError(f"{item.name} is larger than the 5 MB limit.")
            extension = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else ""
            if extension not in {"pdf", "jpg", "jpeg", "png"}:
                raise ValidationError(f"{item.name}: upload a PDF, JPG or PNG file.")
            cleaned.append(item)
        return cleaned


class PublicAdmissionApplicationForm(AdmissionApplicationForm):
    documents = MultipleFileField(
        required=False,
        help_text="Optional: upload birth certificate, previous school report or other supporting documents. PDF, JPG or PNG; max 5 MB each.",
    )

    class Meta(AdmissionApplicationForm.Meta):
        fields = AdmissionApplicationForm.Meta.fields

    def __init__(self, *, school, **kwargs):
        super().__init__(school=school, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(
            school=school, is_active=True
        ).order_by("name")
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(
            school=school, campus__is_active=True
        ).order_by("-start_date")
        self.fields["class_level"].queryset = ClassLevel.objects.filter(
            school=school
        ).order_by("order", "name")
        self.fields["documents"].widget.attrs.update({
            "class": "form-control",
            "accept": ".pdf,.jpg,.jpeg,.png",
            "multiple": True,
        })
