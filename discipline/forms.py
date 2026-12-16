from django import forms
from academics.models import Student
from schools.models import Campus
from .models import DisciplineCase,DisciplineIntervention

class DisciplineCaseForm(forms.ModelForm):
 class Meta:
  model=DisciplineCase
  fields=("campus","student","incident_date","category","severity","description","immediate_action")
  widgets={"incident_date":forms.DateInput(attrs={"type":"date"}),"description":forms.Textarea(attrs={"rows":4}),"immediate_action":forms.Textarea(attrs={"rows":3})}
 def __init__(self,*args,**kwargs):
  school=self.school=kwargs.pop("school");campuses=kwargs.pop("campuses")
  super().__init__(*args,**kwargs)
  self.fields["campus"].queryset=campuses
  self.fields["student"].queryset=Student.objects.filter(school=school,is_active=True,is_deleted=False).select_related("user","current_class")
 def clean(self):
  cleaned=super().clean()
  # The model compares the campus and student with the case's school.
  self.instance.school=self.school
  return cleaned

class InterventionForm(forms.ModelForm):
 class Meta:
  model=DisciplineIntervention
  fields=("action_type","notes","assigned_to","due_date")
  widgets={"due_date":forms.DateInput(attrs={"type":"date"}),"notes":forms.Textarea(attrs={"rows":2})}
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  for field in self.fields.values():field.widget.attrs.setdefault("class","form-select" if isinstance(field.widget,forms.Select) else "form-control")
