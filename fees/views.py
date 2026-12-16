from core.utils import get_default_school
from audittrail.services import record_event
from core.utils_api import api_error, api_ok
"""
Fees views - Fee structures, invoices, payments
"""
import uuid
from datetime import date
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
    total_invoiced = invoices_for_period.aggregate(t=Sum('amount'))['t'] or 0
    total_paid = FeePayment.objects.filter(
        invoice__in=invoices_for_period, status='confirmed'
    ).aggregate(t=Sum('applied_amount'))['t'] or 0
    total_outstanding = total_invoiced - total_paid

    # Expense Stats
    expenses_for_period = Expense.objects.filter(school=school) if _finance_manager(request, school) else Expense.objects.none()
    if billing_period.get('start') and billing_period.get('end'):
        expenses_for_period = expenses_for_period.filter(date__gte=billing_period['start'], date__lte=billing_period['end'])
    total_expenses = expenses_for_period.aggregate(t=Sum('amount'))['t'] or 0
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
                exp.save()
                messages.success(request, 'Expense recorded.')
                log_activity(school, request.user, 'recorded expense', 'Expense', exp.pk, f"Recorded expense {exp.currency} {exp.amount} for {exp.category.name}")
                return redirect('fees:expense_list')
                
    context = {
        'expenses': expenses,
        'categories': categories,
        'cat_form': cat_form,
        'exp_form': exp_form,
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
                        # Try to find an existing unpaid/partial invoice for this structure
                        invoice_lookup = FeeInvoice.objects.filter(
                            student=student, 
                            fee_structure=structure,
                            status__in=['unpaid', 'partial', 'overdue']
                        )
                        if billing_month and billing_year:
                            invoice_lookup = invoice_lookup.filter(billing_month=billing_month, billing_year=billing_year)
                        else:
                            invoice_lookup = invoice_lookup.filter(term=term, billing_month__isnull=True)
                        invoice = invoice_lookup.first()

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
                            due_date=timezone.now().date(),
                            notes=f"Auto-generated for quick payment: {notes}",
                            created_by=school_user,
                        )
                        # Apply any available student credit to the newly created invoice
                        try:
                            invoice.apply_student_credit()
                        except Exception:
                            pass

                    from configcenter.services import get_effective_setting
                    allow_partial = bool(get_effective_setting(
                        key="fees.allow_partial_payments", school=school
                    )[0])
                    if not allow_partial and amount < invoice.balance:
                        raise ValueError(
                            "Partial fee payments are disabled. Record the full outstanding invoice balance."
                        )

                    # 2. Record Payment
                    # Convert date to datetime
                    import pytz
                    from datetime import time, datetime
                    tz = pytz.timezone('Africa/Harare')
                    dt = tz.localize(datetime.combine(payment_date, time(12, 0)))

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
            except Exception as e:
                messages.error(request, f'Error recording payment: {str(e)}')

    return render(request, 'fees/quick_payment.html', {'form': form, 'billing_period': billing_period})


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
    return render(request, 'fees/fee_structure_list.html', {'structures': structures, 'form': form})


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
        structure_name = structure.name
        structure.delete()
        messages.success(request, 'Fee structure deleted.')
        log_activity(school, request.user, 'deleted fee structure', 'FeeStructure', structure.pk, f"Deleted fee structure {structure_name}")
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

    if school_user and school_user.role == 'parent':
        qs = qs.filter(student__parent_email=request.user.email)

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
    }
    return render(request, 'fees/invoice_list.html', context)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def create_invoice(request):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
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
            invoice.save()
            # Apply any available student credit to the newly created invoice
            try:
                invoice.apply_student_credit()
            except Exception:
                pass
            messages.success(request, f'Invoice #{invoice.invoice_number} created.')
            log_activity(school, request.user, 'created invoice', 'FeeInvoice', invoice.pk, f"Created invoice #{invoice.invoice_number} for {invoice.student.user.get_full_name()}")
            return redirect('fees:invoice_detail', pk=invoice.pk)
    return render(request, 'fees/invoice_form.html', {'form': form, 'title': 'Create Invoice', 'billing_period': billing_period})


