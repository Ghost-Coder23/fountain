from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404, JsonResponse
from django.utils import timezone
from datetime import timedelta
from django.views.decorators.http import require_POST
from academics.models import Student
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus, CampusUserAssignment, SchoolUser
from .forms import LibraryBookForm, LibraryCopyEditForm, LibraryCopyForm, LibraryLoanForm, LibraryPolicyForm, LibraryReservationForm
from .models import LibraryBook, LibraryCopy, LibraryLoan, LibraryPolicy, LibraryReservation

def _scope(request):
    school=get_default_school()
    if not school or not user_can_access_module(user=request.user,school=school,module_key="library"):
        raise PermissionDenied("Library is not active for this school or your role cannot access it.")
    membership=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    campuses=Campus.objects.filter(school=school,is_active=True)
    if not request.user.is_superuser:
        if membership is None: raise PermissionDenied("You are not a member of this school.")
        if membership.role not in {"admin","headmaster"}:
            ids=CampusUserAssignment.objects.filter(school_user=membership,is_active=True).values_list("campus_id",flat=True)
            campuses=campuses.filter(pk__in=ids)
    return school,campuses

def _member(request,school):
    return SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()

def _staff_scope(request):
    """Scope for circulation and catalogue work, which is never open to students or parents."""
    school,campuses=_scope(request)
    member=_member(request,school)
    if member and member.role in {"student","parent"}:
        raise PermissionDenied("Only library staff can do this.")
    return school,campuses

def _add_errors(form,exc):
    """Show model errors on the form even when the field is not part of it."""
    by_field=exc.message_dict if hasattr(exc,"error_dict") else {None:exc.messages}
    for field,errors in by_field.items():
        form.add_error(field if field in form.fields else None,errors)

def _release_copy(copy):
    """Put a copy back into use: hold it for the next waiting student, else shelve it."""
    if copy.condition=="damaged":
        copy.status="damaged"; copy.save()
        return None
    reservation=LibraryReservation.objects.select_for_update().filter(
        school=copy.school_id,campus=copy.campus_id,book=copy.book_id,status="pending",
        student__is_active=True,student__is_deleted=False,
    ).order_by("requested_at").first()
    if reservation:
        reservation.copy=copy; reservation.status="ready"
        reservation.ready_at=timezone.now(); reservation.expires_at=timezone.now()+timedelta(days=3)
        reservation.save()
    copy.status="reserved" if reservation else "available"
    copy.save()
    return reservation

def _expire_reservations(school):
    """Release copies that were not collected in time to the next student in the queue."""
    with transaction.atomic():
        for reservation in LibraryReservation.objects.select_for_update().filter(school=school,status="ready",expires_at__lt=timezone.now()):
            reservation.status="expired"; reservation.save()
            _release_copy(LibraryCopy.objects.select_for_update().get(pk=reservation.copy_id))

@login_required
def dashboard(request):
    school,campuses=_scope(request)
    member=_member(request,school)
    if member and member.role=="student": return redirect("library:reservations")
    copies=LibraryCopy.objects.filter(school=school,campus__in=campuses)
    loans=LibraryLoan.objects.filter(school=school,campus__in=campuses)
    metrics=[("Book titles",LibraryBook.objects.filter(school=school).count()),("Physical copies",copies.count()),
      ("Currently on loan",loans.filter(status="issued").count()),("Overdue",loans.filter(status="issued",due_at__lt=timezone.localdate()).count())]
    recent=loans.select_related("copy__book","student__user","campus","school__library_policy").order_by("-issued_at")[:8]
    can_manage_policy=request.user.is_superuser or bool(member and member.role in {"admin","headmaster"})
    return render(request,"library/dashboard.html",{"metrics":metrics,"recent_loans":recent,"can_manage_policy":can_manage_policy})

