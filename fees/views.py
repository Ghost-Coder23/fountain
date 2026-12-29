from core.utils import get_default_school
from audittrail.services import record_event
"""
Fees views - Fee structures, invoices, payments
"""
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from notifications.utils import log_activity
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied, ValidationError
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.db.models import Sum, Count, Q
from django.db import transaction
from django.utils import timezone
import io
from django.template.loader import render_to_string
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

from .models import FeeStructure, FeeInvoice, FeePayment, PaymentConfig, Expense, ExpenseCategory
from .models import StudentCredit
from .forms import FeeStructureForm, FeeInvoiceForm, FeePaymentForm, PaymentConfigForm, ExpenseForm, ExpenseCategoryForm, QuickPaymentForm
from .periods import filter_invoices_for_period, get_selected_billing_period, period_query_string
from academics.models import Student, ClassLevel, AcademicYear
from schools.models import SchoolUser, CampusUserAssignment
from schools.campus_services import get_accessible_campuses
from django.contrib import messages


def require_role(roles):
    from functools import wraps
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            school = get_default_school()
            su = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
            campus_bursar = bool(su and CampusUserAssignment.objects.filter(
                school_user=su, is_active=True, role="bursar"
            ).exists())
            if not su or (su.role not in roles and not ("secretary" in roles and campus_bursar)):
                messages.error(request, "You do not have permission to access this page.")
                return redirect('dashboard')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator



def _finance_manager(request, school):
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    return bool(request.user.is_superuser or (membership and membership.role in {"admin", "headmaster", "central_bursar"}))


def _fee_capabilities(request, school, school_user=None):
    """What the signed-in user may do, so pages only show controls that will work."""
    from core.permissions import has_school_permission
    school_user = school_user or SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    role = getattr(school_user, "role", None)
    staff = role in {"admin", "headmaster", "secretary", "central_bursar"} or bool(
        school_user and CampusUserAssignment.objects.filter(
            school_user=school_user, is_active=True, role="bursar"
        ).exists()
    )

    def can(action):
        return staff and has_school_permission(request.user, "fees", action, school)

    return {
        "can_bill": can("create"),
        "can_edit_fees": can("edit"),
        "can_approve_fees": can("approve"),
        "can_export_fees": has_school_permission(request.user, "fees", "export", school),
        "can_delete_structures": role in {"admin", "headmaster"},
        "can_configure_payments": role in {"admin", "headmaster"},
        "show_expenses": role in {"admin", "headmaster", "central_bursar"},
    }


def _currency_totals(invoices):
    """Invoiced, paid and outstanding per currency; different currencies are never added."""
    rows = {
        row["currency"]: {"currency": row["currency"], "invoiced": row["total"] or 0, "paid": 0}
        for row in invoices.order_by().values("currency").annotate(total=Sum("amount"))
    }
    for row in FeePayment.objects.filter(
        invoice__in=invoices, status="confirmed"
    ).order_by().values("invoice__currency").annotate(total=Sum("applied_amount")):
        rows[row["invoice__currency"]]["paid"] = row["total"] or 0
    for row in rows.values():
        row["outstanding"] = row["invoiced"] - row["paid"]
    return sorted(rows.values(), key=lambda row: (row["currency"] != "USD", row["currency"])) or [
        {"currency": "USD", "invoiced": 0, "paid": 0, "outstanding": 0}
    ]


def _is_repeated_payment(invoice, *, amount, currency, method, reference, payment_date):
    """Catch a double-clicked or re-sent payment form."""
    return FeePayment.objects.filter(
        invoice__student_id=invoice.student_id, invoice__fee_structure_id=invoice.fee_structure_id,
        amount=amount, currency=currency, method=method, reference=reference or "",
        payment_date__date=timezone.localtime(payment_date).date(), status="confirmed",
        created_at__gte=timezone.now() - timedelta(seconds=30),
    ).exists()


REPEATED_PAYMENT_MESSAGE = (
    "An identical payment was recorded a few seconds ago, so this one was not saved again. "
    "If it is a separate payment, wait half a minute or enter its own receipt number."
)


def _accessible_students(request, school):
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if request.user.is_superuser or (membership and membership.role in {"admin", "headmaster", "central_bursar"}):
        return Student.objects.filter(school=school)
    if membership is None:
        return Student.objects.none()
    if membership.role == "student":
        return Student.objects.filter(school=school, school_user=membership)
    if membership.role == "parent":
        from academics.models import ParentStudentLink
        child_ids = ParentStudentLink.objects.filter(
            parent=membership, student__school=school
        ).values_list("student_id", flat=True)
        return Student.objects.filter(school=school, pk__in=child_ids)
    campuses = get_accessible_campuses(request.user, school)
    return Student.objects.filter(school=school).filter(
        Q(current_class__campus__in=campuses)
        | Q(campus_enrollments__is_current=True, campus_enrollments__campus__in=campuses)
    ).distinct()


def _accessible_fee_structures(request, school):
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    structures = FeeStructure.objects.filter(school=school)
    if request.user.is_superuser or (membership and membership.role in {"admin", "headmaster", "central_bursar"}):
        return structures
    campuses = get_accessible_campuses(request.user, school)
    return structures.filter(academic_year__campus__in=campuses)


def _accessible_invoices(request, school):
    return FeeInvoice.objects.filter(
        school=school, student__in=_accessible_students(request, school)
    )


def _accessible_payments(request, school):
    return FeePayment.objects.filter(invoice__in=_accessible_invoices(request, school))


def _scope_fee_form(form, request, school):
    students = _accessible_students(request, school)
    structures = _accessible_fee_structures(request, school)
    campuses = get_accessible_campuses(request.user, school)
    if "student" in form.fields:
        form.fields["student"].queryset = students.filter(is_active=True).select_related("user")
    if "fee_structure" in form.fields:
        form.fields["fee_structure"].queryset = structures
    if "academic_year" in form.fields:
        membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
        if not request.user.is_superuser and not (membership and membership.role in {"admin", "headmaster", "central_bursar"}):
            form.fields["academic_year"].queryset = form.fields["academic_year"].queryset.filter(campus__in=campuses)
    if "term" in form.fields:
        membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
        if not request.user.is_superuser and not (membership and membership.role in {"admin", "headmaster", "central_bursar"}):
            form.fields["term"].queryset = form.fields["term"].queryset.filter(academic_year__campus__in=campuses)
    return form