@login_required
def invoice_detail(request, pk):
    school = get_default_school()
    invoice = get_object_or_404(_accessible_invoices(request, school), pk=pk)
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    if school_user and school_user.role == 'parent' and invoice.student.parent_email != request.user.email:
        messages.error(request, "You can only view invoices for your own children.")
        return redirect('dashboard')
    payments = invoice.payments.order_by('-payment_date')
    from core.permissions import has_school_permission
    can_manage_fee_payments = bool(
        school_user and (
            school_user.role in {"admin", "headmaster", "secretary", "central_bursar"}
            or CampusUserAssignment.objects.filter(
                school_user=school_user, is_active=True, role="bursar"
            ).exists()
        )
    )
    can_reverse_fee_payments = has_school_permission(request.user, "fees", "approve", school)
    payment_form = FeePaymentForm()
    sc = StudentCredit.objects.filter(school=school, student=invoice.student).first()
    available_credit = sc.balance if sc else 0
    return render(request, 'fees/invoice_detail.html', {
        'invoice': invoice,
        'payments': payments,
        'school_user': school_user,
        'can_manage_fee_payments': can_manage_fee_payments,
        'can_reverse_fee_payments': can_reverse_fee_payments,
        'payment_form': payment_form,
        'available_credit': available_credit,
        'can_void_invoice': not invoice.is_void and not payments.filter(status__in=("confirmed", "pending")).exists(),
        'today': date.today(),
    })


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def record_payment(request, invoice_pk):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    invoice = get_object_or_404(_accessible_invoices(request, school).filter(is_void=False), pk=invoice_pk)
    if request.method == 'POST':
        payment_date_str = request.POST.get('payment_date')
        if payment_date_str:
            payment_date_str += ':00'  # Ensure seconds for datetime-local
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
            payment.save()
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
                    error_messages.append(f"{field}: {error}")
            error = "Payment could not be recorded. " + "; ".join(error_messages)
            if is_ajax:
                return JsonResponse({"ok": False, "message": error}, status=400)
            messages.error(request, error)
    return redirect('fees:invoice_detail', pk=invoice_pk)