@login_required
def books(request):
    school,campuses=_scope(request)
    items=LibraryBook.objects.filter(school=school).annotate(
      copy_count=Count("copies",filter=Q(copies__campus__in=campuses),distinct=True),
      available_count=Count("copies",filter=Q(copies__campus__in=campuses,copies__status="available"),distinct=True)
    ).prefetch_related(Prefetch("copies",LibraryCopy.objects.filter(campus__in=campuses).select_related("campus"),to_attr="visible_copies")).order_by("title")
    member=_member(request,school)
    return render(request,"library/books.html",{"books":items,"can_manage":not member or member.role not in {"student","parent"}})

@login_required
def book_add(request):
    school,_=_staff_scope(request); form=LibraryBookForm(request.POST or None,instance=LibraryBook(school=school))
    if request.method=="POST" and form.is_valid():
        obj=form.save(commit=False); obj.school=school
        try: obj.save()
        except ValidationError as exc: _add_errors(form,exc)
        else:
            messages.success(request,"Book title added. Add physical copies before issuing.")
            return redirect("library:books")
    return render(request,"library/form.html",{"form":form,"title":"Add book title","back_url":"library:books"})

@login_required
def book_edit(request,pk):
    school,_=_staff_scope(request); obj=get_object_or_404(LibraryBook,pk=pk,school=school)
    form=LibraryBookForm(request.POST or None,instance=obj)
    if request.method=="POST" and form.is_valid():
        try: form.save()
        except ValidationError as exc: _add_errors(form,exc)
        else:
            messages.success(request,"Book details updated.")
            return redirect("library:books")
    return render(request,"library/form.html",{"form":form,"title":"Edit book title","back_url":"library:books"})

@login_required
def copy_add(request,book_pk):
    school,campuses=_staff_scope(request); book=get_object_or_404(LibraryBook,pk=book_pk,school=school)
    form=LibraryCopyForm(request.POST or None,instance=LibraryCopy(school=school,book=book),campuses=campuses)
    if request.method=="POST" and form.is_valid():
        obj=form.save(commit=False)
        try:
            with transaction.atomic(): reservation=_release_copy(obj)
        except ValidationError as exc: _add_errors(form,exc)
        else:
            messages.success(request,f"Copy {obj.accession_number} added."+(" It is being held for the next student in the queue." if reservation else ""))
            return redirect("library:books")
    return render(request,"library/form.html",{"form":form,"title":f"Add copy · {book.title}","back_url":"library:books"})

@login_required
def copy_edit(request,pk):
    school,campuses=_staff_scope(request)
    copy=get_object_or_404(LibraryCopy.objects.select_related("book"),pk=pk,school=school,campus__in=campuses)
    form=LibraryCopyEditForm(request.POST or None,instance=copy)
    if request.method=="POST" and form.is_valid():
        copy=form.save(commit=False)
        try:
            with transaction.atomic():
                # "Available" and the condition decide together where the copy goes.
                if copy.status=="available": _release_copy(copy)
                else: copy.save()
        except ValidationError as exc: _add_errors(form,exc)
        else:
            messages.success(request,f"Copy {copy.accession_number} updated.")
            return redirect("library:books")
    return render(request,"library/form.html",{"form":form,"title":f"Edit copy · {copy.book.title}","back_url":"library:books"})

@login_required
def copy_lookup(request):
    """Resolve a scanned barcode or accession number inside the user's campus scope."""
    school, campuses = _staff_scope(request)
    code = request.GET.get("code", "").strip()
    if not code:
        return JsonResponse({"ok": False, "error": "Scan or enter a barcode."}, status=400)
    copy = LibraryCopy.objects.filter(
        school=school, campus__in=campuses
    ).filter(
        Q(barcode__iexact=code) | Q(accession_number__iexact=code)
    ).select_related("book", "campus").first()
    if copy is None:
        return JsonResponse({"ok": False, "error": "No matching copy was found in your campus scope."}, status=404)
    if copy.status != "available":
        return JsonResponse({
            "ok": False,
            "error": f"This copy is currently {copy.get_status_display().lower()}.",
            "status": copy.status,
        }, status=409)
    return JsonResponse({
        "ok": True,
        "id": copy.pk,
        "barcode": copy.barcode,
        "accession_number": copy.accession_number,
        "book_title": copy.book.title,
        "campus": copy.campus.name,
    })


