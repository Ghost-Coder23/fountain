from django import forms
from academics.models import Student
from schools.models import Campus
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation


class StyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class BuildingForm(StyledForm):
    class Meta:
        model = HostelBuilding
        fields = ("campus", "name", "code", "gender_policy", "description", "is_active")


class RoomForm(StyledForm):
    class Meta:
        model = HostelRoom
        fields = ("building", "name", "room_type", "floor", "capacity", "notes", "is_active")


class BedForm(StyledForm):
    class Meta:
        model = HostelBed
        fields = ("room", "bed_number", "notes", "is_active")


class AllocationForm(StyledForm):
    class Meta:
        model = BoardingAllocation
        fields = ("campus", "student", "bed", "start_date", "notes")
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
        self.fields["student"].queryset = Student.objects.filter(school=school, is_active=True, is_deleted=False).select_related("user")
        self.fields["bed"].queryset = HostelBed.objects.filter(is_active=True, room__is_active=True, room__building__is_active=True, room__building__school=school).select_related("room__building")
