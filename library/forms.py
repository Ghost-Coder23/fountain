from django import forms
from academics.models import Student
from schools.models import Campus
from .models import LibraryBook, LibraryCopy, LibraryLoan, LibraryPolicy, LibraryReservation

class LibraryBookForm(forms.ModelForm):
    class Meta:
        model = LibraryBook
        fields = ("title","authors","isbn","publisher","category","edition","published_year","language","description")
        widgets = {"description":forms.Textarea(attrs={"rows":3})}

class LibraryCopyForm(forms.ModelForm):
    class Meta:
        model = LibraryCopy
        fields = ("campus","accession_number","barcode","shelf_location","condition","acquired_on","unit_cost")
        widgets = {"acquired_on":forms.DateInput(attrs={"type":"date"})}
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school"); campuses=kwargs.pop("campuses")
        super().__init__(*args,**kwargs)
        self.fields["campus"].queryset=campuses

class LibraryLoanForm(forms.ModelForm):
    class Meta:
        model=LibraryLoan
        fields=("copy","student","due_at","notes")
        widgets={"due_at":forms.DateInput(attrs={"type":"date"})}
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school"); campus_ids=kwargs.pop("campus_ids")
        super().__init__(*args,**kwargs)
        self.fields["copy"].queryset=LibraryCopy.objects.filter(school=school,campus_id__in=campus_ids,status="available").select_related("book","campus")
        self.fields["student"].queryset=Student.objects.filter(school=school,is_active=True,is_deleted=False).select_related("user")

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

from .models import LibrarySupplier,LibraryPurchaseOrder,LibraryPurchaseOrderLine
class LibrarySupplierForm(forms.ModelForm):
    class Meta:
        model=LibrarySupplier
        fields=("name","contact_person","email","phone","address","is_active")
class LibraryPurchaseOrderForm(forms.ModelForm):
    class Meta:
        model=LibraryPurchaseOrder
        fields=("campus","supplier","reference","order_date","expected_date","notes")
        widgets={"order_date":forms.DateInput(attrs={"type":"date"}),"expected_date":forms.DateInput(attrs={"type":"date"})}
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school");campuses=kwargs.pop("campuses")
        super().__init__(*args,**kwargs)
        self.fields["campus"].queryset=campuses
        self.fields["supplier"].queryset=LibrarySupplier.objects.filter(school=school,is_active=True)
class LibraryPurchaseOrderLineForm(forms.ModelForm):
    class Meta:
        model=LibraryPurchaseOrderLine
        fields=("book","quantity","unit_cost")
    def __init__(self,*args,**kwargs):
        school=kwargs.pop("school")
        super().__init__(*args,**kwargs)
        self.fields["book"].queryset=LibraryBook.objects.filter(school=school)
