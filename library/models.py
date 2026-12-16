from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone
from academics.models import Student
from schools.models import Campus, School

class LibraryBook(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="library_books")
    title = models.CharField(max_length=240)
    authors = models.CharField(max_length=240, blank=True)
    isbn = models.CharField(max_length=24, blank=True)
    publisher = models.CharField(max_length=160, blank=True)
    category = models.CharField(max_length=100, blank=True)
    edition = models.CharField(max_length=60, blank=True)
    published_year = models.PositiveSmallIntegerField(null=True, blank=True)
    language = models.CharField(max_length=60, blank=True, default="English")
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ("title", "authors")
        constraints = [models.UniqueConstraint(fields=("school","isbn"), condition=~Q(isbn=""), name="unique_library_isbn_per_school")]
    def __str__(self): return self.title

class LibraryCopy(models.Model):
    CONDITION_CHOICES = [("new","New"),("good","Good"),("fair","Fair"),("damaged","Damaged")]
    STATUS_CHOICES = [("available","Available"),("reserved","Reserved for collection"),("issued","On loan"),("lost","Lost"),("damaged","Damaged"),("withdrawn","Withdrawn")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="library_copies")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="library_copies")
    book = models.ForeignKey(LibraryBook, on_delete=models.PROTECT, related_name="copies")
    accession_number = models.CharField(max_length=50)
    barcode = models.CharField(max_length=80, blank=True)
    shelf_location = models.CharField(max_length=100, blank=True)
    condition = models.CharField(max_length=12, choices=CONDITION_CHOICES, default="good")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="available")
    acquired_on = models.DateField(null=True, blank=True)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ("book__title","accession_number")
        constraints = [
            models.UniqueConstraint(fields=("school","accession_number"), name="unique_library_accession_per_school"),
            models.UniqueConstraint(fields=("school","barcode"), condition=~Q(barcode=""), name="unique_library_barcode_per_school"),
        ]
    def clean(self):
        if self.book_id and self.book.school_id != self.school_id: raise ValidationError({"book":"Book must belong to this school."})
        if self.campus_id and self.campus.school_id != self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.unit_cost is not None and self.unit_cost < 0: raise ValidationError({"unit_cost":"Cost cannot be negative."})
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)
    def __str__(self): return f"{self.book.title} · {self.accession_number}"

class LibraryLoan(models.Model):
    STATUS_CHOICES = [("issued","On loan"),("returned","Returned"),("lost","Lost")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="library_loans")
    campus = models.ForeignKey(Campus, on_delete=models.PROTECT, related_name="library_loans")
    copy = models.ForeignKey(LibraryCopy, on_delete=models.PROTECT, related_name="loans")
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="library_loans")
    issued_at = models.DateTimeField(default=timezone.now)
    due_at = models.DateField()
    returned_at = models.DateTimeField(null=True, blank=True)
    renewal_count = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="issued")
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="issued_library_loans")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="received_library_loans")
    notes = models.TextField(blank=True)
    class Meta:
        ordering = ("-issued_at",)
        constraints = [models.UniqueConstraint(fields=("copy",), condition=Q(status="issued"), name="one_active_loan_per_library_copy")]
    def clean(self):
        if self.copy_id and (self.copy.school_id != self.school_id or self.copy.campus_id != self.campus_id): raise ValidationError({"copy":"Copy must belong to this school and campus."})
        if self.student_id and self.student.school_id != self.school_id: raise ValidationError({"student":"Student must belong to this school."})
        if self._state.adding and self.student_id and self.student.current_class_id and self.student.current_class.campus_id != self.campus_id: raise ValidationError({"student":"Loan campus must match the student's current campus."})
        if self.student_id and not self.student.is_active and self.status == "issued": raise ValidationError({"student":"Inactive students cannot receive an active library loan."})
        if self.due_at and self.issued_at and self.due_at < timezone.localdate(self.issued_at): raise ValidationError({"due_at":"Due date cannot be before issue date."})
        if self.status == "returned" and not self.returned_at: raise ValidationError({"returned_at":"Returned loans need a return timestamp."})
        if self.status == "issued" and self.returned_at: raise ValidationError({"returned_at":"Active loans cannot have a return timestamp."})
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)
    @property
    def is_overdue(self): return self.status == "issued" and self.due_at < timezone.localdate()
    @property
    def overdue_days(self):
        """Days late so far, or on the day the book came back."""
        until = timezone.localdate(self.returned_at) if self.returned_at else timezone.localdate()
        return max((until - self.due_at).days, 0)
    @property
    def estimated_fine(self):
        policy = getattr(self.school, "library_policy", None)
        if not policy or not policy.fines_enabled: return 0
        return self.overdue_days * policy.fine_per_day