@login_required
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def edit_payment(request, payment_pk):
    school = get_default_school()
    school_user = SchoolUser.objects.filter(user=request.user, school=school).first()
    payment = get_object_or_404(_accessible_payments(request, school), pk=payment_pk)
    if payment.invoice.is_void:
        messages.error(request, "Payments attached to a voided invoice are locked.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if payment.status == "reversed":
        messages.error(request, "Reversed payments are locked and cannot be edited.")
        return redirect("fees:invoice_detail", pk=payment.invoice_id)
    if request.method == 'POST':
        form = FeePaymentForm(data=request.POST, instance=payment)
        if form.is_valid():
            candidate = form.save(commit=False)
            if payment.status == "confirmed":
                protected_fields_changed = (
                    candidate.amount != payment.amount
                    or candidate.currency != payment.currency
                    or candidate.method != payment.method
                    or (
                        candidate.payment_date and payment.payment_date
                        and timezone.localtime(candidate.payment_date).date()
                        != timezone.localtime(payment.payment_date).date()
                    )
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
            if payment.status == "confirmed":
                outstanding_before_edit += payment.applied_amount
            if (
                not allow_partial and candidate.status == "confirmed"
                and candidate.amount < outstanding_before_edit
            ):
                messages.error(
                    request,
                    "Partial fee payments are disabled. The edited payment must settle the full outstanding invoice balance."
                )
                return redirect('fees:invoice_detail', pk=payment.invoice.pk)
            before = {field: getattr(payment, field, None) for field in ("amount", "currency", "method", "reference", "status")}
            payment = candidate
            payment.received_by = school_user
            payment.save()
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
            'payment_date': payment.payment_date.date() if payment.payment_date else None,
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
    total_owed = invoices.aggregate(t=Sum('amount'))['t'] or 0
    # Calculate paid amount by summing confirmed payments directly
    total_paid = FeePayment.objects.filter(
        invoice__in=invoices, status='confirmed'
    ).aggregate(t=Sum('applied_amount'))['t'] or 0
    return render(request, 'fees/student_statement.html', {
        'student': student,
        'invoices': invoices,
        'total_owed': total_owed,
        'total_paid': total_paid,
        'balance': total_owed - total_paid,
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

        created = 0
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

                if structure.billing_cycle == 'monthly' and structure.month:
                    invoice_exists = FeeInvoice.objects.filter(
                        student=student, fee_structure=structure, is_void=False,
                        billing_month=billing_period['month'] if billing_period['scope'] == 'month' else structure.month,
                        billing_year=billing_period['year'] if billing_period['scope'] == 'month' else structure.academic_year.start_date.year,
                    ).exists()
                elif structure.billing_cycle == 'termly' and structure.term:
                    invoice_exists = FeeInvoice.objects.filter(
                        student=student, fee_structure=structure, is_void=False,
                        term=billing_period.get('term') or structure.term,
                    ).exists()
                else:
                    invoice_exists = FeeInvoice.objects.filter(
                        student=student, fee_structure=structure, is_void=False
                    ).exists()

                if invoice_exists:
                    continue

                invoice = FeeInvoice.objects.create(
                    school=school,
                    student=student,
                    fee_structure=structure,
                    academic_year=selected_year,
                    term=selected_term,
                    billing_month=billing_period['month'] if billing_period['scope'] == 'month' else None,
                    billing_year=billing_period['year'] if billing_period['scope'] == 'month' else None,
                    invoice_number=str(uuid.uuid4().int)[:8],
                    amount=structure.amount,
                    currency=structure.currency,
                    due_date=structure.due_date,
                    balance=structure.amount,
                    created_by=school_user,
                )
                try:
                    invoice.apply_student_credit()
                except Exception:
                    # Credit application is a separate ledger workflow; an
                    # invoice must not disappear because a credit could not apply.
                    pass
                created += 1

        messages.success(
            request,
            f'{created} invoices created for {billing_campus.name}.'
        )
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
            ph.append([str(p.payment_date.date()), p.get_method_display(), p.reference or '-', f'{p.currency} {p.amount}'])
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
@require_role(['headmaster'])
def invoice_list_fragment(request):
    """Return rendered HTML fragment of invoices filtered by status for AJAX/modal."""
    if not request.is_ajax() and request.headers.get('accept','').find('application/json') == -1:
        return api_error('AJAX request expected', status=400)
    status = request.GET.get('status')
    school = get_default_school()
    qs = _accessible_invoices(request, school)
    if status:
        qs = qs.filter(status=status)
    html = render_to_string('fees/_invoice_list_fragment.html', {'invoices': qs[:50]})
    return api_ok({'html': html})


@login_required
@require_role(['headmaster'])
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
        # call_command will run the management command for all schools; our command accepts --school-id optionally
        # If the command supports a school argument, pass it. Otherwise it will run for all.
        try:
            # Prefer passing school id if supported
            call_command('generate_monthly_invoices', f'--school={school.id}', stdout=out, stderr=out)
        except TypeError:
            # Fallback: call without school arg
            call_command('generate_monthly_invoices', stdout=out, stderr=out)
        return JsonResponse({'ok': True, 'output': out.getvalue()})
    except Exception as e:
        return JsonResponse({'ok': False, 'error': str(e), 'output': out.getvalue()}, status=500)


@login_required
@require_POST
@require_role(['admin', 'headmaster', 'secretary', 'central_bursar'])
def void_and_replace_invoice(request, pk):
    """Void an invoice and create a replacement. Expects POST with 'reason'."""
    school = get_default_school()
    inv = get_object_or_404(_accessible_invoices(request, school), pk=pk)
    school_user = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    from core.permissions import has_school_permission
    if not has_school_permission(request.user, "fees", "approve", school):
        return JsonResponse({'ok': False, 'error': 'You need the Fees approval permission to void invoices.'}, status=403)
    reason = request.POST.get('reason', '').strip()
    if len(reason) < 5:
        return JsonResponse({'ok': False, 'error': 'Enter a reason of at least 5 characters.'}, status=400)
    try:
        with transaction.atomic():
            new_inv = inv.void_and_replace(school_user, reason=reason)
            record_event(
                school=school, actor=request.user, action="update", module="fees",
                summary=f"Voided invoice #{inv.invoice_number} and created replacement #{new_inv.invoice_number}",
                obj=inv, request=request, reason=reason,
                changes={"is_void": {"before": False, "after": True}, "replacement_invoice": new_inv.invoice_number},
            )
            log_activity(school, request.user, 'voided invoice', 'FeeInvoice', inv.pk, f"Voided invoice #{inv.invoice_number} and created replacement #{new_inv.invoice_number}")
        return JsonResponse({'ok': True, 'new_invoice_id': new_inv.pk, 'new_invoice_number': new_inv.invoice_number})
    except ValidationError as e:
        return JsonResponse({'ok': False, 'error': "; ".join(e.messages)}, status=400)
    except Exception:
        return JsonResponse({'ok': False, 'error': 'The invoice could not be voided. No replacement was created.'}, status=500)
