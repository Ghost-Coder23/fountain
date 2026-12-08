from django import forms
from .models import ReportCardTemplate


class ReportGenerationForm(forms.Form):
    pass


class ReportCardTemplateForm(forms.ModelForm):
    class Meta:
        model = ReportCardTemplate
        exclude = ['school', 'created_at']
        widgets = {
            'accent_color': forms.TextInput(attrs={'type': 'color'}),
            'footer_text': forms.TextInput(attrs={'maxlength': 240}),
        }

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop('school', None)
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if self.school and ReportCardTemplate.objects.filter(
            school=self.school, name__iexact=name
        ).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A report layout with this name already exists.")
        return name
