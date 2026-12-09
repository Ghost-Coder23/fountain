from django import forms
from academics.models import Student
from .models import MenuItem,MealSale

class MenuItemForm(forms.ModelForm):
 class Meta:
  model=MenuItem
  fields=("campus","name","category","description","price","is_available")
  widgets={"description":forms.Textarea(attrs={"rows":2})}
 def __init__(self,*args,**kwargs):
  campuses=kwargs.pop("campuses")
  super().__init__(*args,**kwargs)
  self.fields["campus"].queryset=campuses

class MealSaleForm(forms.ModelForm):
 class Meta:
  model=MealSale
  fields=("campus","menu_item","student","quantity","payment_method","notes")
 def __init__(self,*args,**kwargs):
  school=kwargs.pop("school");campuses=kwargs.pop("campuses")
  super().__init__(*args,**kwargs)
  self.fields["campus"].queryset=campuses
  self.fields["menu_item"].queryset=MenuItem.objects.filter(school=school,is_available=True,campus__in=campuses)
  self.fields["student"].queryset=Student.objects.filter(school=school,is_active=True,is_deleted=False).select_related("user")
