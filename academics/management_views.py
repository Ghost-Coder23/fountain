"""Academic management workspace: curriculum, offerings, calendar and progression."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.utils import get_default_school
from schools.models import SchoolUser
from schools.campus_services import get_accessible_campuses
from .progression import progression_error, record_progression, students_owing_fees
from .models import (
    AcademicYear, AcademicCalendarEvent, ClassSection, ClassSubjectOffering,
    ClassLevel, Student, StudentAcademicHistory, Subject, SubjectCombination,
    SubjectCombinationSubject,
)


def _school_for_admin(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    if request.user.is_superuser:
        return school
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None or membership.role not in {"admin", "headmaster"}:
        raise PermissionDenied("Only school administrators can manage academic structure.")
    return school


class ClassSubjectOfferingForm(forms.ModelForm):
    class Meta:
        model = ClassSubjectOffering
        fields = ["class_section", "subject", "academic_year", "combination", "is_compulsory"]

    def __init__(self, *, school, campuses, **kwargs):
        super().__init__(**kwargs)
        self.instance.school = school
        self.fields["class_section"].queryset = ClassSection.objects.filter(school=school, campus__in=campuses).select_related("class_level", "academic_year")
        self.fields["subject"].queryset = Subject.objects.filter(school=school)
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(school=school, campus__in=campuses)
        self.fields["combination"].queryset = SubjectCombination.objects.filter(school=school, is_active=True)
        self.fields["combination"].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("class_section") and cleaned.get("subject") and ClassSubjectOffering.objects.filter(
            class_section=cleaned["class_section"], subject=cleaned["subject"],
            academic_year=cleaned.get("academic_year"),
        ).exclude(pk=self.instance.pk).exists():
            self.add_error("subject", "This class already takes this subject.")
        return cleaned


class SubjectCombinationForm(forms.ModelForm):
    subjects = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = SubjectCombination
        fields = ["name", "code", "education_stage", "description", "subjects", "is_active"]

    def __init__(self, *, school, **kwargs):
        super().__init__(**kwargs)
        self.school = school
        self.instance.school = school
        self.fields["subjects"].queryset = Subject.objects.filter(school=school)
        if self.instance.pk:
            self.fields["subjects"].initial = self.instance.subjects.all()

    def clean_name(self):
        name = self.cleaned_data["name"]
        if SubjectCombination.objects.filter(
            school=self.school, name__iexact=name
        ).exclude(pk=self.instance.pk).exists():
            raise ValidationError("A combination with this name already exists.")
        return name

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.school = self.school
        if commit:
            instance.save()
            SubjectCombinationSubject.objects.filter(combination=instance).delete()
            SubjectCombinationSubject.objects.bulk_create([
                SubjectCombinationSubject(combination=instance, subject=subject)
                for subject in self.cleaned_data["subjects"]
            ])
        return instance


class AcademicCalendarEventForm(forms.ModelForm):
    class Meta:
        model = AcademicCalendarEvent
        fields = ["campus", "academic_year", "title", "event_type", "start_date", "end_date", "description", "all_day"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *, school, campuses, **kwargs):
        super().__init__(**kwargs)
        self.instance.school = school
        self.fields["campus"].queryset = campuses
        self.fields["campus"].required = False
        self.fields["academic_year"].queryset = AcademicYear.objects.filter(school=school, campus__in=campuses)


class StudentPromotionForm(forms.Form):
    source_class = forms.ModelChoiceField(queryset=ClassSection.objects.none(), label="Current class")
    destination_class = forms.ModelChoiceField(queryset=ClassSection.objects.none(), label="Next academic year class")
    students = forms.ModelMultipleChoiceField(queryset=Student.objects.none(), widget=forms.CheckboxSelectMultiple)
    outcome = forms.ChoiceField(choices=[("promoted", "Promoted"), ("repeated", "Repeated")])
    effective_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, *, school, campuses, **kwargs):
        super().__init__(**kwargs)
        self.campuses = campuses
        classes = ClassSection.objects.filter(school=school, campus__in=campuses).select_related("class_level", "academic_year", "campus")
        self.fields["source_class"].queryset = classes
        self.fields["destination_class"].queryset = classes
        source_id = self.data.get("source_class") if self.is_bound else self.initial.get("source_class")
        if source_id:
            self.fields["students"].queryset = Student.objects.filter(
                school=school, current_class_id=source_id, current_class__campus__in=campuses, is_active=True
            ).select_related("user").order_by("user__last_name", "user__first_name")

    def clean(self):
        cleaned = super().clean()
        source = cleaned.get("source_class")
        destination = cleaned.get("destination_class")
        if source and destination:
            error = progression_error(source, destination, cleaned.get("outcome"))
            if error:
                self.add_error("destination_class", error)
        students = cleaned.get("students")
        if source and students:
            if students.exclude(current_class=source).exists():
                self.add_error("students", "Every selected student must still belong to the source class.")
            already_processed = students.filter(
                academic_history__academic_year=source.academic_year
            )
            if already_processed.exists():
                self.add_error(
                    "students",
                    "One or more selected students already have a progression record for this academic year.",
                )
        return cleaned


@login_required
def academic_management_dashboard(request):
    school = _school_for_admin(request)
    campuses = get_accessible_campuses(request.user, school)
    years = AcademicYear.objects.filter(school=school, campus__in=campuses).select_related("campus")
    current_years = years.filter(is_current=True)
    context = {
        "school": school,
        "campuses": campuses,
        "academic_years": years[:8],
        "current_years": current_years,
        "class_levels": ClassLevel.objects.filter(school=school).count(),
        "classes": ClassSection.objects.filter(school=school, campus__in=campuses).count(),
        "subjects": Subject.objects.filter(school=school).count(),
        "offerings": ClassSubjectOffering.objects.filter(school=school, is_active=True).count(),
        "combinations": SubjectCombination.objects.filter(school=school, is_active=True).count(),
        "upcoming_events": AcademicCalendarEvent.objects.filter(
            school=school, start_date__gte=timezone.localdate()
        ).order_by("start_date")[:6],
    }
    return render(request, "academics/management_dashboard.html", context)


@login_required
def class_subject_offerings(request):
    school = _school_for_admin(request)
    campuses = get_accessible_campuses(request.user, school)
    if request.method == "POST":
        form = ClassSubjectOfferingForm(school=school, campuses=campuses, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Subject added to the class curriculum.")
            return redirect("academics:class_subject_offerings")
    else:
        form = ClassSubjectOfferingForm(school=school, campuses=campuses)
    offerings = ClassSubjectOffering.objects.filter(
        school=school, class_section__campus__in=campuses
    ).select_related("class_section__class_level", "class_section__campus", "subject", "academic_year", "combination")
    return render(request, "academics/class_subject_offerings.html", {"form": form, "offerings": offerings})


@login_required
@require_POST
def class_subject_offering_remove(request, pk):
    school = _school_for_admin(request)
    offering = get_object_or_404(
        ClassSubjectOffering, pk=pk, school=school,
        class_section__campus__in=get_accessible_campuses(request.user, school),
    )
    offering.delete()
    messages.success(request, f"{offering.subject.name} removed from the class curriculum.")
    return redirect("academics:class_subject_offerings")


@login_required
@require_POST
def academic_calendar_event_remove(request, pk):
    school = _school_for_admin(request)
    event = get_object_or_404(AcademicCalendarEvent, pk=pk, school=school)
    event.delete()
    messages.success(request, f"{event.title} removed from the calendar.")
    return redirect("academics:academic_calendar")


@login_required
def subject_combinations(request):
    school = _school_for_admin(request)
    if request.method == "POST":
        form = SubjectCombinationForm(school=school, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Subject combination saved.")
            return redirect("academics:subject_combinations")
    else:
        form = SubjectCombinationForm(school=school)
    combinations = SubjectCombination.objects.filter(school=school).prefetch_related("subjects")
    return render(request, "academics/subject_combinations.html", {"form": form, "combinations": combinations})


@login_required
def academic_calendar(request):
    school = _school_for_admin(request)
    campuses = get_accessible_campuses(request.user, school)
    if request.method == "POST":
        form = AcademicCalendarEventForm(school=school, campuses=campuses, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Academic calendar event created.")
            return redirect("academics:academic_calendar")
    else:
        form = AcademicCalendarEventForm(school=school, campuses=campuses)
    events = AcademicCalendarEvent.objects.filter(school=school).filter(
        models.Q(campus__in=campuses) | models.Q(campus__isnull=True)
    ).select_related("campus", "academic_year")
    return render(request, "academics/academic_calendar.html", {"form": form, "events": events})


@login_required
def student_progression(request):
    school = _school_for_admin(request)
    campuses = get_accessible_campuses(request.user, school)
    if request.method == "POST":
        form = StudentPromotionForm(school=school, campuses=campuses, data=request.POST)
        if form.is_valid():
            source = form.cleaned_data["source_class"]
            destination = form.cleaned_data["destination_class"]
            students = list(form.cleaned_data["students"])
            owing = students_owing_fees(school, students) if form.cleaned_data["outcome"] == "promoted" else set()
            students = [student for student in students if student.pk not in owing]
            try:
                record_progression(
                    students=students, source=source, destination=destination,
                    outcome=form.cleaned_data["outcome"], actor=request.user,
                    effective_date=form.cleaned_data.get("effective_date"),
                    notes=form.cleaned_data.get("notes", ""),
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if students:
                    messages.success(request, f"{len(students)} student(s) moved to {destination}. Previous class history has been retained.")
                if owing:
                    messages.warning(request, f"{len(owing)} student(s) were not promoted because they have outstanding fee balances. Resolve their balances or change the fee-clearance policy in Academics settings.")
                return redirect("academics:student_progression")
    else:
        form = StudentPromotionForm(school=school, campuses=campuses, initial={"source_class": request.GET.get("source_class")} if request.GET.get("source_class") else None)
    history = StudentAcademicHistory.objects.filter(
        school=school, class_section__campus__in=campuses
    ).select_related("student__user", "academic_year", "class_section__class_level")[:30]
    return render(request, "academics/student_progression.html", {"form": form, "history": history})


@login_required
def student_academic_history(request, pk):
    school = _school_for_admin(request)
    student = get_object_or_404(Student, pk=pk, school=school)
    history = StudentAcademicHistory.objects.filter(
        student=student, school=school
    ).select_related("academic_year", "class_section__class_level", "class_section__campus")
    return render(request, "academics/student_academic_history.html", {"student": student, "history": history})