@login_required
def loans(request):
    school,campuses=_staff_scope(request)
    items=LibraryLoan.objects.filter(school=school,campus__in=campuses).select_related("copy__book","student__user","campus","school__library_policy")
    status=request.GET.get("status",""); query=request.GET.get("q","").strip()
    if status=="overdue": items=items.filter(status="issued",due_at__lt=timezone.localdate())
    elif status in {"issued","returned","lost"}: items=items.filter(status=status)
    if query:
        items=items.filter(Q(copy__book__title__icontains=query)|Q(copy__accession_number__icontains=query)|Q(student__admission_number__icontains=query)|Q(student__user__first_name__icontains=query)|Q(student__user__last_name__icontains=query))
    return render(request,"library/loans.html",{"loans":items[:250],"status":status,"query":query,"conditions":LibraryCopy.CONDITION_CHOICES,
      "statuses":[("","All loans"),("issued","On loan"),("overdue","Overdue"),("returned","Returned"),("lost","Lost")]})

@login_required
def loan_add(request):
    school,campuses=_staff_scope(request); campus_ids=list(campuses.values_list("id",flat=True))
    _expire_reservations(school)
    policy,_=LibraryPolicy.objects.get_or_create(school=school)
    form=LibraryLoanForm(request.POST or None,instance=LibraryLoan(school=school,issued_by=request.user),initial={"due_at":timezone.localdate()+timedelta(days=policy.loan_period_days)},school=school,campus_ids=campus_ids)
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            copy=LibraryCopy.objects.select_for_update().filter(pk=form.cleaned_data["copy"].pk,school=school,campus_id__in=campus_ids,status="available").first()
            if copy is None: form.add_error("copy","This copy is no longer available.")
            else:
                loan=form.save(commit=False)
                try: loan.save()
                except ValidationError as exc: _add_errors(form,exc)
                else:
                    copy.status="issued"; copy.save()
                    messages.success(request,"Book issued to student.")
                    return redirect("library:loans")
    return render(request,"library/form.html",{"form":form,"title":"Issue a book","back_url":"library:loans"})

@login_required
@require_POST
def loan_return(request,pk):
    school,campuses=_staff_scope(request)
    lost=request.POST.get("outcome")=="lost"
    condition=request.POST.get("condition","")
    reservation=None
    with transaction.atomic():
        loan=LibraryLoan.objects.select_for_update().select_related("copy").filter(pk=pk,school=school,campus__in=campuses).first()
        if loan is None: raise Http404
        if loan.status!="issued":
            messages.error(request,"This loan has already been closed.")
            return redirect("library:loans")
        copy=LibraryCopy.objects.select_for_update().get(pk=loan.copy_id)
        loan.received_by=request.user
        if lost:
            loan.status="lost"; copy.status="lost"
            loan.save(); copy.save()
        else:
            loan.status="returned"; loan.returned_at=timezone.now(); loan.save()
            if condition in dict(LibraryCopy.CONDITION_CHOICES): copy.condition=condition
            reservation=_release_copy(copy)
    if lost:
        messages.success(request,"Loan closed and the copy marked as lost.")
        return redirect("library:loans")
    note="Book return recorded."
    if loan.overdue_days:
        note+=f" It was {loan.overdue_days} day{'' if loan.overdue_days==1 else 's'} late."
        if loan.estimated_fine: note+=f" Fine due: {loan.estimated_fine}."
    if reservation: note+=" The next reservation is ready for collection."
    elif copy.status=="damaged": note+=" The copy is marked as damaged and cannot be issued."
    messages.success(request,note)
    return redirect("library:loans")

@login_required
def policy(request):
    school, _ = _scope(request)
    member = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if not request.user.is_superuser and (not member or member.role not in {"admin", "headmaster"}):
        raise PermissionDenied("Only school administrators can change Library policy.")
    instance, _ = LibraryPolicy.objects.get_or_create(school=school)
    form = LibraryPolicyForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.school = school
        try:
            obj.save()
        except ValidationError as exc:
            _add_errors(form, exc)
        else:
            messages.success(request, "Library loan policy updated.")
            return redirect("library:dashboard")
    return render(request, "library/form.html", {"form": form, "title": "Library policy", "back_url": "library:dashboard"})


