from django import forms
from academics.models import Student
from schools.models import Campus
from .models import HostelBuilding, HostelRoom, HostelBed, BoardingAllocation


class StyledForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class SchoolStyledForm(StyledForm):
    """Give the model its school before model validation compares it with the selections."""

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned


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


class AllocationForm(SchoolStyledForm):
    class Meta:
        model = BoardingAllocation
        fields = ("campus", "student", "bed", "start_date", "notes")
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
        self.fields["student"].queryset = Student.objects.filter(school=school, is_active=True, is_deleted=False).select_related("user")
        self.fields["bed"].queryset = HostelBed.objects.filter(is_active=True, room__is_active=True, room__building__is_active=True, room__building__school=school).select_related("room__building")


class HostelRollCallForm(SchoolStyledForm):
    class Meta:
        from .models import HostelRollCall
        model = HostelRollCall
        fields = ("campus", "date", "session", "notes")
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)


class HostelLeavePassForm(SchoolStyledForm):
    class Meta:
        from .models import HostelLeavePass
        model = HostelLeavePass
        fields = ("allocation", "expected_return_at", "destination", "reason", "notes")
        widgets = {"expected_return_at": forms.DateTimeInput(attrs={"type": "datetime-local"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        self.fields["allocation"].queryset = BoardingAllocation.objects.filter(school=school, is_active=True).select_related("student__user", "campus")

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("allocation"):
            self.instance.campus = cleaned["allocation"].campus
        return cleaned


class HostelVisitorForm(SchoolStyledForm):
    class Meta:
        from .models import HostelVisitorLog
        model = HostelVisitorLog
        fields = ("campus", "visitor_name", "phone", "identity_reference", "visiting_student", "purpose", "notes")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
        self.fields["visiting_student"].queryset = Student.objects.filter(school=school, is_active=True, is_deleted=False).select_related("user")


class HostelRollCallEntryForm(forms.Form):
    from .models import HostelRollCallEntry
    status = forms.ChoiceField(choices=HostelRollCallEntry.STATUS_CHOICES)
    notes = forms.CharField(required=False, max_length=240, widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional note"}))

class HostelInspectionForm(SchoolStyledForm):
    class Meta:
        from .models import HostelInspection
        model = HostelInspection
        fields = ("campus", "building", "room", "inspection_date", "overall_status", "cleanliness", "safety", "maintenance", "notes", "follow_up_required", "follow_up_due")
        widgets = {"inspection_date": forms.DateInput(attrs={"type": "date"}), "follow_up_due": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        from .models import HostelBuilding, HostelRoom
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
        self.fields["building"].queryset = HostelBuilding.objects.filter(school=school, is_active=True)
        self.fields["room"].queryset = HostelRoom.objects.filter(building__school=school, is_active=True)


class HostelIncidentForm(SchoolStyledForm):
    class Meta:
        from .models import HostelIncident
        model = HostelIncident
        fields = ("campus", "allocation", "category", "severity", "occurred_at", "location", "description", "immediate_action", "restricted")
        widgets = {"occurred_at": forms.DateTimeInput(attrs={"type": "datetime-local"}), "description": forms.Textarea(attrs={"rows": 4}), "immediate_action": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        school = self.school
        from .models import BoardingAllocation
        self.fields["campus"].queryset = Campus.objects.filter(school=school, is_active=True)
        self.fields["allocation"].queryset = BoardingAllocation.objects.filter(school=school, is_active=True).select_related("student__user", "campus")
