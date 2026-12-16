from django import forms
from academics.models import Student
from schools.models import Campus
from .models import LibraryBook, LibraryCopy, LibraryLoan, LibraryPolicy, LibraryReservation

def _ensure_unique(form,field,message):
    """Report a duplicate next to its field instead of failing when saving."""
    value=(form.cleaned_data.get(field) or "").strip()
    if value and form._meta.model.objects.filter(school=form.instance.school,**{field:value}).exclude(pk=form.instance.pk).exists():
        raise forms.ValidationError(message)
    return value

class LibraryBookForm(forms.ModelForm):
    class Meta:
        model = LibraryBook
        fields = ("title","authors","isbn","publisher","category","edition","published_year","language","description")
        widgets = {"description":forms.Textarea(attrs={"rows":3})}
    def clean_isbn(self): return _ensure_unique(self,"isbn","A book with this ISBN is already in the catalogue.")

class LibraryCopyForm(forms.ModelForm):
    class Meta:
        model = LibraryCopy
        fields = ("campus","accession_number","barcode","shelf_location","condition","acquired_on","unit_cost")
        widgets = {"acquired_on":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d")}
    def __init__(self,*args,**kwargs):
        campuses=kwargs.pop("campuses")
        super().__init__(*args,**kwargs)
        self.fields["campus"].queryset=campuses
    def clean_accession_number(self): return _ensure_unique(self,"accession_number","Another copy already uses this accession number.")
    def clean_barcode(self): return _ensure_unique(self,"barcode","Another copy already uses this barcode.")

class LibraryCopyEditForm(LibraryCopyForm):
    class Meta(LibraryCopyForm.Meta):
        fields = ("accession_number","barcode","shelf_location","condition","status","acquired_on","unit_cost")
    def __init__(self,*args,**kwargs):
        forms.ModelForm.__init__(self,*args,**kwargs)
        if self.instance.status in {"issued","reserved"}:
            # Only returning the book or closing the reservation frees the copy.
            del self.fields["status"]
        else:
            self.fields["status"].choices=[choice for choice in LibraryCopy.STATUS_CHOICES if choice[0] not in {"issued","reserved"}]

class LibraryLoanForm(forms.ModelForm):
    class Meta:
        model=LibraryLoan
        fields=("copy","student","due_at","notes")
        widgets={"due_at":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d"),"notes":forms.Textarea(attrs={"rows":3})}
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school"); campus_ids=kwargs.pop("campus_ids")
        super().__init__(*args,**kwargs)
        self.fields["copy"].queryset=LibraryCopy.objects.filter(school=school,campus_id__in=campus_ids,status="available").select_related("book","campus")
        self.fields["student"].queryset=Student.objects.filter(school=school,is_active=True,is_deleted=False).select_related("user")
    def clean(self):
        cleaned=super().clean()
        # The loan belongs to the campus that owns the physical copy.
        if cleaned.get("copy"): self.instance.campus=cleaned["copy"].campus
        return cleaned

class LibraryPolicyForm(forms.ModelForm):
    class Meta:
        model = LibraryPolicy
        fields = ("loan_period_days", "max_renewals", "renewal_extension_days", "fines_enabled", "fine_per_day")

class LibraryReservationForm(forms.ModelForm):
    class Meta:
        model = LibraryReservation
        fields = ("campus", "book", "student")
    def __init__(self, *args, **kwargs):
        school = kwargs.pop("school")
        campuses = kwargs.pop("campuses")
        super().__init__(*args, **kwargs)
        self.fields["campus"].queryset = campuses
        self.fields["book"].queryset = LibraryBook.objects.filter(school=school)
        self.fields["student"].queryset = Student.objects.filter(school=school,is_active=True,is_deleted=False).select_related("user")
    def clean(self):
        cleaned = super().clean()
        book, student = cleaned.get("book"), cleaned.get("student")
        if book and student:
            if LibraryReservation.objects.filter(book=book, student=student, status__in=("pending", "ready")).exists():
                raise forms.ValidationError("This student already has an active reservation for this book.")
            if LibraryLoan.objects.filter(copy__book=book, student=student, status="issued").exists():
                raise forms.ValidationError("This student already has this book on loan.")
        return cleaned

from .models import LibrarySupplier,LibraryPurchaseOrder,LibraryPurchaseOrderLine
class LibrarySupplierForm(forms.ModelForm):
    class Meta:
        model=LibrarySupplier
        fields=("name","contact_person","email","phone","address","is_active")
        widgets={"address":forms.Textarea(attrs={"rows":3})}
    def clean_name(self): return _ensure_unique(self,"name","A supplier with this name already exists.")
class LibraryPurchaseOrderForm(forms.ModelForm):
    class Meta:
        model=LibraryPurchaseOrder
        fields=("campus","supplier","reference","order_date","expected_date","notes")
        widgets={"order_date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d"),"expected_date":forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d"),"notes":forms.Textarea(attrs={"rows":3})}
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school");campuses=kwargs.pop("campuses")
        super().__init__(*args,**kwargs)
        self.fields["campus"].queryset=campuses
        self.fields["supplier"].queryset=LibrarySupplier.objects.filter(school=school,is_active=True)
    def clean_reference(self): return _ensure_unique(self,"reference","Another purchase order already uses this reference.")
class LibraryPurchaseOrderLineForm(forms.ModelForm):
    class Meta:
        model=LibraryPurchaseOrderLine
        fields=("book","quantity","unit_cost")
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school")
        super().__init__(*args,**kwargs)
        self.fields["book"].queryset=LibraryBook.objects.filter(school=school)