@login_required
@require_POST
def loan_renew(request, pk):
    school, campuses = _staff_scope(request)
    with transaction.atomic():
        loan = get_object_or_404(
            LibraryLoan.objects.select_for_update(),
            pk=pk, school=school, campus__in=campuses, status="issued",
        )
        policy, _ = LibraryPolicy.objects.get_or_create(school=school)
        if loan.is_overdue:
            messages.error(request, "Overdue loans must be returned before they can be renewed.")
        elif loan.renewal_count >= policy.max_renewals:
            messages.error(request, "This loan has reached the maximum number of renewals.")
        else:
            loan.due_at += timedelta(days=policy.renewal_extension_days)
            loan.renewal_count += 1
            try:
                loan.save()
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, f"Loan renewed until {loan.due_at:%d %b %Y}.")
    return redirect("library:loans")

@login_required
def reservations(request):
    school,campuses=_scope(request)
    _expire_reservations(school)
    member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    items=LibraryReservation.objects.filter(school=school,campus__in=campuses).select_related("book","student__user","campus","copy")
    if member and member.role=="student":
        items=items.filter(student__school_user=member)
    return render(request,"library/reservations.html",{"reservations":items[:250],"can_manage":request.user.is_superuser or bool(member and member.role not in {"student","parent"})})


@login_required
def reservation_add(request):
    school,campuses=_scope(request)
    member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    form=LibraryReservationForm(request.POST or None,instance=LibraryReservation(school=school),school=school,campuses=campuses)
    if member and member.role=="student":
        student=Student.objects.filter(school=school,school_user=member,is_active=True).first()
        if not student or not student.current_class_id:
            raise PermissionDenied("Your current class and campus must be configured before reserving books.")
        form.fields["student"].queryset=Student.objects.filter(pk=student.pk)
        form.fields["campus"].queryset=campuses.filter(pk=student.current_class.campus_id)
        form.initial.setdefault("student",student.pk)
        form.initial.setdefault("campus",student.current_class.campus_id)
    if request.method=="POST" and form.is_valid():
        try:
            with transaction.atomic():
                reservation=form.save()
                copy=LibraryCopy.objects.select_for_update().filter(school=school,campus=reservation.campus,book=reservation.book,status="available").exclude(condition="damaged").first()
                if copy: _release_copy(copy)
        except ValidationError as exc: _add_errors(form,exc)
        else:
            messages.success(request,"A copy is available and is being held for collection." if copy else "Book reservation added to the queue.")
            return redirect("library:reservations")
    return render(request,"library/form.html",{"form":form,"title":"Reserve a book","back_url":"library:reservations"})


@login_required
@require_POST
def reservation_cancel(request,pk):
    school,campuses=_scope(request)
    member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    with transaction.atomic():
        reservation=get_object_or_404(LibraryReservation.objects.select_for_update(),pk=pk,school=school,campus__in=campuses,status__in=["pending","ready"])
        if member and member.role=="student" and reservation.student.school_user_id!=member.pk:
            raise PermissionDenied
        if member and member.role=="parent":
            raise PermissionDenied
        reservation.status="cancelled"
        reservation.save()
        if reservation.copy_id:
            _release_copy(LibraryCopy.objects.select_for_update().get(pk=reservation.copy_id))
    messages.success(request,"Reservation cancelled.")
    return redirect("library:reservations")