@login_required
def fees_home(request):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    billing_period = get_selected_billing_period(request, school)
    invoices_for_period = filter_invoices_for_period(_accessible_invoices(request, school).filter(is_void=False), billing_period)

    # Income Stats
    currency_totals = _currency_totals(invoices_for_period)
    main_totals = currency_totals[0]
    total_invoiced = main_totals['invoiced']
    total_paid = main_totals['paid']
    total_outstanding = main_totals['outstanding']

    # Expense Stats
    expenses_for_period = Expense.objects.filter(school=school) if _finance_manager(request, school) else Expense.objects.none()
    if billing_period.get('start') and billing_period.get('end'):
        expenses_for_period = expenses_for_period.filter(date__gte=billing_period['start'], date__lte=billing_period['end'])
    total_expenses = expenses_for_period.filter(
        currency=main_totals['currency']
    ).aggregate(t=Sum('amount'))['t'] or 0
    net_position = total_paid - total_expenses

    recent_invoices = invoices_for_period.select_related(
        'student__user', 'fee_structure'
    ).order_by('-created_at')[:5]

    recent_payments = FeePayment.objects.filter(
        invoice__in=invoices_for_period, status='confirmed'
    ).select_related('invoice__student__user').order_by('-payment_date')[:5]

    recent_expenses = expenses_for_period.select_related('category').order_by('-date')[:5]

    overdue = invoices_for_period.filter(
        status__in=['unpaid', 'partial', 'overdue'],
        due_date__lt=date.today()
    ).count()

    # Keep the credit summary within the same student/campus scope as the invoices.
    total_credit = StudentCredit.objects.filter(
        school=school, student__in=_accessible_students(request, school)
    ).aggregate(t=Sum('balance'))['t'] or 0

    context = {
        'total_invoiced': total_invoiced,
        'total_paid': total_paid,
        'total_outstanding': total_outstanding,
        'total_expenses': total_expenses,
        'net_position': net_position,
        'recent_invoices': recent_invoices,
        'recent_payments': recent_payments,
        'recent_expenses': recent_expenses,
        'overdue_count': overdue,
        'school_user': school_user,
        'is_secretary': school_user and school_user.role == 'secretary',
        'billing_period': billing_period,
        'period_query': period_query_string(billing_period),
        'total_credit': total_credit,
        'currency': main_totals['currency'],
        'other_currency_totals': currency_totals[1:],
        **_fee_capabilities(request, school),
    }
    return render(request, 'fees/fees_home.html', context)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def expense_list(request):
    school = get_default_school()
    if not _finance_manager(request, school):
        raise PermissionDenied("Expense records are restricted to authorised finance managers.")
    expenses = Expense.objects.filter(school=school).select_related('category')
    categories = ExpenseCategory.objects.filter(school=school)
    
    cat_form = ExpenseCategoryForm()
    exp_form = ExpenseForm(school=school)
    
    if request.method == 'POST':
        if 'add_category' in request.POST:
            cat_form = ExpenseCategoryForm(data=request.POST)
            if cat_form.is_valid() and categories.filter(name__iexact=cat_form.cleaned_data['name']).exists():
                cat_form.add_error('name', 'This expense category already exists.')
            if cat_form.is_valid():
                cat = cat_form.save(commit=False)
                cat.school = school
                cat.save()
                messages.success(request, 'Expense category added.')
                log_activity(school, request.user, 'created expense category', 'ExpenseCategory', cat.pk, f"Created expense category {cat.name}")
                return redirect('fees:expense_list')
        elif 'add_expense' in request.POST:
            exp_form = ExpenseForm(school=school, data=request.POST)
            if exp_form.is_valid():
                exp = exp_form.save(commit=False)
                exp.school = school
                exp.recorded_by = SchoolUser.objects.filter(user=request.user, school=school).first()
                try:
                    with transaction.atomic():
                        exp.save()
                except ValidationError as exc:
                    exp_form.add_error(None, exc.messages)
            if exp_form.is_valid():
                messages.success(request, 'Expense recorded.')
                log_activity(school, request.user, 'recorded expense', 'Expense', exp.pk, f"Recorded expense {exp.currency} {exp.amount} for {exp.category.name if exp.category else exp.title}")
                return redirect('fees:expense_list')
                
    context = {
        'expenses': expenses,
        'categories': categories,
        'cat_form': cat_form,
        'exp_form': exp_form,
        'forms_with_errors': [form for form in (cat_form, exp_form) if form.errors],
    }
    return render(request, 'fees/expense_list.html', context)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def quick_payment(request):
    """View to record a payment and auto-create an invoice if it doesn't exist"""
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    billing_period = get_selected_billing_period(request, school)
    form = _scope_fee_form(QuickPaymentForm(school=school, selected_period=billing_period), request, school)

    if request.method == 'POST':
        form = _scope_fee_form(QuickPaymentForm(school=school, selected_period=billing_period, data=request.POST), request, school)
        if form.is_valid():
            student = form.cleaned_data['student']
            structure = form.cleaned_data['fee_structure']
            academic_year = form.cleaned_data['academic_year']
            term = form.cleaned_data['term']
            billing_month = form.cleaned_data['billing_month']
            billing_year = form.cleaned_data['billing_year']
            amount = form.cleaned_data['amount']
            currency = form.cleaned_data['currency']
            method = form.cleaned_data['method']
            reference = form.cleaned_data['reference']
            payment_date = form.cleaned_data['payment_date']
            notes = form.cleaned_data['notes']

            try:
                from django.db import transaction
                with transaction.atomic():
                    # 1. Find or Create Invoice
                    invoice = None
                    if structure:
                        # Find the invoice already issued for this fee. A termly fee is
                        # billed once a term, whichever month the invoice was issued in.
                        # Lock the student first so two submissions cannot both bill.
                        Student.objects.select_for_update().get(pk=student.pk)
                        invoice_lookup = FeeInvoice.objects.filter(
                            school=school, student=student, fee_structure=structure, is_void=False,
                        )
                        invoice_term = structure.term or term
                        if structure.billing_cycle == 'termly' and invoice_term:
                            invoice_lookup = invoice_lookup.filter(term=invoice_term)
                        elif billing_month and billing_year:
                            invoice_lookup = invoice_lookup.filter(billing_month=billing_month, billing_year=billing_year)
                        else:
                            invoice_lookup = invoice_lookup.filter(term=term)
                        invoice = invoice_lookup.exclude(status__in=['paid', 'waived']).order_by('issued_date', 'pk').first()
                        if invoice is None:
                            settled = invoice_lookup.order_by('-pk').first()
                            if settled:
                                raise ValidationError(
                                    f"{structure.name} is already fully paid for {settled.billing_period_label} "
                                    f"(invoice #{settled.invoice_number}). Choose another billing period, or leave "
                                    "the fee structure blank to bill something else."
                                )
                        term = invoice_term

                    if not invoice:
                        # Create a one-off invoice
                        invoice_name = structure.name if structure else "General Payment"
                        invoice = FeeInvoice.objects.create(
                            school=school,
                            student=student,
                            fee_structure=structure,
                            academic_year=academic_year,
                            term=term,
                            billing_month=billing_month or None,
                            billing_year=billing_year,
                            invoice_number=str(uuid.uuid4().int)[:8],
                            amount=amount if not structure else structure.amount,
                            currency=currency,
                            due_date=timezone.localdate(),
                            notes=f"Auto-generated for quick payment: {notes}",
                            created_by=school_user,
                        )
                        # Apply any available student credit to the newly created invoice
                        if structure:
                            invoice.apply_student_credit()

                    from configcenter.services import get_effective_setting
                    allow_partial = bool(get_effective_setting(
                        key="fees.allow_partial_payments", school=school
                    )[0])
                    if not allow_partial and amount < invoice.balance:
                        raise ValidationError(
                            "Partial fee payments are disabled. Record the full outstanding invoice balance."
                        )

                    # 2. Record Payment
                    # Convert date to datetime
                    import pytz
                    from datetime import time, datetime
                    tz = pytz.timezone('Africa/Harare')
                    dt = tz.localize(datetime.combine(payment_date, time(12, 0)))

                    if _is_repeated_payment(
                        invoice, amount=amount, currency=currency, method=method,
                        reference=reference, payment_date=dt,
                    ):
                        raise ValidationError(REPEATED_PAYMENT_MESSAGE)
                    payment = FeePayment.objects.create(
                        invoice=invoice,
                        amount=amount,
                        currency=currency,
                        method=method,
                        status='confirmed',
                        reference=reference,
                        payment_date=dt,
                        notes=notes,
                        received_by=school_user
                    )

                messages.success(request, f'Payment of {currency} {amount} recorded for {student.user.get_full_name()}.')
                record_event(
                    school=school, actor=request.user, action="create", module="fees",
                    summary=f"Recorded quick payment of {currency} {amount} for {student.user.get_full_name()}",
                    obj=payment, request=request,
                    changes={"amount": amount, "currency": currency, "method": method, "status": payment.status},
                )
                log_activity(school, request.user, 'recorded quick payment', 'FeePayment', payment.pk, f"Recorded quick payment of {currency} {amount} for {student.user.get_full_name()}")
                return redirect('fees:invoice_detail', pk=invoice.pk)
            except ValidationError as e:
                form.add_error(None, e.messages)

    return render(request, 'fees/quick_payment.html', {
        'form': form, 'billing_period': billing_period,
        'structure_amounts': {
            str(row['pk']): {'amount': str(row['amount']), 'currency': row['currency']}
            for row in form.fields['fee_structure'].queryset.values('pk', 'amount', 'currency')
        },
    })


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def fee_structure_list(request):
    school = get_default_school()
    structures = _accessible_fee_structures(request, school).select_related('class_level', 'academic_year', 'term')
    form = _scope_fee_form(FeeStructureForm(school=school), request, school)
    if request.method == 'POST':
        form = _scope_fee_form(FeeStructureForm(school=school, data=request.POST), request, school)
        if form.is_valid():
            fs = form.save(commit=False)
            fs.school = school
            fs.save()
            messages.success(request, 'Fee structure created.')
            log_activity(school, request.user, 'created fee structure', 'FeeStructure', fs.pk, f"Created fee structure {fs.name}")
            return redirect('fees:structure_list')
    return render(request, 'fees/fee_structure_list.html', {
        'structures': structures, 'form': form, **_fee_capabilities(request, school),
    })


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def fee_structure_edit(request, pk):
    school = get_default_school()
    structure = get_object_or_404(_accessible_fee_structures(request, school), pk=pk)
    if request.method == 'POST':
        form = _scope_fee_form(FeeStructureForm(school=school, data=request.POST, instance=structure), request, school)
        if form.is_valid():
            form.save()
            messages.success(request, 'Fee structure updated.')
            log_activity(school, request.user, 'updated fee structure', 'FeeStructure', structure.pk, f"Updated fee structure {structure.name}")
            return redirect('fees:structure_list')
    else:
        form = _scope_fee_form(FeeStructureForm(school=school, instance=structure), request, school)
    return render(request, 'fees/fee_structure_form.html', {'form': form, 'title': 'Edit Fee Structure', 'structure': structure})