class LibraryPolicy(models.Model):
    school = models.OneToOneField(School,on_delete=models.CASCADE,related_name="library_policy")
    loan_period_days = models.PositiveSmallIntegerField(default=14)
    max_renewals = models.PositiveSmallIntegerField(default=1)
    renewal_extension_days = models.PositiveSmallIntegerField(default=7)
    fines_enabled = models.BooleanField(default=False)
    fine_per_day = models.DecimalField(max_digits=8,decimal_places=2,default=0)
    updated_at = models.DateTimeField(auto_now=True)
    def clean(self):
        if self.loan_period_days<1: raise ValidationError({"loan_period_days":"Loan period must be at least one day."})
        if self.renewal_extension_days<1: raise ValidationError({"renewal_extension_days":"Renewal extension must be at least one day."})
        if self.fine_per_day<0: raise ValidationError({"fine_per_day":"Fine cannot be negative."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class LibraryReservation(models.Model):
    STATUS_CHOICES=[("pending","Waiting"),("ready","Ready for collection"),("fulfilled","Collected"),("cancelled","Cancelled"),("expired","Expired")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="library_reservations")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="library_reservations")
    book=models.ForeignKey(LibraryBook,on_delete=models.PROTECT,related_name="reservations")
    student=models.ForeignKey(Student,on_delete=models.PROTECT,related_name="library_reservations")
    copy=models.ForeignKey(LibraryCopy,null=True,blank=True,on_delete=models.PROTECT,related_name="reservations")
    requested_at=models.DateTimeField(auto_now_add=True)
    ready_at=models.DateTimeField(null=True,blank=True)
    expires_at=models.DateTimeField(null=True,blank=True)
    fulfilled_at=models.DateTimeField(null=True,blank=True)
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="pending")
    class Meta:
        ordering=("requested_at",)
        constraints=[models.UniqueConstraint(fields=("student","book"),condition=Q(status__in=("pending","ready")),name="one_active_library_reservation_per_student_book")]
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.book_id and self.book.school_id!=self.school_id: raise ValidationError({"book":"Book must belong to this school."})
        if self.student_id and self.student.school_id!=self.school_id: raise ValidationError({"student":"Student must belong to this school."})
        if self._state.adding and self.student_id and self.student.current_class_id and self.student.current_class.campus_id!=self.campus_id: raise ValidationError({"student":"Reservation campus must match the student current campus."})
        if self.copy_id and (self.copy.school_id!=self.school_id or self.copy.campus_id!=self.campus_id or self.copy.book_id!=self.book_id): raise ValidationError({"copy":"Reserved copy must match the book, school and campus."})
        if self.status in {"ready","fulfilled"} and not self.copy_id: raise ValidationError({"copy":"A ready or fulfilled reservation must reference a physical copy."})
        if self.status=="fulfilled" and not self.fulfilled_at: raise ValidationError({"fulfilled_at":"Collected reservations need a collection timestamp."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)

class LibrarySupplier(models.Model):
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="library_suppliers")
    name=models.CharField(max_length=180)
    contact_person=models.CharField(max_length=120,blank=True)
    email=models.EmailField(blank=True)
    phone=models.CharField(max_length=40,blank=True)
    address=models.TextField(blank=True)
    is_active=models.BooleanField(default=True)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("name",)
        constraints=[models.UniqueConstraint(fields=("school","name"),name="unique_library_supplier_per_school")]
    def __str__(self): return self.name

class LibraryPurchaseOrder(models.Model):
    STATUS_CHOICES=[("draft","Draft"),("ordered","Ordered"),("partial","Partially received"),("received","Received"),("cancelled","Cancelled")]
    school=models.ForeignKey(School,on_delete=models.CASCADE,related_name="library_purchase_orders")
    campus=models.ForeignKey(Campus,on_delete=models.PROTECT,related_name="library_purchase_orders")
    supplier=models.ForeignKey(LibrarySupplier,on_delete=models.PROTECT,related_name="purchase_orders")
    reference=models.CharField(max_length=40)
    order_date=models.DateField(default=timezone.localdate)
    expected_date=models.DateField(null=True,blank=True)
    status=models.CharField(max_length=12,choices=STATUS_CHOICES,default="draft")
    notes=models.TextField(blank=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=("-order_date","-id")
        constraints=[models.UniqueConstraint(fields=("school","reference"),name="unique_library_po_reference_per_school")]
    def clean(self):
        if self.campus_id and self.campus.school_id!=self.school_id: raise ValidationError({"campus":"Campus must belong to this school."})
        if self.supplier_id and self.supplier.school_id!=self.school_id: raise ValidationError({"supplier":"Supplier must belong to this school."})
        if self.expected_date and self.order_date and self.expected_date<self.order_date: raise ValidationError({"expected_date":"Expected date cannot be before order date."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
    @property
    def total_cost(self): return sum((line.quantity*line.unit_cost for line in self.lines.all()),start=0)

class LibraryPurchaseOrderLine(models.Model):
    purchase_order=models.ForeignKey(LibraryPurchaseOrder,on_delete=models.CASCADE,related_name="lines")
    book=models.ForeignKey(LibraryBook,on_delete=models.PROTECT,related_name="purchase_order_lines")
    quantity=models.PositiveIntegerField()
    received_quantity=models.PositiveIntegerField(default=0)
    unit_cost=models.DecimalField(max_digits=12,decimal_places=2)
    class Meta: ordering=("id",)
    @property
    def remaining_quantity(self): return max(self.quantity-self.received_quantity,0)
    def clean(self):
        if self.purchase_order_id and self.book_id and self.book.school_id!=self.purchase_order.school_id: raise ValidationError({"book":"Book must belong to this school."})
        if self.quantity is not None and self.quantity<1: raise ValidationError({"quantity":"Order at least one copy."})
        if self.quantity is not None and self.received_quantity>self.quantity: raise ValidationError({"received_quantity":"Received quantity cannot exceed ordered quantity."})
        if self.unit_cost is not None and self.unit_cost<0: raise ValidationError({"unit_cost":"Unit cost cannot be negative."})
    def save(self,*args,**kwargs): self.full_clean(); return super().save(*args,**kwargs)