@login_required
@require_POST
def reservation_fulfill(request,pk):
    school,campuses=_staff_scope(request)
    with transaction.atomic():
        reservation=get_object_or_404(LibraryReservation.objects.select_for_update(of=("self",)).select_related("copy","student"),pk=pk,school=school,campus__in=campuses,status="ready")
        if reservation.expires_at and reservation.expires_at<timezone.now():
            reservation.status="expired"
            reservation.save()
            _release_copy(LibraryCopy.objects.select_for_update().get(pk=reservation.copy_id))
            messages.error(request,"The collection window has expired, so the copy was released.")
            return redirect("library:reservations")
        copy=LibraryCopy.objects.select_for_update().get(pk=reservation.copy_id,status="reserved")
        policy,_=LibraryPolicy.objects.get_or_create(school=school)
        due=timezone.localdate()+timedelta(days=policy.loan_period_days)
        loan=LibraryLoan(school=school,campus=reservation.campus,copy=copy,student=reservation.student,due_at=due,issued_by=request.user)
        try: loan.save()
        except ValidationError as exc:
            messages.error(request," ".join(exc.messages))
            return redirect("library:reservations")
        copy.status="issued"
        copy.save()
        reservation.status="fulfilled"
        reservation.fulfilled_at=timezone.now()
        reservation.save()
    messages.success(request,"Reserved book issued to the student.")
    return redirect("library:reservations")

from .forms import LibrarySupplierForm,LibraryPurchaseOrderForm,LibraryPurchaseOrderLineForm
from .models import LibrarySupplier,LibraryPurchaseOrder,LibraryPurchaseOrderLine

def _acquisition_admin(request,member):
    if not request.user.is_superuser and (not member or member.role not in {"admin","headmaster"}):
        raise PermissionDenied("Only school administrators can manage Library acquisitions.")

@login_required
def suppliers(request):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    return render(request,"library/suppliers.html",{"suppliers":LibrarySupplier.objects.filter(school=school)})

@login_required
def supplier_add(request):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    return _supplier_form(request,LibrarySupplier(school=school),"Add Library supplier")

@login_required
def supplier_edit(request,pk):
    school,campuses=_scope(request)
    _acquisition_admin(request,_member(request,school))
    return _supplier_form(request,get_object_or_404(LibrarySupplier,pk=pk,school=school),"Edit Library supplier")

def _supplier_form(request,supplier,title):
    form=LibrarySupplierForm(request.POST or None,instance=supplier)
    if request.method=="POST" and form.is_valid():
        form.save()
        messages.success(request,"Supplier saved.")
        return redirect("library:suppliers")
    return render(request,"library/form.html",{"form":form,"title":title,"back_url":"library:suppliers"})

@login_required
def purchase_orders(request):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    orders=LibraryPurchaseOrder.objects.filter(school=school,campus__in=campuses).select_related("supplier","campus").prefetch_related("lines__book")
    return render(request,"library/purchase_orders.html",{"orders":orders})

@login_required
def purchase_order_add(request):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    form=LibraryPurchaseOrderForm(request.POST or None,instance=LibraryPurchaseOrder(school=school,created_by=request.user),school=school,campuses=campuses)
    if request.method=="POST" and form.is_valid():
        try:order=form.save()
        except ValidationError as exc:_add_errors(form,exc)
        else:
            messages.success(request,"Purchase order created. Add the books and quantities next.")
            return redirect("library:purchase_order_detail",pk=order.pk)
    return render(request,"library/form.html",{"form":form,"title":"Create Library purchase order","back_url":"library:purchase_orders"})

@login_required
def purchase_order_detail(request,pk):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    order=get_object_or_404(LibraryPurchaseOrder.objects.select_related("supplier","campus").prefetch_related("lines__book"),pk=pk,school=school,campus__in=campuses)
    return render(request,"library/purchase_order_detail.html",{"order":order})

@login_required
def purchase_order_line_add(request,pk):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    order=get_object_or_404(LibraryPurchaseOrder,pk=pk,school=school,campus__in=campuses,status="draft")
    form=LibraryPurchaseOrderLineForm(request.POST or None,instance=LibraryPurchaseOrderLine(purchase_order=order),school=school)
    if request.method=="POST" and form.is_valid():
        try:form.save()
        except ValidationError as exc:_add_errors(form,exc)
        else:
            messages.success(request,"Book line added to purchase order.")
            return redirect("library:purchase_order_detail",pk=order.pk)
    return render(request,"library/form.html",{"form":form,"title":f"Add books · {order.reference}","back_url":"library:purchase_order_detail","back_pk":order.pk})