@login_required
@require_POST
@require_role(['admin', 'headmaster'])
def fee_structure_delete(request, pk):
    school = get_default_school()
    structure = get_object_or_404(FeeStructure, pk=pk, school=school)
    if request.method == 'POST':
        structure_name, structure_pk = structure.name, structure.pk
        structure.delete()
        messages.success(request, 'Fee structure deleted.')
        log_activity(school, request.user, 'deleted fee structure', 'FeeStructure', structure_pk, f"Deleted fee structure {structure_name}")
    return redirect('fees:structure_list')


@login_required
def invoice_list(request):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    billing_period = get_selected_billing_period(request, school)
    qs = _accessible_invoices(request, school).select_related('student__user', 'fee_structure')

    status_filter = request.GET.get('status')
    # Student-centric filters should ignore the billing period so users can see
    # all unpaid / partially-paid / overdue students regardless of month.
    if status_filter not in ('unpaid_students', 'partial_students', 'overdue'):
        qs = filter_invoices_for_period(qs, billing_period)

    search = request.GET.get('search')
    if status_filter:
        if status_filter == 'unpaid_students':
            qs = qs.filter(status__in=['unpaid', 'overdue'])
        elif status_filter == 'partial_students':
            qs = qs.filter(status='partial')
        elif status_filter == 'overdue':
            qs = qs.filter(status__in=['unpaid', 'partial', 'overdue'], due_date__lt=date.today())
        else:
            qs = qs.filter(status=status_filter)
    if search:
        qs = qs.filter(
            Q(student__user__first_name__icontains=search) |
            Q(student__user__last_name__icontains=search) |
            Q(invoice_number__icontains=search) |
            Q(student__admission_number__icontains=search)
        )

    # Build student credit map for invoices to avoid N+1 queries in template
    student_ids = list(qs.values_list('student_id', flat=True))
    credits_qs = StudentCredit.objects.filter(school=school, student_id__in=student_ids)
    credit_map = {c['student_id']: c['balance'] for c in credits_qs.values('student_id', 'balance')}

    context = {
        'invoices': qs.order_by('-created_at'),
        'status_filter': status_filter,
        'search': search,
        'billing_period': billing_period,
        'period_query': period_query_string(billing_period),
        'student_credit_map': credit_map,
        **_fee_capabilities(request, school, school_user),
    }
    return render(request, 'fees/invoice_list.html', context)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def create_invoice(request):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    if not _fee_capabilities(request, school, school_user)["can_bill"]:
        raise PermissionDenied("You do not have permission to create fee invoices.")
    billing_period = get_selected_billing_period(request, school)
    form = _scope_fee_form(FeeInvoiceForm(school=school, selected_period=billing_period), request, school)
    if request.method == 'POST':
        form = _scope_fee_form(FeeInvoiceForm(school=school, selected_period=billing_period, data=request.POST), request, school)
        if form.is_valid():
            invoice = form.save(commit=False)
            invoice.school = school
            invoice.created_by = school_user
            invoice.invoice_number = str(uuid.uuid4().int)[:8]
            invoice.balance = invoice.amount
            try:
                with transaction.atomic():
                    invoice.save()
            except ValidationError as exc:
                form.add_error(None, exc.messages)
        if form.is_valid():
            # Apply any available student credit to the newly created invoice
            invoice.apply_student_credit()
            messages.success(request, f'Invoice #{invoice.invoice_number} created.')
            log_activity(school, request.user, 'created invoice', 'FeeInvoice', invoice.pk, f"Created invoice #{invoice.invoice_number} for {invoice.student.user.get_full_name()}")
            return redirect('fees:invoice_detail', pk=invoice.pk)
    return render(request, 'fees/invoice_form.html', {'form': form, 'title': 'Create Invoice', 'billing_period': billing_period})


