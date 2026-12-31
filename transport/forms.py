from django import forms
from django.contrib.auth import get_user_model
from academics.models import Student
from schools.models import Campus
from .models import TransportDriver, TransportVehicle, TransportRoute, RouteStop, StudentTransportAllocation, VehicleMaintenance, TransportIncident, TransportFeeSchedule


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class DriverForm(StyledModelForm):
    class Meta:
        model = TransportDriver
        fields = ("campus", "name", "user", "phone", "licence_number", "licence_expiry", "is_active", "notes")
        widgets = {"licence_expiry": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].required = False
        self.fields["user"].queryset = get_user_model().objects.filter(is_active=True).order_by("username")


class VehicleForm(StyledModelForm):
    class Meta:
        model = TransportVehicle
        fields = ("campus", "registration_number", "make_model", "capacity", "status", "insurance_expiry", "licence_expiry", "notes")
        widgets = {"insurance_expiry": forms.DateInput(attrs={"type": "date"}), "licence_expiry": forms.DateInput(attrs={"type": "date"})}


class RouteForm(StyledModelForm):
    class Meta:
        model = TransportRoute
        fields = ("campus", "name", "code", "description", "vehicle", "driver", "departure_time", "return_time", "is_active")
        widgets = {"departure_time": forms.TimeInput(attrs={"type": "time"}), "return_time": forms.TimeInput(attrs={"type": "time"})}

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(school=self.school, is_active=True)
        self.fields["vehicle"].queryset = TransportVehicle.objects.filter(school=self.school)
        self.fields["driver"].queryset = TransportDriver.objects.filter(school=self.school, is_active=True)

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned


class RouteStopForm(StyledModelForm):
    class Meta:
        model = RouteStop
        fields = ("name", "sequence", "pickup_time", "dropoff_time", "latitude", "longitude")
        widgets = {"pickup_time": forms.TimeInput(attrs={"type": "time"}), "dropoff_time": forms.TimeInput(attrs={"type": "time"}), "latitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "-17.8252"}), "longitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "31.0335"})}


class AllocationForm(StyledModelForm):
    class Meta:
        model = StudentTransportAllocation
        fields = ("campus", "student", "route", "pickup_stop", "dropoff_stop", "start_date", "end_date", "notes")
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}), "end_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(school=self.school, is_active=True)
        self.fields["student"].queryset = Student.objects.filter(school=self.school, is_active=True, is_deleted=False).select_related("user")
        self.fields["route"].queryset = TransportRoute.objects.filter(school=self.school, is_active=True).select_related("campus")
        self.fields["pickup_stop"].queryset = RouteStop.objects.filter(route__school=self.school)
        self.fields["dropoff_stop"].queryset = RouteStop.objects.filter(route__school=self.school)

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned


class TransportRunForm(StyledModelForm):
    class Meta:
        from .models import TransportRun
        model = TransportRun
        fields = ("route", "service_date", "direction", "notes")
        widgets = {"service_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["route"].queryset = TransportRoute.objects.filter(school=self.school, is_active=True).select_related("campus")

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        if cleaned.get("route"):
            self.instance.campus = cleaned["route"].campus
        return cleaned


class RunAttendanceForm(forms.Form):
    from .models import TransportRunAttendance
    status = forms.ChoiceField(choices=TransportRunAttendance.STATUS_CHOICES, initial="pending")
    notes = forms.CharField(required=False, max_length=240, widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional note"}))

class VehicleMaintenanceForm(StyledModelForm):
    class Meta:
        model = VehicleMaintenance
        fields = ("campus", "vehicle", "service_type", "description", "vendor", "scheduled_date", "odometer", "cost", "notes")
        widgets = {"scheduled_date": forms.DateInput(attrs={"type": "date"})}
    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(school=self.school, is_active=True)
        self.fields["vehicle"].queryset = TransportVehicle.objects.filter(school=self.school)

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned


class TransportIncidentForm(StyledModelForm):
    occurred_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = TransportIncident
        fields = ("campus", "route", "run", "allocation", "category", "severity", "occurred_at", "location", "description", "immediate_action")
        widgets = {"occurred_at": forms.DateTimeInput(attrs={"type": "datetime-local"}), "description": forms.Textarea(attrs={"rows": 4}), "immediate_action": forms.Textarea(attrs={"rows": 3})}
    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = Campus.objects.filter(school=self.school, is_active=True)
        self.fields["route"].queryset = TransportRoute.objects.filter(school=self.school)
        from .models import TransportRun
        self.fields["run"].queryset = TransportRun.objects.filter(school=self.school)
        self.fields["allocation"].queryset = StudentTransportAllocation.objects.filter(school=self.school).select_related("student__user", "route")

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned



class TransportFeeScheduleForm(StyledModelForm):
    class Meta:
        model = TransportFeeSchedule
        fields = (
            "route", "amount", "currency", "effective_from", "effective_to",
            "due_day", "prorate_partial_months", "is_active",
        )
        widgets = {
            "effective_from": forms.DateInput(attrs={"type": "date"}),
            "effective_to": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        self.school = kwargs.pop("school")
        super().__init__(*args, **kwargs)
        self.fields["route"].queryset = TransportRoute.objects.filter(
            school=self.school, is_active=True
        ).select_related("campus")

    def clean(self):
        cleaned = super().clean()
        self.instance.school = self.school
        return cleaned