@login_required
@require_POST
def purchase_order_line_remove(request,pk,line_pk):
    school,campuses=_scope(request)
    _acquisition_admin(request,_member(request,school))
    order=get_object_or_404(LibraryPurchaseOrder,pk=pk,school=school,campus__in=campuses,status="draft")
    get_object_or_404(order.lines,pk=line_pk).delete()
    messages.success(request,"Book line removed.")
    return redirect("library:purchase_order_detail",pk=pk)

@login_required
@require_POST
def purchase_order_cancel(request,pk):
    school,campuses=_scope(request)
    _acquisition_admin(request,_member(request,school))
    order=get_object_or_404(LibraryPurchaseOrder,pk=pk,school=school,campus__in=campuses,status__in=["draft","ordered","partial"])
    order.status="cancelled";order.save()
    messages.success(request,"Purchase order cancelled. Copies already received stay in the catalogue.")
    return redirect("library:purchase_order_detail",pk=pk)

@login_required
@require_POST
def purchase_order_mark_ordered(request,pk):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    order=get_object_or_404(LibraryPurchaseOrder.objects.prefetch_related("lines"),pk=pk,school=school,campus__in=campuses,status="draft")
    if not order.lines.exists():
        messages.error(request,"Add at least one book line before ordering.")
    else:
        order.status="ordered";order.save()
        messages.success(request,"Purchase order marked as ordered.")
    return redirect("library:purchase_order_detail",pk=pk)

@login_required
@require_POST
def purchase_order_receive(request,pk):
    school,campuses=_scope(request);member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
    _acquisition_admin(request,member)
    with transaction.atomic():
        order=get_object_or_404(LibraryPurchaseOrder.objects.select_for_update().prefetch_related("lines__book"),pk=pk,school=school,campus__in=campuses,status__in=["ordered","partial"])
        received_any=False
        lines=list(order.lines.select_for_update())
        quantities={}
        for line in lines:
            raw=request.POST.get(f"received_{line.pk}","0").strip() or "0"
            try:quantity=int(raw)
            except (TypeError,ValueError):quantity=-1
            remaining=line.quantity-line.received_quantity
            if quantity<0 or quantity>remaining:
                messages.error(request,f"Invalid received quantity for {line.book.title}.")
                return redirect("library:purchase_order_detail",pk=pk)
            quantities[line.pk]=quantity
        # Check every number first, so a refusal never leaves half a delivery behind.
        accessions={line.pk:[f"{order.reference}-{line.pk}-{line.received_quantity+index+1}" for index in range(quantities[line.pk])] for line in lines}
        numbers=[number for group in accessions.values() for number in group]
        if any(len(number)>50 for number in numbers):
            messages.error(request,"Purchase order reference is too long to generate accession numbers.")
            return redirect("library:purchase_order_detail",pk=pk)
        taken=LibraryCopy.objects.filter(school=school,accession_number__in=numbers).values_list("accession_number",flat=True).first()
        if taken:
            messages.error(request,f"Accession number {taken} is already used by another copy. Change that copy's number, then record the receipt again.")
            return redirect("library:purchase_order_detail",pk=pk)
        for line in lines:
            quantity=quantities[line.pk]
            for accession in accessions[line.pk]:
                _release_copy(LibraryCopy(school=school,campus=order.campus,book=line.book,accession_number=accession,condition="new",acquired_on=timezone.localdate(),unit_cost=line.unit_cost))
            if quantity:
                line.received_quantity+=quantity;line.save();received_any=True
        if not received_any:
            messages.error(request,"Enter at least one quantity received.")
            return redirect("library:purchase_order_detail",pk=pk)
        order.status="received" if all(line.received_quantity==line.quantity for line in lines) else "partial"
        order.save()
    messages.success(request,"Received copies were accessioned and added to the campus catalogue.")
    return redirect("library:purchase_order_detail",pk=pk)