@login_required
def invoice_detail(request, pk):
    school = get_default_school()
    invoice = get_object_or_404(_accessible_invoices(request, school), pk=pk)
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    payments = invoice.payments.order_by('-payment_date')
    capabilities = _fee_capabilities(request, school, school_user)
    payment_form = FeePaymentForm()
    sc = StudentCredit.objects.filter(school=school, student=invoice.student).first()
    available_credit = sc.balance if sc else 0
    return render(request, 'fees/invoice_detail.html', {
        'invoice': invoice,
        'payments': payments,
        'school_user': school_user,
        'can_manage_fee_payments': capabilities['can_edit_fees'],
        'can_reverse_fee_payments': capabilities['can_approve_fees'],
        **capabilities,
        'payment_form': payment_form,
        'available_credit': available_credit,
        'can_apply_credit': capabilities['can_bill'] and not invoice.is_void and invoice.balance > 0 and available_credit > 0,
        'can_void_invoice': not invoice.is_void and not payments.filter(status__in=("confirmed", "pending")).exists(),
        'today': date.today(),
    })


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def record_payment(request, invoice_pk):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    if not _fee_capabilities(request, school, school_user)["can_bill"]:
        raise PermissionDenied("You do not have permission to record fee payments.")
    invoice = get_object_or_404(_accessible_invoices(request, school).filter(is_void=False), pk=invoice_pk)
    if request.method == 'POST':
        form = FeePaymentForm(data=request.POST)
        is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice = invoice
            payment.received_by = school_user
            payment.status = 'confirmed'
            from configcenter.services import get_effective_setting
            allow_partial = bool(get_effective_setting(
                key="fees.allow_partial_payments", school=school
            )[0])
            if not allow_partial and payment.amount < invoice.balance:
                error = "Partial fee payments are disabled. Record the full outstanding invoice balance."
                if is_ajax:
                    return JsonResponse({"ok": False, "message": error}, status=400)
                messages.error(request, error)
                return redirect('fees:invoice_detail', pk=invoice_pk)
            try:
                if _is_repeated_payment(
                    invoice, amount=payment.amount, currency=payment.currency, method=payment.method,
                    reference=payment.reference, payment_date=payment.payment_date,
                ):
                    raise ValidationError(REPEATED_PAYMENT_MESSAGE)
                payment.save()
            except ValidationError as exc:
                error = "Payment could not be recorded. " + " ".join(exc.messages)
                if is_ajax:
                    return JsonResponse({"ok": False, "message": error}, status=400)
                messages.error(request, error)
                return redirect('fees:invoice_detail', pk=invoice_pk)
            messages.success(request, f'Payment of {payment.currency} {payment.amount} recorded.')
            record_event(
                school=school, actor=request.user, action="create", module="fees",
                summary=f"Recorded payment of {payment.currency} {payment.amount} for invoice #{payment.invoice.invoice_number}",
                obj=payment, request=request,
                changes={"amount": payment.amount, "currency": payment.currency, "method": payment.method, "status": payment.status},
            )
            log_activity(school, request.user, 'recorded payment', 'FeePayment', payment.pk, f"Recorded payment of {payment.currency} {payment.amount} for invoice #{payment.invoice.invoice_number}")
            if is_ajax:
                invoice.refresh_from_db()
                return JsonResponse({
                    "ok": True,
                    "message": f"Payment of {payment.currency} {payment.amount} recorded.",
                    "payment": {
                        "id": payment.pk,
                        "date": timezone.localtime(payment.payment_date).strftime("%d %b %Y"),
                        "method": payment.get_method_display(),
                        "reference": payment.reference or "-",
                        "amount": str(payment.amount),
                        "currency": payment.currency,
                        "status": payment.get_status_display(),
                        "applied_amount": str(payment.applied_amount),
                    },
                    "amount_paid": str(invoice.amount_paid),
                    "balance": str(invoice.balance),
                    "invoice_status": invoice.get_status_display(),
                    "invoice_status_code": invoice.status,
                })
        else:
            error_messages = []
            for field, errors in form.errors.items():
                for error in errors:
                    error_messages.append(error if field == "__all__" else f"{field}: {error}")
            error = "Payment could not be recorded. " + "; ".join(error_messages)
            if is_ajax:
                return JsonResponse({"ok": False, "message": error}, status=400)
            messages.error(request, error)
    return redirect('fees:invoice_detail', pk=invoice_pk)


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def record_credit(request, invoice_pk):
    """Settle an open invoice from the student's stored overpayment credit."""
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    if not _fee_capabilities(request, school, school_user)["can_bill"]:
        raise PermissionDenied("You do not have permission to apply student fee credit.")
    invoice = get_object_or_404(_accessible_invoices(request, school).filter(is_void=False), pk=invoice_pk)
    paid_before = invoice.amount_paid
    invoice.apply_student_credit()
    applied = invoice.amount_paid - paid_before
    if applied > 0:
        record_event(
            school=school, actor=request.user, action="create", module="fees",
            summary=f"Applied {invoice.currency} {applied} student credit to invoice #{invoice.invoice_number}",
            obj=invoice, request=request, changes={"applied_credit": str(applied)},
        )
        messages.success(request, f"{invoice.currency} {applied} of student credit applied to this invoice.")
    else:
        messages.error(
            request,
            "No credit was applied. The student needs unused credit in this invoice's currency, and the invoice must still have a balance.",
        )
    return redirect('fees:invoice_detail', pk=invoice.pk)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def edit_payment(request, payment_pk):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    if not _fee_capabilities(request, school, school_user)["can_edit_fees"]:
        raise PermissionDenied("You do not have permission to edit fee payments.")
    payment = get_object_or_404(_accessible_payments(request, school), pk=payment_pk)
    if payment.invoice.is_void:
        messages.error(request, "Payments attached to a voided invoice are locked.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if payment.status == "reversed":
        messages.error(request, "Reversed payments are locked and cannot be edited.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if payment.is_credit_application:
        messages.error(request, "Applied student credit cannot be edited. Reverse it to return the credit to the student.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if request.method == 'POST':
        # Validating the form writes the submitted values onto `payment`, so keep
        # the stored record for the approval check and the audit trail.
        original = FeePayment.objects.get(pk=payment.pk)
        form = FeePaymentForm(data=request.POST, instance=payment)
        if form.is_valid():
            candidate = form.save(commit=False)
            if (
                candidate.payment_date and original.payment_date
                and timezone.localtime(candidate.payment_date).date()
                == timezone.localtime(original.payment_date).date()
            ):
                candidate.payment_date = original.payment_date
            if original.status == "confirmed":
                protected_fields_changed = (
                    candidate.amount != original.amount
                    or candidate.currency != original.currency
                    or candidate.method != original.method
                    or candidate.payment_date != original.payment_date
                )
                if protected_fields_changed:
                    from core.permissions import has_school_permission
                    if not has_school_permission(request.user, "fees", "approve", school):
                        messages.error(
                            request,
                            "Changing a confirmed payment requires the Fees approval permission. The original payment has not been changed.",
                        )
                        return redirect("fees:invoice_detail", pk=payment.invoice.pk)
            from configcenter.services import get_effective_setting
            allow_partial = bool(get_effective_setting(
                key="fees.allow_partial_payments", school=school
            )[0])
            outstanding_before_edit = payment.invoice.balance
            if original.status == "confirmed":
                outstanding_before_edit += original.applied_amount
            if (
                not allow_partial and candidate.status == "confirmed"
                and candidate.amount < outstanding_before_edit
            ):
                messages.error(
                    request,
                    "Partial fee payments are disabled. The edited payment must settle the full outstanding invoice balance."
                )
                return redirect('fees:invoice_detail', pk=payment.invoice.pk)
            before = {field: getattr(original, field, None) for field in ("amount", "currency", "method", "reference", "status")}
            payment = candidate
            payment.received_by = school_user
            try:
                payment.save()
            except ValidationError as exc:
                form.add_error(None, exc.messages)
                return render(request, 'fees/payment_form.html', {
                    'form': form, 'payment': original, 'title': 'Edit Payment',
                })
            payment.invoice.update_balance()
            after = {field: getattr(payment, field, None) for field in before}
            record_event(
                school=school, actor=request.user, action="update", module="fees",
                summary=f"Updated payment for invoice #{payment.invoice.invoice_number}",
                obj=payment, request=request,
                changes={field: {"before": str(before[field]) if before[field] is not None else None,
                                 "after": str(after[field]) if after[field] is not None else None}
                          for field in before},
            )
            messages.success(request, 'Payment updated successfully!')
            return redirect('fees:invoice_detail', pk=payment.invoice.pk)
    else:
        # Pre-fill form with existing payment data
        initial_data = {
            'amount': payment.amount,
            'currency': payment.currency,
            'method': payment.method,
            'reference': payment.reference,
            'payment_date': timezone.localtime(payment.payment_date).date() if payment.payment_date else None,
            'notes': payment.notes,
        }
        form = FeePaymentForm(initial=initial_data, instance=payment)
    return render(request, 'fees/payment_form.html', {
        'form': form,
        'payment': payment,
        'title': 'Edit Payment',
    })


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def reverse_payment(request, payment_pk):
    """Reverse a confirmed fee payment without deleting its audit history."""
    school = get_default_school()
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    from core.permissions import has_school_permission
    if not has_school_permission(request.user, "fees", "approve", school):
        messages.error(request, "You need the Fees approval permission to reverse payments.")
        return redirect("fees:invoice_list")
    payment = get_object_or_404(
        _accessible_payments(request, school),
        pk=payment_pk,
    )
    reason = (request.POST.get("reason") or "").strip()
    if len(reason) < 5:
        messages.error(request, "Enter a reversal reason of at least 5 characters.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if payment.status != "confirmed":
        messages.error(request, "Only confirmed payments can be reversed.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)

    with transaction.atomic():
        payment = FeePayment.objects.select_for_update().get(pk=payment.pk)
        if payment.status != "confirmed":
            messages.error(request, "This payment has already been changed.")
            return redirect("fees:invoice_detail", pk=payment.invoice_id)
        payment.status = "reversed"
        payment.reversed_by = school_user
        payment.reversed_at = timezone.now()
        payment.reversal_reason = reason
        try:
            payment.save()
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect("fees:invoice_detail", pk=payment.invoice_id)
        record_event(
            school=school, actor=request.user, action="update", module="fees",
            summary=f"Reversed payment for invoice #{payment.invoice.invoice_number}",
            obj=payment, request=request, reason=reason,
            changes={
                "status": {"before": "confirmed", "after": "reversed"},
                "amount": str(payment.amount),
                "reversal_reason": reason,
            },
        )
        log_activity(
            school, request.user, "reversed payment", "FeePayment", payment.pk,
            f"Reversed {payment.currency} {payment.amount} for invoice #{payment.invoice.invoice_number}. Reason: {reason}",
        )
    messages.success(request, "Payment reversed. The original payment record has been retained.")
    return redirect("fees:invoice_detail", pk=payment.invoice_id)


@login_required
def student_fee_statement(request, student_id):
    school = get_default_school()
    student = get_object_or_404(_accessible_students(request, school), id=student_id)
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if school_user and school_user.role == 'parent':
        from academics.models import ParentStudentLink
        if not ParentStudentLink.objects.filter(
            parent=school_user, student=student, student__school=school,
        ).exists():
            from django.http import Http404
            raise Http404("No fee statement is available for this student.")
    invoices = _accessible_invoices(request, school).filter(student=student, is_void=False).prefetch_related('payments')
    credit = StudentCredit.objects.filter(school=school, student=student).first()
    return render(request, 'fees/student_statement.html', {
        'student': student,
        'invoices': invoices,
        'currency_totals': _currency_totals(invoices),
        'payments': FeePayment.objects.filter(
            invoice__in=invoices, status='confirmed'
        ).select_related('invoice').order_by('-payment_date'),
        'available_credit': credit.balance if credit else 0,
        # Parents may open the statement only, not the invoice pages.
        'can_open_invoices': not (school_user and school_user.role == 'parent'),
        'school': school,
        'today': timezone.localdate(),
    })


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def bulk_invoice(request):
    """Generate invoices for one campus and fee structure at a time."""
    school = get_default_school()
    school_user = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    billing_period = get_selected_billing_period(request, school)
    structures = _accessible_fee_structures(request, school).select_related(
        "academic_year__campus", "term", "class_level"
    )
    from academics.models import ClassSection
    classes = ClassSection.objects.filter(
        school=school,
        campus__in=get_accessible_campuses(request.user, school),
    ).select_related("campus", "class_level")

    if request.method == 'POST':
        structure = get_object_or_404(
            structures, id=request.POST.get('fee_structure')
        )
        billing_campus = structure.academic_year.campus
        # Resolve term/year against this fee structure's campus calendar, not
        # the first active term in the school.
        billing_period = get_selected_billing_period(
            request, school, campus=billing_campus
        )
        selected_year = billing_period.get('academic_year') or structure.academic_year
        selected_term = billing_period.get('term') or structure.term
        billing_month = billing_year = None
        if billing_period['scope'] == 'month':
            billing_month, billing_year = billing_period['month'], billing_period['year']
        if structure.billing_cycle == 'termly' and structure.term:
            # A fee fixed to one term is always billed to that term.
            selected_year, selected_term = structure.academic_year, structure.term
        elif structure.billing_cycle == 'monthly':
            if not billing_month:
                messages.error(request, "This is a monthly fee. Choose the month to bill as the billing period first.")
                return redirect(request.get_full_path())
            if structure.month and structure.month != billing_month:
                messages.error(
                    request,
                    f"{structure.name} is charged in {structure.get_month_display()} only. Choose that month as the billing period."
                )
                return redirect(request.get_full_path())

        if selected_year and selected_year.campus_id != billing_campus.pk:
            messages.error(
                request,
                "The selected billing period belongs to a different campus than this fee structure."
            )
            return redirect(request.path)
        if selected_term and selected_term.academic_year_id != selected_year.pk:
            messages.error(
                request,
                "The selected term does not belong to the fee structure's academic year."
            )
            return redirect(request.path)

        class_id = request.POST.get('class_section')
        if class_id:
            class_section = get_object_or_404(classes, id=class_id)
            if class_section.campus_id != billing_campus.pk:
                messages.error(
                    request,
                    "You can only use this fee structure for a class at its own campus."
                )
                return redirect(request.path)
            if structure.class_level_id and class_section.class_level_id != structure.class_level_id:
                messages.error(
                    request,
                    "This fee structure is configured for a different class or grade level."
                )
                return redirect(request.path)
            students = _accessible_students(request, school).filter(
                current_class=class_section, is_active=True
            )
        else:
            students = _accessible_students(request, school).filter(is_active=True).filter(
                Q(current_class__campus=billing_campus)
                | Q(
                    current_class__isnull=True,
                    campus_enrollments__campus=billing_campus,
                    campus_enrollments__is_current=True,
                )
            ).distinct()
            if structure.class_level_id:
                students = students.filter(
                    current_class__class_level_id=structure.class_level_id
                )

        # What counts as "already billed": one invoice a month for monthly fees,
        # otherwise one a term (or one a year when no term applies).
        if structure.billing_cycle == 'monthly':
            billed = {'billing_month': billing_month, 'billing_year': billing_year}
        elif selected_term:
            billed = {'term': selected_term}
        else:
            billed = {'academic_year': selected_year}

        created = already_billed = 0
        with transaction.atomic():
            # Serialise billing runs for the same structure to reduce duplicate
            # invoices when two bursars submit the same batch concurrently.
            structure = FeeStructure.objects.select_for_update().get(pk=structure.pk)
            for student in students.select_related("current_class"):
                if student.current_class_id:
                    if student.current_class.campus_id != billing_campus.pk:
                        continue
                    if structure.class_level_id and student.current_class.class_level_id != structure.class_level_id:
                        continue
                elif structure.class_level_id:
                    # A class-level fee cannot be assigned without a current class.
                    continue

                if FeeInvoice.objects.filter(
                    student=student, fee_structure=structure, is_void=False, **billed
                ).exists():
                    already_billed += 1
                    continue

                try:
                    invoice = FeeInvoice.objects.create(
                        school=school,
                        student=student,
                        fee_structure=structure,
                        academic_year=selected_year,
                        term=selected_term,
                        billing_month=billing_month,
                        billing_year=billing_year,
                        invoice_number=str(uuid.uuid4().int)[:8],
                        amount=structure.amount,
                        currency=structure.currency,
                        due_date=structure.due_date,
                        balance=structure.amount,
                        created_by=school_user,
                    )
                except ValidationError as exc:
                    # The same problem (closed period, tax set-up) affects every student.
                    transaction.set_rollback(True)
                    messages.error(request, "No invoices were created. " + " ".join(exc.messages))
                    return redirect(request.get_full_path())
                invoice.apply_student_credit()
                created += 1

        if created:
            messages.success(
                request,
                f'{created} invoices created for {billing_campus.name}.'
                + (f' {already_billed} students were already billed.' if already_billed else '')
            )
        elif already_billed:
            messages.info(request, f'No new invoices: all {already_billed} eligible students are already billed for this period.')
        else:
            messages.warning(request, f'No invoices created: no active students at {billing_campus.name} match this fee and class.')
        return redirect(f"{reverse('fees:invoice_list')}?{period_query_string(billing_period)}")

    return render(request, 'fees/bulk_invoice.html', {
        'structures': structures, 'classes': classes, 'billing_period': billing_period,
    })

@login_required
@require_role(['admin', 'headmaster'])
def payment_config(request):
    school = get_default_school()
    config, _ = PaymentConfig.objects.get_or_create(school=school)
    form = PaymentConfigForm(instance=config)
    if request.method == 'POST':
        form = PaymentConfigForm(instance=config, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Payment settings saved.')
            return redirect('fees:payment_config')
    return render(request, 'fees/payment_config.html', {'form': form, 'config': config})


@login_required
def invoice_pdf(request, pk):
    """Generate PDF receipt for a paid invoice"""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT

    school = get_default_school()
    invoice = get_object_or_404(_accessible_invoices(request, school), pk=pk)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=2*cm, leftMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    story = []
    styles = getSampleStyleSheet()
    theme = colors.HexColor(school.theme_color or '#4F46E5')

    title_s = ParagraphStyle('T', parent=styles['Title'], fontSize=16, textColor=theme, alignment=1, spaceAfter=4)
    sub_s = ParagraphStyle('S', parent=styles['Normal'], fontSize=9, alignment=1, textColor=colors.HexColor('#6b7280'), spaceAfter=2)
    norm_s = ParagraphStyle('N', parent=styles['Normal'], fontSize=9)

    story.append(Paragraph(school.name.upper(), title_s))
    story.append(Paragraph(
        'VOIDED FEE INVOICE - NOT VALID FOR PAYMENT'
        if invoice.is_void else 'FEE INVOICE / RECEIPT',
        title_s,
    ))
    if invoice.is_void:
        from xml.sax.saxutils import escape
        story.append(Paragraph(
            f'<b>Voided:</b> {invoice.voided_at.strftime("%d %b %Y %H:%M") if invoice.voided_at else "Date not recorded"}',
            norm_s,
        ))
        if invoice.void_reason:
            story.append(Paragraph(f'<b>Void reason:</b> {escape(invoice.void_reason)}', norm_s))
        story.append(Spacer(1, 0.2*cm))
    story.append(HRFlowable(width='100%', thickness=1.5, color=theme))
    story.append(Spacer(1, 0.3*cm))

    sc = StudentCredit.objects.filter(school=school, student=invoice.student).first()
    available_credit = sc.balance if sc else 0

    data = [
        ['Invoice No:', invoice.invoice_number, 'Date:', str(invoice.issued_date)],
        ['Billing Period:', invoice.billing_period_label, 'Term:', invoice.term.name if invoice.term else '-'],
        ['Student:', invoice.student.user.get_full_name(), 'Admission:', invoice.student.admission_number],
        ['Amount:', f'{invoice.currency} {invoice.amount}', 'Paid:', f'{invoice.currency} {invoice.amount_paid}'],
        ['Balance:', f'{invoice.currency} {invoice.balance}', 'Status:', invoice.get_status_display()],
        ['Available Credit:', f'{invoice.currency} {available_credit}', '', ''],
    ]
    t = Table(data, colWidths=[3*cm, 6*cm, 3*cm, 6*cm])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f3f4f6')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#f3f4f6')),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
        ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e5e7eb')),
        ('PADDING', (0, 0), (-1, -1), 5),
    ]))
    story.append(t)
    story.append(Spacer(1, 0.3*cm))
    if invoice.tax_rate_id:
        tax_rows = [
            ['Fee breakdown', 'Amount'],
            ['Net fees', f'{invoice.currency} {invoice.net_amount:.2f}'],
            [f'{invoice.tax_rate.name} ({invoice.tax_rate.rate}%)', f'{invoice.currency} {invoice.tax_amount:.2f}'],
            ['Invoice total', f'{invoice.currency} {invoice.amount:.2f}'],
        ]
        tax_table = Table(tax_rows, colWidths=[11*cm, 7*cm])
        tax_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), theme),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('ALIGN', (1, 1), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('LINEABOVE', (0, -1), (-1, -1), 0.8, colors.HexColor('#9ca3af')),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('PADDING', (0, 0), (-1, -1), 5),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
        ]))
        story.append(tax_table)
        story.append(Spacer(1, 0.4*cm))

    payments = invoice.payments.filter(status='confirmed').order_by('-payment_date')
    if payments.exists():
        story.append(Paragraph('<b>Payment History</b>', norm_s))
        ph = [['Date', 'Method', 'Reference', 'Amount']]
        for p in payments:
            ph.append([str(timezone.localtime(p.payment_date).date()), p.get_method_display(), p.reference or '-', f'{p.currency} {p.amount}'])
        pt = Table(ph, colWidths=[3*cm, 4*cm, 5*cm, 6*cm])
        pt.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), theme),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOX', (0, 0), (-1, -1), 0.5, colors.HexColor('#d1d5db')),
            ('INNERGRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#e5e7eb')),
            ('PADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(pt)

    story.append(Spacer(1, 0.5*cm))
    footer_s = ParagraphStyle('F', parent=styles['Normal'], fontSize=7, textColor=colors.HexColor('#9ca3af'), alignment=1)
    story.append(Paragraph(f'Generated by AcademiaLink | {school.name}', footer_s))
    # Add contact details to footer
    contact_lines = []
    if getattr(school, 'address', None):
        contact_lines.append(school.address)
    if getattr(school, 'phone', None):
        contact_lines.append(f"Tel: {school.phone}")
    if getattr(school, 'email', None):
        contact_lines.append(f"Email: {school.email}")
    if getattr(school, 'website', None):
        contact_lines.append(f"Website: {school.website}")
    if contact_lines:
        story.append(Paragraph(' | '.join(contact_lines), footer_s))

    doc.build(story)
    buffer.seek(0)
    response = HttpResponse(buffer.read(), content_type='application/pdf')
    # Friendly filename including student name and invoice number
    student_name = invoice.student.user.get_full_name().replace(' ', '_') if invoice.student and invoice.student.user else 'student'
    filename = f"{student_name}_Invoice_{invoice.invoice_number}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
@require_role(['admin', 'headmaster'])
def invoice_list_fragment(request):
    """Return rendered HTML fragment of invoices filtered by status for AJAX/modal."""
    status = request.GET.get('status')
    search = (request.GET.get('search') or '').strip()
    school = get_default_school()
    qs = _accessible_invoices(request, school).filter(is_void=False).select_related('student__user', 'term')
    qs = filter_invoices_for_period(qs, get_selected_billing_period(request, school))
    if status == 'overdue':
        qs = qs.filter(status__in=['unpaid', 'partial', 'overdue'], due_date__lt=date.today())
    elif status:
        qs = qs.filter(status=status)
    if search:
        qs = qs.filter(
            Q(student__user__first_name__icontains=search) |
            Q(student__user__last_name__icontains=search) |
            Q(invoice_number__icontains=search) |
            Q(student__admission_number__icontains=search)
        )
    page_obj = Paginator(qs.order_by('-created_at'), 25).get_page(request.GET.get('page'))
    html = render_to_string(
        'fees/partials/invoice_fragment.html',
        {'invoices': page_obj.object_list, 'page_obj': page_obj}, request=request,
    )
    return JsonResponse({'ok': True, 'html': html})


@login_required
@require_role(['admin', 'headmaster'])
def invoice_detail_fragment(request, pk):
    """Return rendered HTML fragment for a single invoice (AJAX/modal).
    """
    school = get_default_school()
    invoice = get_object_or_404(_accessible_invoices(request, school), pk=pk)

    # Render detail fragment
    html = render_to_string('fees/partials/invoice_detail_fragment.html', {'inv': invoice}, request=request)
    return JsonResponse({'html': html})


@login_required
@require_role(['admin', 'headmaster'])
def run_generate_invoices(request):
    """Trigger the generate_monthly_invoices management command and return output.
    This endpoint is intended to be called via AJAX (POST) from the payment config page.
    """
    from django.views.decorators.http import require_POST
    from django.core.management import call_command
    import io

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'POST required'}, status=405)

    school = get_default_school()
    # Only allow users from the school with appropriate role (decorator handles role)
    out = io.StringIO()
    try:
        PaymentConfig.objects.get_or_create(school=school)
        # "Run now" bills the current month whatever the automatic schedule says.
        call_command('generate_monthly_invoices', f'--school={school.id}', '--now', stdout=out, stderr=out)
        return JsonResponse({'ok': True, 'output': out.getvalue()})
    except ValidationError as e:
        return JsonResponse({'ok': False, 'error': ' '.join(e.messages), 'output': out.getvalue()}, status=400)
    except Exception as e:
        return JsonResponse({'ok': False, 'error': str(e), 'output': out.getvalue()}, status=500)


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def void_and_replace_invoice(request, pk):
    """Void an invoice, normally with a corrected replacement. Expects POST with 'reason'."""
    school = get_default_school()
    inv = get_object_or_404(_accessible_invoices(request, school), pk=pk)
    school_user = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    from core.permissions import has_school_permission
    if not has_school_permission(request.user, "fees", "approve", school):
        return JsonResponse({'ok': False, 'error': 'You need the Fees approval permission to void invoices.'}, status=403)
    reason = request.POST.get('reason', '').strip()
    if len(reason) < 5:
        return JsonResponse({'ok': False, 'error': 'Enter a reason of at least 5 characters.'}, status=400)
    replace = request.POST.get('no_replacement') != 'on'
    try:
        amount = Decimal(request.POST['amount']).quantize(Decimal('0.01')) if request.POST.get('amount') else None
        due_date = date.fromisoformat(request.POST['due_date']) if request.POST.get('due_date') else None
    except (InvalidOperation, ValueError):
        return JsonResponse({'ok': False, 'error': 'Enter a valid corrected amount and due date.'}, status=400)
    try:
        with transaction.atomic():
            new_inv = inv.void_and_replace(
                school_user, reason=reason, replace=replace, amount=amount, due_date=due_date,
            )
            outcome = f"created replacement #{new_inv.invoice_number}" if new_inv else "did not replace it"
            record_event(
                school=school, actor=request.user, action="update", module="fees",
                summary=f"Voided invoice #{inv.invoice_number} and {outcome}",
                obj=inv, request=request, reason=reason,
                changes={"is_void": {"before": False, "after": True}, "replacement_invoice": new_inv.invoice_number if new_inv else None},
            )
            log_activity(school, request.user, 'voided invoice', 'FeeInvoice', inv.pk, f"Voided invoice #{inv.invoice_number} and {outcome}")
        return JsonResponse({
            'ok': True,
            'new_invoice_id': new_inv.pk if new_inv else None,
            'new_invoice_number': new_inv.invoice_number if new_inv else None,
        })
    except ValidationError as e:
        return JsonResponse({'ok': False, 'error': "; ".join(e.messages)}, status=400)
    except Exception:
        return JsonResponse({'ok': False, 'error': 'The invoice could not be voided. No replacement was created.'}, status=500)
