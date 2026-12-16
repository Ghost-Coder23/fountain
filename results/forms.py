"""Results forms"""
from django import forms
from .models import Term, GradeScale, StudentResult, TermSummary, AssessmentComponent


class TermForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ['academic_year', 'term_number', 'name', 'start_date', 'end_date', 'is_current']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, school=None, campuses=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            years = self.fields['academic_year'].queryset.filter(school=school)
            if campuses is not None:
                years = years.filter(campus__in=campuses)
            self.fields['academic_year'].queryset = years

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        academic_year = cleaned_data.get('academic_year')
        term_number = cleaned_data.get('term_number')

        if start_date and end_date and start_date >= end_date:
            raise forms.ValidationError("Start date must be before end date.")
        if academic_year and start_date and start_date < academic_year.start_date:
            raise forms.ValidationError("The term cannot start before its academic year.")
        if academic_year and end_date and end_date > academic_year.end_date:
            raise forms.ValidationError("The term cannot end after its academic year.")

        # Check for term_number uniqueness within the same academic year
        if academic_year and term_number:
            # Exclude the current instance if we're updating
            queryset = Term.objects.filter(
                academic_year=academic_year,
                term_number=term_number
            )
            if self.instance.pk:
                queryset = queryset.exclude(pk=self.instance.pk)
            if queryset.exists():
                raise forms.ValidationError(
                    f"Term {term_number} already exists for this academic year."
                )

        return cleaned_data

    def _post_clean(self):
        # "Current" moves from the old term to this one when the form is saved
        # (see release_current_term), so it must not be rejected here first.
        make_current = self.cleaned_data.get('is_current', False)
        self.cleaned_data['is_current'] = False
        super()._post_clean()
        self.cleaned_data['is_current'] = self.instance.is_current = make_current

    def release_current_term(self):
        """Unset the term this one replaces. Call inside the saving transaction."""
        if self.cleaned_data.get('is_current'):
            Term.objects.filter(
                academic_year=self.cleaned_data['academic_year'], is_current=True
            ).exclude(pk=self.instance.pk).update(is_current=False)


class GradeScaleForm(forms.ModelForm):
    class Meta:
        model = GradeScale
        fields = ['education_stage', 'grade', 'min_score', 'max_score', 'description']
        widgets = {
            'grade': forms.TextInput(attrs={'placeholder': 'e.g. A'}),
            'min_score': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
            'max_score': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
            'description': forms.TextInput(attrs={'placeholder': 'e.g. Excellent'}),
        }

    def __init__(self, *args, **kwargs):
        school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)
        if school:
            # The model compares bands within the school while validating.
            self.instance.school = school
        for field in self.fields.values():
            field.widget.attrs['class'] = (
                'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            )


class AssessmentComponentForm(forms.ModelForm):
    class Meta:
        model = AssessmentComponent
        fields = ['name', 'subject', 'weight', 'order']
        
    def __init__(self, *args, **kwargs):
        school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)
        if school:
            from academics.models import Subject
            self.instance.school = school
            self.fields['subject'].queryset = Subject.objects.filter(school=school)
            self.fields['subject'].required = False
            self.fields['subject'].widget.attrs['class'] = 'form-select'

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('name') and AssessmentComponent.objects.filter(
            school_id=self.instance.school_id, subject=cleaned_data.get('subject'),
            name__iexact=cleaned_data['name'],
        ).exclude(pk=self.instance.pk).exists():
            self.add_error('name', "This component already exists for the selected subject.")
        return cleaned_data


class StudentResultForm(forms.ModelForm):
    class Meta:
        model = StudentResult
        fields = ['continuous_assessment', 'exam_score', 'teacher_comment']
        widgets = {
            'continuous_assessment': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
            'exam_score': forms.NumberInput(attrs={'min': 0, 'max': 100, 'step': 0.5}),
            'teacher_comment': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional comment about student performance'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        ca = cleaned_data.get('continuous_assessment', 0)
        exam = cleaned_data.get('exam_score', 0)

        if ca < 0 or ca > 100:
            raise forms.ValidationError("Continuous Assessment must be between 0 and 100.")
        if exam < 0 or exam > 100:
            raise forms.ValidationError("Exam score must be between 0 and 100.")

        return cleaned_data


class BulkResultEntryForm(forms.Form):
    """Form for entering results for multiple students at once"""
    subject = forms.ModelChoiceField(queryset=None)
    class_section = forms.ModelChoiceField(queryset=None)
    term = forms.ModelChoiceField(queryset=None)

    def __init__(self, school=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if school:
            from academics.models import Subject, ClassSection
            from .models import Term
            self.fields['subject'].queryset = Subject.objects.filter(school=school)
            self.fields['class_section'].queryset = ClassSection.objects.filter(school=school)
            self.fields['term'].queryset = Term.objects.filter(academic_year__school=school)


class TermApprovalForm(forms.Form):
    """Form for headmaster to approve/lock term results"""
    action = forms.ChoiceField(choices=[
        ('approve', 'Approve Results'),
        ('lock', 'Lock Results (Final)'),
    ])
    headmaster_comment = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 4}),
        required=False,
        help_text="Optional comment to appear on all report cards"
    )
