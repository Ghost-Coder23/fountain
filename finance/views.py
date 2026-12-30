from decimal import Decimal, InvalidOperation
from datetime import date, timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Sum, Q, F
from django.db.models.functions import ExtractMonth
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.forms import formset_factory
from core.utils import get_default_school
from schools.models import SchoolUser, CampusUserAssignment
from .models import Account, Journal, JournalEntry, JournalLine, BankReconciliation, BankReconciliationItem, Supplier, SupplierBill, SupplierPayment, AccountingPeriod, OpeningBalanceBatch, TaxConfiguration, TaxRate
from .forms import SimpleTransactionForm, AccountForm, JournalEntryForm, JournalLineForm, BankReconciliationForm, SupplierForm, SupplierBillForm, SupplierPaymentForm
from .services import CURRENCIES, REPORT_CURRENCIES, ensure_finance_setup, exclude_year_end_closing, post_entry, reverse_entry, post_supplier_bill, pay_supplier_bill, reverse_supplier_payment, reverse_supplier_bill, close_accounting_period, reopen_accounting_period, create_opening_balance_batch
from fees.models import FeeInvoice


def _context(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    if membership is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")
    return school, membership


def _can_manage(membership, user):
    return bool(user.is_superuser or (membership and membership.role in {"admin", "headmaster", "central_bursar"}))


def _can_record_basic(membership, user):
    return _can_manage(membership, user) or bool(
        membership and CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).exists()
    )


def _error_text(exc):
    return " ".join(exc.messages)


REPEATED_ENTRY_MESSAGE = (
    "An identical transaction was recorded a few seconds ago, so this one was not saved again. "
    "If it is a separate transaction, wait half a minute or give it its own reference."
)


def _is_repeated_entry(*, school, actor, source, description, reference, currency, entry_date, lines):
    """Catch a double-clicked or re-sent form."""
    def signature(rows):
        return sorted((account, debit, credit) for account, debit, credit in rows)
    wanted = signature(
        (line["account"].pk, Decimal(line.get("debit") or 0), Decimal(line.get("credit") or 0)) for line in lines
    )
    recent = JournalEntry.objects.filter(
        school=school, created_by=actor, source=source, description=description,
        reference=reference or "", currency=currency, entry_date=entry_date, status="posted",
        created_at__gte=timezone.now() - timedelta(seconds=30),
    )
    return any(signature(entry.lines.values_list("account_id", "debit", "credit")) == wanted for entry in recent)


def _campus_for_user(school, membership):
    if membership is None or membership.role == "central_bursar":
        return None
    assignment = CampusUserAssignment.objects.filter(school_user=membership, is_active=True).order_by("-is_primary", "campus__name").select_related("campus").first()
    return assignment.campus if assignment else school.campuses.filter(is_default=True, is_active=True).first()



@login_required
def opening_balances(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can import opening balances.")
    ensure_finance_setup(school)
    rows = [{"account": "", "debit": "", "credit": ""} for _ in range(8)]
    if request.method == "POST":
        posted = [request.POST.getlist(name) for name in ("account", "debit", "credit")]
        rows = [
            {"account": row[0], "debit": row[1], "credit": row[2]} for row in zip(*posted)
        ] or rows
        try:
            opening_date = date.fromisoformat(request.POST.get("opening_date", ""))
            currency = request.POST.get("currency", "USD").upper()
            note = request.POST.get("note", "").strip()
            account_ids = request.POST.getlist("account")
            debits = request.POST.getlist("debit")
            credits = request.POST.getlist("credit")
            lines = []
            for index, account_id in enumerate(account_ids):
                debit = debits[index] if index < len(debits) else "0"
                credit = credits[index] if index < len(credits) else "0"
                if not account_id and not debit and not credit:
                    continue
                if not account_id:
                    raise ValidationError("Choose an account for every populated opening-balance line.")
                account = Account.objects.get(pk=account_id, school=school)
                lines.append({"account": account, "debit": debit or "0", "credit": credit or "0"})
            batch = create_opening_balance_batch(
                school=school, opening_date=opening_date, currency=currency,
                lines=lines, actor=membership, note=note,
            )
            messages.success(request, f"Opening balances imported. Journal entry #{batch.journal_entry_id} is now posted and locked.")
            return redirect("finance:opening_balances")
        except (ValueError, InvalidOperation, Account.DoesNotExist, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if hasattr(exc, "messages") else "Check the date, accounts and amounts.")
    batches = OpeningBalanceBatch.objects.filter(school=school).select_related(
        "journal_entry", "created_by__user"
    )
    return render(request, "finance/opening_balances.html", {
        "school": school, "accounts": Account.objects.filter(
            school=school, is_active=True, account_type__in=("asset", "liability", "equity")
        ), "batches": batches, "rows": rows, "currencies": CURRENCIES,
        "opening_date": request.POST.get("opening_date") or timezone.localdate().isoformat(),
        "currency": request.POST.get("currency", "USD"), "note": request.POST.get("note", ""),
        "can_manage": _can_manage(membership, request.user),
    })


@login_required
def tax_settings(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can change tax settings.")
    accounts = ensure_finance_setup(school)
    config, _ = TaxConfiguration.objects.get_or_create(school=school)
    # Withholding tax cannot be posted on invoices or bills, so it is never a default.
    default_rates = TaxRate.objects.filter(school=school, is_active=True).exclude(treatment="withholding")
    if request.method == "POST":
        try:
            if request.POST.get("action") == "add_rate":
                name = request.POST.get("name", "").strip()
                code = request.POST.get("code", "").strip().upper()
                rate = Decimal(request.POST.get("rate", "0"))
                treatment = request.POST.get("treatment", "standard")
                if not name or not code:
                    raise ValidationError("Enter a tax name and unique code.")
                if TaxRate.objects.filter(school=school, code=code).exists():
                    raise ValidationError("A tax treatment with this code already exists.")
                TaxRate.objects.create(
                    school=school, name=name, code=code, rate=rate, treatment=treatment,
                    output_tax_account=accounts["2200"], input_tax_account=accounts["1200"],
                )
                messages.success(request, f"Tax treatment {code} was created.")
                return redirect("finance:tax_settings")
            if request.POST.get("action") == "toggle_rate":
                rate = get_object_or_404(TaxRate, pk=request.POST.get("rate_id") or 0, school=school)
                rate.is_active = not rate.is_active
                rate.save()
                messages.success(request, f"Tax treatment {rate.code} was {'reactivated' if rate.is_active else 'archived'}.")
                return redirect("finance:tax_settings")
            config.is_registered = request.POST.get("is_registered") == "on"
            config.tax_number = request.POST.get("tax_number", "").strip()
            config.basis = request.POST.get("basis", "accrual")
            sales_id = request.POST.get("default_sales_tax") or None
            purchase_id = request.POST.get("default_purchase_tax") or None
            config.default_sales_tax = default_rates.filter(pk=sales_id).first() if sales_id else None
            config.default_purchase_tax = default_rates.filter(pk=purchase_id).first() if purchase_id else None
            if config.basis not in {"accrual", "cash"}:
                raise ValidationError("Choose a valid tax accounting basis.")
            if config.basis == "cash" and (config.default_sales_tax or config.default_purchase_tax):
                raise ValidationError("Cash-basis tax posting is not available yet, so invoices and bills using a default tax would be refused. Choose accrual, or remove the default tax treatments.")
            config.save()
            messages.success(request, "School tax settings saved.")
            return redirect("finance:tax_settings")
        except (ValueError, InvalidOperation, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if hasattr(exc, "messages") else "Enter a valid tax rate.")
    return render(request, "finance/tax_settings.html", {
        "school": school, "config": config,
        "rates": TaxRate.objects.filter(school=school).select_related("output_tax_account", "input_tax_account"),
        "active_rates": default_rates,
        "today": timezone.localdate(),
    })


@login_required
def accounting_periods(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance administrators can manage accounting periods.")
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        period_type = request.POST.get("period_type", "monthly")
        try:
            start_date = date.fromisoformat(request.POST.get("start_date", ""))
            end_date = date.fromisoformat(request.POST.get("end_date", ""))
            if not name:
                raise ValidationError("Enter a name for this accounting period.")
            if period_type not in {"monthly", "quarterly", "annual", "custom"}:
                raise ValidationError("Choose a valid accounting period type.")
            period = AccountingPeriod(
                school=school, name=name, period_type=period_type,
                start_date=start_date, end_date=end_date,
                is_year_end=(period_type == "annual"),
            )
            period.save()
            messages.success(request, f"Accounting period {period.name} was created.")
            return redirect("finance:accounting_periods")
        except (ValueError, ValidationError) as exc:
            messages.error(request, "; ".join(exc.messages) if hasattr(exc, "messages") else "Enter valid period dates.")

    periods = AccountingPeriod.objects.filter(school=school).select_related(
        "closed_by", "reopened_by", "closing_entry",
    ).prefetch_related("closings__entry")
    return render(request, "finance/accounting_periods.html", {
        "school": school, "periods": periods,
        "can_reopen": bool(request.user.is_superuser or (membership and membership.role in {"admin", "headmaster"})),
        "today": timezone.localdate(),
    })


@login_required
@require_POST
def accounting_period_close(request, period_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("You are not authorised to close accounting periods.")
    period = get_object_or_404(AccountingPeriod, pk=period_id, school=school)
    try:
        close_accounting_period(period=period, actor=membership)
        messages.success(request, f"{period.name} has been closed.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    return redirect("finance:accounting_periods")


@login_required
@require_POST
def accounting_period_reopen(request, period_id):
    school, membership = _context(request)
    if not (request.user.is_superuser or (membership and membership.role in {"admin", "headmaster"})):
        raise PermissionDenied("Reopening a closed period requires school administrator approval.")
    period = get_object_or_404(AccountingPeriod, pk=period_id, school=school)
    reason = request.POST.get("reason", "").strip()
    if len(reason) < 5:
        messages.error(request, "Enter a reason of at least five characters to reopen this period.")
        return redirect("finance:accounting_periods")
    try:
        reopen_accounting_period(period=period, actor=membership, reason=reason)
        messages.success(request, f"{period.name} has been reopened. Its year-end closing journals were reversed where applicable.")
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    return redirect("finance:accounting_periods")


@login_required
def basic_dashboard(request):
    school, membership = _context(request)
    ensure_finance_setup(school)
    currency = request.GET.get("currency", "USD").upper()
    currencies = REPORT_CURRENCIES
    if currency not in currencies:
        currency = "USD"
    entries = JournalEntry.objects.filter(school=school, currency=currency, status__in=("posted", "reversed"))
    fee_invoices = FeeInvoice.objects.filter(school=school, currency=currency, is_void=False)
    if membership and membership.role not in {"admin", "headmaster", "central_bursar"}:
        assigned_campuses = CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).values_list("campus_id", flat=True)
        entries = entries.filter(campus_id__in=assigned_campuses)
        fee_invoices = fee_invoices.filter(student__current_class__campus_id__in=assigned_campuses)
    year_start = date(timezone.localdate().year, 1, 1)
    year_entries = entries.filter(entry_date__gte=year_start)
    lines = exclude_year_end_closing(JournalLine.objects.filter(entry__in=year_entries))
    income = lines.filter(account__account_type="income").aggregate(v=Sum("credit") - Sum("debit"))["v"] or Decimal("0")
    expenses = lines.filter(account__account_type="expense").aggregate(v=Sum("debit") - Sum("credit"))["v"] or Decimal("0")
    cash = lines.filter(account__is_cash_account=True).aggregate(v=Sum("debit")-Sum("credit"))["v"] or Decimal("0")
    monthly_totals = {
        row["month"]: row
        for row in lines.annotate(month=ExtractMonth("entry__entry_date")).values("month").annotate(
            income=Sum(F("credit") - F("debit"), filter=Q(account__account_type="income")),
            expenses=Sum(F("debit") - F("credit"), filter=Q(account__account_type="expense")),
        )
    }
    month_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    month_chart = []
    for month_number, month_label in enumerate(month_labels, 1):
        totals = monthly_totals.get(month_number, {})
        month_chart.append({
            "label": month_label,
            "income": totals.get("income") or Decimal("0.00"),
            "expenses": totals.get("expenses") or Decimal("0.00"),
        })
    chart_peak = max(
        [max(item["income"], item["expenses"]) for item in month_chart] or [Decimal("0.00")]
    )
    for item in month_chart:
        item["income_width"] = float(item["income"] / chart_peak * 100) if chart_peak else 0
        item["expenses_width"] = float(item["expenses"] / chart_peak * 100) if chart_peak else 0
    recent = entries.select_related("journal", "campus").prefetch_related("lines__account").order_by("-entry_date", "-id")[:8]
    fees_outstanding = fee_invoices.aggregate(v=Sum("balance"))["v"] or Decimal("0")
    unpaid_invoices = fee_invoices.filter(status__in=("unpaid", "partial", "overdue")).count()
    return render(request, "finance/basic_dashboard.html", {
        "school": school, "income": income, "expenses": expenses, "net": income-expenses,
        "cash_movement": cash, "month_chart": month_chart, "recent_entries": recent, "can_manage": _can_record_basic(membership, request.user),
        "year": timezone.localdate().year, "currency": currency, "currencies": currencies,
        "fees_outstanding": fees_outstanding, "unpaid_invoices": unpaid_invoices,
        "can_manage_finance": _can_manage(membership, request.user),
    })


@login_required
def simple_transaction(request):
    school, membership = _context(request)
    if not _can_record_basic(membership, request.user):
        raise PermissionDenied("You do not have permission to record financial transactions.")
    accounts = ensure_finance_setup(school)
    form = SimpleTransactionForm(school, request.POST or None, initial={"date": timezone.localdate(), "currency": "USD"})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        kind = data["kind"]
        payment = data["payment_account"]
        category = data["category_account"]
        if (kind == "income" and category.account_type != "income") or (kind == "expense" and category.account_type != "expense"):
            form.add_error("category_account", "Choose a category matching the transaction type.")
        else:
            journal = Journal.objects.get(school=school, code="CSH" if payment.code == "1000" else "BNK" if payment.code == "1010" else "GEN")
            amount = data["amount"]
            lines = ([{"account": payment, "debit": amount}, {"account": category, "credit": amount}]
                     if kind == "income" else [{"account": category, "debit": amount}, {"account": payment, "credit": amount}])
            try:
                if _is_repeated_entry(school=school, actor=membership, source=f"basic_{kind}", description=data["description"],
                                      reference=data["reference"], currency=data["currency"], entry_date=data["date"], lines=lines):
                    raise ValidationError(REPEATED_ENTRY_MESSAGE)
                post_entry(school=school, journal=journal, description=data["description"], currency=data["currency"],
                                   lines=lines, actor=membership, campus=_campus_for_user(school, membership), reference=data["reference"], source=f"basic_{kind}", entry_date=data["date"])
                messages.success(request, "Transaction recorded and posted successfully.")
                return redirect("finance:basic_dashboard")
            except ValidationError as exc:
                form.add_error(None, _error_text(exc))
    return render(request, "finance/transaction_form.html", {"form": form, "school": school})


@login_required
@require_POST
def basic_transaction_reverse(request, entry_id):
    """Correct a mistake recorded with the simple income/expense form."""
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can reverse transactions.")
    entry = get_object_or_404(JournalEntry, pk=entry_id, school=school, source__in=("basic_income", "basic_expense"))
    _reverse_with_reason(request, entry, membership)
    return redirect("finance:basic_transaction_detail", entry_id=entry.pk)


@login_required
def account_list(request, account_id=None):
    school, membership = _context(request)
    ensure_finance_setup(school)
    accounts = Account.objects.filter(school=school)
    editing = get_object_or_404(Account, pk=account_id, school=school) if account_id else None
    form = AccountForm(school, request.POST or None, instance=editing)
    if request.method == "POST":
        if not _can_manage(membership, request.user):
            raise PermissionDenied("Only authorised finance managers can change the chart of accounts.")
        if form.is_valid():
            account = form.save()
            messages.success(request, f"Account {account.code} was saved.")
            return redirect("finance:accounts")
    return render(request, "finance/accounts.html", {"accounts": accounts, "form": form, "editing": editing, "can_manage": _can_manage(membership, request.user), "school": school})


@login_required
def journal_list(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view full accounting records.")
    ensure_finance_setup(school)
    entries = JournalEntry.objects.filter(school=school).select_related("journal", "created_by__user")
    query = request.GET.get("q", "").strip()
    if query:
        entries = entries.filter(Q(description__icontains=query) | Q(reference__icontains=query) | Q(source__icontains=query.replace(" ", "_")))
    entries = Paginator(entries, 50).get_page(request.GET.get("page"))
    return render(request, "finance/journals.html", {"entries": entries, "query": query, "school": school, "can_manage": _can_manage(membership, request.user)})


@login_required
def journal_create(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can post journals.")
    ensure_finance_setup(school)
    LineFormSet = formset_factory(JournalLineForm, extra=4, max_num=20, validate_max=True)
    form = JournalEntryForm(school, request.POST or None, initial={"date": timezone.localdate(), "currency": "USD"})
    formset = LineFormSet(request.POST or None, form_kwargs={"school": school})
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        d = form.cleaned_data
        lines = []
        for line_form in formset:
            row = line_form.cleaned_data
            if not row:
                continue
            debit = row.get("debit") or Decimal("0")
            credit = row.get("credit") or Decimal("0")
            if debit or credit:
                lines.append({
                    "account": row["account"], "description": row.get("description", ""),
                    "debit": debit, "credit": credit,
                })
        try:
            if _is_repeated_entry(school=school, actor=membership, source="manual", description=d["description"],
                                  reference=d["reference"], currency=d["currency"], entry_date=d["date"], lines=lines):
                raise ValidationError(REPEATED_ENTRY_MESSAGE)
            post_entry(
                school=school, journal=d["journal"], description=d["description"],
                currency=d["currency"], reference=d["reference"], actor=membership,
                campus=_campus_for_user(school, membership), entry_date=d["date"],
                lines=lines,
            )
            messages.success(request, "Balanced journal entry posted. Posted entries are locked against editing.")
            return redirect("finance:journals")
        except ValidationError as exc:
            form.add_error(None, _error_text(exc))
    return render(request, "finance/journal_form.html", {
        "form": form, "formset": formset, "school": school,
    })


@login_required
def trial_balance(request):
    """Show cumulative debit/credit balances as at a selected accounting date."""
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view full accounting records.")
    ensure_finance_setup(school)
    currency = request.GET.get("currency", "USD").upper()
    if currency not in REPORT_CURRENCIES:
        currency = "USD"

    today = timezone.localdate()
    as_at_value = request.GET.get("as_at", today.isoformat()).strip()
    date_error = False
    try:
        as_at = date.fromisoformat(as_at_value)
    except (TypeError, ValueError):
        as_at = today
        as_at_value = today.isoformat()
        date_error = True

    # Include archived accounts when they still carry a balance. Omitting them
    # would make a historical trial balance incomplete after an account is retired.
    accounts = Account.objects.filter(school=school).order_by("code")
    rows, total_debit, total_credit = [], Decimal("0.00"), Decimal("0.00")
    for account in accounts:
        lines = JournalLine.objects.filter(
            account=account,
            entry__school=school,
            entry__currency=currency,
            entry__status__in=("posted", "reversed"),
            entry__entry_date__lte=as_at,
        )
        debit_total = lines.aggregate(value=Sum("debit"))["value"] or Decimal("0.00")
        credit_total = lines.aggregate(value=Sum("credit"))["value"] or Decimal("0.00")
        net_debit = debit_total - credit_total
        if net_debit >= 0:
            debit_balance, credit_balance = net_debit, Decimal("0.00")
        else:
            debit_balance, credit_balance = Decimal("0.00"), -net_debit
        if debit_balance or credit_balance:
            rows.append({
                "account": account,
                "debit": debit_balance,
                "credit": credit_balance,
            })
            total_debit += debit_balance
            total_credit += credit_balance

    difference = total_debit - total_credit
    return render(request, "finance/trial_balance.html", {
        "rows": rows,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "difference": difference,
        "is_balanced": difference == Decimal("0.00"),
        "school": school,
        "currency": currency,
        "as_at": as_at,
        "as_at_value": as_at_value,
        "currencies": REPORT_CURRENCIES,
        "date_error": date_error,
    })

@login_required
def ledger(request, account_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view full accounting records.")
    account = get_object_or_404(Account, pk=account_id, school=school)
    currency = request.GET.get("currency", "USD").upper()
    if currency not in REPORT_CURRENCIES:
        currency = "USD"
    lines = JournalLine.objects.filter(account=account, entry__currency=currency, entry__status__in=("posted", "reversed")).select_related("entry", "entry__journal").order_by("entry__entry_date", "id")
    balance = Decimal("0.00")
    rows = []
    for line in lines:
        balance += line.debit - line.credit
        rows.append({"line": line, "balance": balance})
    return render(request, "finance/ledger.html", {"account": account, "rows": rows, "school": school, "currency": currency, "currencies": REPORT_CURRENCIES})


@login_required
def financial_reports(request):
    """Period P&L and cumulative statement of financial position."""
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view full accounting records.")
    ensure_finance_setup(school)
    currency = request.GET.get("currency", "USD").upper()
    if currency not in REPORT_CURRENCIES:
        currency = "USD"
    today = timezone.localdate()
    date_error = False
    try:
        end_date = date.fromisoformat(request.GET.get("end", today.isoformat()))
    except (TypeError, ValueError):
        end_date = today
        date_error = True
    try:
        start_date = date.fromisoformat(request.GET.get("start", date(end_date.year, 1, 1).isoformat()))
    except (TypeError, ValueError):
        start_date = date(end_date.year, 1, 1)
        date_error = True
    if start_date > end_date:
        start_date = date(end_date.year, 1, 1)
        date_error = True
    # Keep inactive accounts in historical statements when they still have balances.
    accounts = Account.objects.filter(school=school).order_by("code")
    profit_loss, balance_sheet = [], []
    total_income = Decimal("0.00")
    total_expenses = Decimal("0.00")
    cash_movement = Decimal("0.00")
    total_assets = Decimal("0.00")
    total_liabilities = Decimal("0.00")
    statuses = ("posted", "reversed")
    for account in accounts:
        period_lines = exclude_year_end_closing(JournalLine.objects.filter(account=account, entry__school=school, entry__currency=currency, entry__status__in=statuses, entry__entry_date__gte=start_date, entry__entry_date__lte=end_date))
        totals = period_lines.aggregate(debit=Sum("debit"), credit=Sum("credit"))
        debit = totals["debit"] or Decimal("0.00")
        credit = totals["credit"] or Decimal("0.00")
        if account.account_type == "income":
            value = credit - debit
            if value:
                profit_loss.append({"account": account, "amount": value})
                total_income += value
        elif account.account_type == "expense":
            value = debit - credit
            if value:
                profit_loss.append({"account": account, "amount": -value})
                total_expenses += value
        if account.is_cash_account:
            cash_movement += debit - credit
        if account.account_type in ("asset", "liability", "equity"):
            cumulative = JournalLine.objects.filter(account=account, entry__school=school, entry__currency=currency, entry__status__in=statuses, entry__entry_date__lte=end_date).aggregate(debit=Sum("debit"), credit=Sum("credit"))
            dr = cumulative["debit"] or Decimal("0.00")
            cr = cumulative["credit"] or Decimal("0.00")
            value = dr - cr if account.account_type == "asset" else cr - dr
            if value:
                balance_sheet.append({"account": account, "amount": value})
                if account.account_type == "asset":
                    total_assets += value
                elif account.account_type == "liability":
                    total_liabilities += value
    # Unclosed income/expense accounts represent cumulative results since inception.
    results = JournalLine.objects.filter(entry__school=school, entry__currency=currency, entry__status__in=statuses, entry__entry_date__lte=end_date).aggregate(
        income_credit=Sum("credit", filter=Q(account__account_type="income")),
        income_debit=Sum("debit", filter=Q(account__account_type="income")),
        expense_debit=Sum("debit", filter=Q(account__account_type="expense")),
        expense_credit=Sum("credit", filter=Q(account__account_type="expense")),
    )
    accumulated_results = (results["income_credit"] or Decimal("0.00")) - (results["income_debit"] or Decimal("0.00")) - (results["expense_debit"] or Decimal("0.00")) + (results["expense_credit"] or Decimal("0.00"))
    net_profit = total_income - total_expenses
    equity_accounts = sum((row["amount"] for row in balance_sheet if row["account"].account_type == "equity"), Decimal("0.00"))
    total_equity = equity_accounts + accumulated_results
    balance_difference = total_assets - total_liabilities - total_equity
    context = {
        "school": school, "currency": currency, "currencies": REPORT_CURRENCIES, "start_date": start_date, "end_date": end_date,
        "date_error": date_error, "profit_loss": profit_loss, "balance_sheet": balance_sheet,
        "total_income": total_income, "total_expenses": total_expenses, "net_profit": net_profit,
        "cash_movement": cash_movement, "total_assets": total_assets, "total_liabilities": total_liabilities,
        "total_equity": total_equity, "equity_account_total": equity_accounts, "accumulated_results": accumulated_results,
        "balance_difference": balance_difference, "balance_sheet_balanced": balance_difference == Decimal("0.00"),
    }
    export_format = request.GET.get("format", "").lower()
    if export_format == "excel":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from django.http import HttpResponse
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Financial statements"
        sheet.append([school.name])
        sheet.append([f"Financial statements · {currency} · {start_date} to {end_date}"])
        sheet.append(["Profit & Loss"])
        sheet.append(["Account", "Type", "Amount"])
        for row in profit_loss:
            sheet.append([row["account"].name, row["account"].account_type.title(), float(row["amount"])])
        sheet.append(["Total income", "", float(total_income)])
        sheet.append(["Total expenses", "", float(total_expenses)])
        sheet.append(["Net profit / (loss)", "", float(net_profit)])
        sheet.append([])
        sheet.append(["Statement of Financial Position"])
        sheet.append(["Account", "Type", "Amount"])
        for row in balance_sheet:
            sheet.append([row["account"].name, row["account"].account_type.title(), float(row["amount"])])
        sheet.append(["Total assets", "", float(total_assets)])
        sheet.append(["Total liabilities", "", float(total_liabilities)])
        sheet.append(["Total equity", "", float(total_equity)])
        sheet.append(["Balance difference", "", float(balance_difference)])
        for row in sheet.iter_rows():
            if row and row[0].value == "Account":
                for cell in row:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="285B91")
        for column in sheet.columns:
            letter = column[0].column_letter
            sheet.column_dimensions[letter].width = min(max(max(len(str(c.value or "")) for c in column) + 2, 14), 42)
        output = __import__("io").BytesIO()
        workbook.save(output)
        output.seek(0)
        response = HttpResponse(output.read(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="financial-statements-{currency}-{end_date}.xlsx"'
        return response
    if export_format == "pdf":
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from django.http import HttpResponse
        output = __import__("io").BytesIO()
        doc = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=28, leftMargin=28, topMargin=28, bottomMargin=28)
        styles = getSampleStyleSheet()
        story = [Paragraph(school.name, styles["Title"]), Paragraph(f"Financial statements · {currency} · {start_date} to {end_date}", styles["Heading2"]), Spacer(1, 12)]
        pl_rows = [["Profit & Loss", "Type", "Amount"]]
        pl_rows += [[row["account"].name, row["account"].account_type.title(), f'{currency} {row["amount"]:,.2f}'] for row in profit_loss]
        pl_rows += [["Total income", "", f"{currency} {total_income:,.2f}"], ["Total expenses", "", f"{currency} {total_expenses:,.2f}"], ["Net profit / (loss)", "", f"{currency} {net_profit:,.2f}"]]
        bs_rows = [["Statement of Financial Position", "Type", "Amount"]]
        bs_rows += [[row["account"].name, row["account"].account_type.title(), f'{currency} {row["amount"]:,.2f}'] for row in balance_sheet]
        bs_rows += [["Total assets", "", f"{currency} {total_assets:,.2f}"], ["Total liabilities", "", f"{currency} {total_liabilities:,.2f}"], ["Total equity", "", f"{currency} {total_equity:,.2f}"], ["Balance difference", "", f"{currency} {balance_difference:,.2f}"]]
        for data in (pl_rows, bs_rows):
            table = Table(data, repeatRows=1, colWidths=[330, 150, 150])
            table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#285B91")), ("TEXTCOLOR", (0,0), (-1,0), colors.white), ("GRID", (0,0), (-1,-1), .25, colors.HexColor("#D8E0EA")), ("ALIGN", (-1,1), (-1,-1), "RIGHT"), ("FONTSIZE", (0,0), (-1,-1), 8), ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#F6F8FB")])]))
            story.extend([table, Spacer(1, 14)])
        doc.build(story)
        output.seek(0)
        response = HttpResponse(output.read(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="financial-statements-{currency}-{end_date}.pdf"'
        return response
    return render(request, "finance/financial_reports.html", context)

@login_required
def bank_reconciliation(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can reconcile bank and cash accounts.")
    today = timezone.localdate()
    first_day = today.replace(day=1)
    initial = {"period_start": first_day, "period_end": today, "currency": "USD"}
    form_data = request.POST if request.method == "POST" else request.GET if request.GET else None
    form = BankReconciliationForm(school, form_data, initial=initial)
    candidate_lines = JournalLine.objects.none()
    selected_ids = request.POST.getlist("line_ids") if request.method == "POST" else []
    reconciliations = BankReconciliation.objects.filter(school=school).select_related(
        "account", "reconciled_by__user"
    ).prefetch_related("items")[:15]

    if form.is_valid():
        data = form.cleaned_data
        account = data["account"]
        candidate_lines = JournalLine.objects.filter(
            account=account, entry__school=school, entry__currency=data["currency"],
            entry__status__in=("posted", "reversed"), entry__entry_date__gte=data["period_start"],
            entry__entry_date__lte=data["period_end"],
        ).exclude(pk__in=BankReconciliationItem.objects.values_list("journal_line_id", flat=True)).select_related(
            "entry", "entry__journal"
        ).order_by("entry__entry_date", "id")

        if request.method == "POST":
            ids = list(dict.fromkeys(selected_ids))
            selected = list(candidate_lines.filter(pk__in=ids))
            if len(selected) != len(ids):
                form.add_error(None, "One or more selected transactions are no longer available for reconciliation. Reload and try again.")
            else:
                movement = sum((line.debit - line.credit for line in selected), Decimal("0.00"))
                calculated = data["opening_balance"] + movement
                difference = data["statement_balance"] - calculated
                if difference != Decimal("0.00"):
                    form.add_error(None, f"The selected transactions do not balance to the bank statement. Difference remaining: {data['currency']} {difference:.2f}.")
                else:
                    with transaction.atomic():
                        reconciliation = BankReconciliation(
                            school=school, account=account, period_start=data["period_start"],
                            period_end=data["period_end"], currency=data["currency"],
                            opening_balance=data["opening_balance"], statement_balance=data["statement_balance"],
                            notes=data["notes"], created_by=membership, reconciled_by=membership,
                        )
                        reconciliation.full_clean()
                        reconciliation.save()
                        for line in selected:
                            BankReconciliationItem.objects.create(
                                reconciliation=reconciliation, journal_line=line,
                            )
                        from audittrail.services import record_event
                        record_event(
                            school=school, actor=request.user, module="accounting",
                            action="create", obj=reconciliation,
                            summary=f"Reconciled {account.name} for {data['period_start']} to {data['period_end']}",
                            changes={"currency": data["currency"], "opening_balance": str(data["opening_balance"]),
                                     "statement_balance": str(data["statement_balance"]),
                                     "matched_transactions": len(selected), "movement": str(movement)},
                            request=request,
                        )
                    messages.success(request, "Bank reconciliation completed. The selected ledger transactions are now locked as reconciled.")
                    return redirect("finance:bank_reconciliation")

    return render(request, "finance/bank_reconciliation.html", {
        "school": school, "form": form, "candidate_lines": candidate_lines,
        "selected_ids": [str(value) for value in selected_ids],
        "reconciliations": reconciliations,
    })


@login_required
def supplier_list(request, supplier_id=None):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can manage suppliers.")
    suppliers = Supplier.objects.filter(school=school)
    editing = get_object_or_404(Supplier, pk=supplier_id, school=school) if supplier_id else None
    form = SupplierForm(school, request.POST or None, instance=editing)
    if request.method == "POST" and form.is_valid():
        supplier = form.save()
        messages.success(request, f"Supplier {supplier.name} saved.")
        return redirect("finance:suppliers")
    return render(request, "finance/suppliers.html", {
        "school": school, "suppliers": suppliers, "form": form, "editing": editing,
    })


@login_required
def tax_report(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view tax reports.")
    today = timezone.localdate()
    try:
        start_date = date.fromisoformat(request.GET.get("start", f"{today.year}-01-01"))
        end_date = date.fromisoformat(request.GET.get("end", today.isoformat()))
        date_error = start_date > end_date
    except (TypeError, ValueError):
        start_date, end_date, date_error = date(today.year, 1, 1), today, True
    sales = FeeInvoice.objects.filter(
        school=school, is_void=False, issued_date__gte=start_date,
        issued_date__lte=end_date, tax_rate__isnull=False,
    ).select_related("tax_rate")
    purchases = SupplierBill.objects.filter(
        school=school, status__in=("posted", "partial", "paid"),
        issue_date__gte=start_date, issue_date__lte=end_date,
        tax_rate__isnull=False,
    ).select_related("tax_rate")
    def group_tax(rows, date_field):
        grouped = {}
        for row in rows:
            key = (row.currency, row.tax_rate.code, row.tax_rate.name, str(row.tax_rate.rate))
            item = grouped.setdefault(key, {
                "currency": row.currency, "code": row.tax_rate.code,
                "name": row.tax_rate.name, "rate": row.tax_rate.rate,
                "net": Decimal("0.00"), "tax": Decimal("0.00"), "gross": Decimal("0.00"),
                "documents": 0,
            })
            item["net"] += row.net_amount
            item["tax"] += row.tax_amount
            item["gross"] += row.amount
            item["documents"] += 1
        return sorted(grouped.values(), key=lambda item: (item["currency"], item["code"]))
    sales_rows = group_tax(sales, "issued_date")
    purchase_rows = group_tax(purchases, "issue_date")
    totals = {}
    for row in sales_rows:
        bucket = totals.setdefault(row["currency"], {"sales_tax": Decimal("0.00"), "purchase_tax": Decimal("0.00"), "net_tax": Decimal("0.00")})
        bucket["sales_tax"] += row["tax"]
    for row in purchase_rows:
        bucket = totals.setdefault(row["currency"], {"sales_tax": Decimal("0.00"), "purchase_tax": Decimal("0.00"), "net_tax": Decimal("0.00")})
        bucket["purchase_tax"] += row["tax"]
    # Reconcile source documents against posted movements in the VAT control accounts.
    output_account_ids = set(
        TaxRate.objects.filter(school=school, output_tax_account__isnull=False)
        .values_list("output_tax_account_id", flat=True)
    )
    input_account_ids = set(
        TaxRate.objects.filter(school=school, input_tax_account__isnull=False)
        .values_list("input_tax_account_id", flat=True)
    )
    control_account_ids = output_account_ids | input_account_ids
    ledger_rows = JournalLine.objects.filter(
        entry__school=school, entry__status__in=("posted", "reversed"),
        entry__entry_date__gte=start_date, entry__entry_date__lte=end_date,
        account_id__in=control_account_ids,
    ).values("entry__currency", "account_id").annotate(
        debit_total=Sum("debit"), credit_total=Sum("credit")
    )
    for row in ledger_rows:
        currency = row["entry__currency"]
        bucket = totals.setdefault(currency, {
            "sales_tax": Decimal("0.00"), "purchase_tax": Decimal("0.00"),
            "net_tax": Decimal("0.00"),
        })
        debit_total = row["debit_total"] or Decimal("0.00")
        credit_total = row["credit_total"] or Decimal("0.00")
        if row["account_id"] in output_account_ids:
            bucket["output_ledger"] = bucket.get("output_ledger", Decimal("0.00")) + credit_total - debit_total
        if row["account_id"] in input_account_ids:
            bucket["input_ledger"] = bucket.get("input_ledger", Decimal("0.00")) + debit_total - credit_total
    for bucket in totals.values():
        bucket.setdefault("output_ledger", Decimal("0.00"))
        bucket.setdefault("input_ledger", Decimal("0.00"))
        bucket["net_tax"] = bucket["sales_tax"] - bucket["purchase_tax"]
        bucket["ledger_net_tax"] = bucket["output_ledger"] - bucket["input_ledger"]
        bucket["output_variance"] = bucket["output_ledger"] - bucket["sales_tax"]
        bucket["input_variance"] = bucket["input_ledger"] - bucket["purchase_tax"]
        bucket["reconciled"] = (
            abs(bucket["output_variance"]) <= Decimal("0.01")
            and abs(bucket["input_variance"]) <= Decimal("0.01")
        )
    return render(request, "finance/tax_report.html", {
        "school": school, "start_date": start_date, "end_date": end_date,
        "date_error": date_error, "sales_rows": sales_rows,
        "purchase_rows": purchase_rows, "totals": totals,
        "sales_documents": sum(row["documents"] for row in sales_rows),
        "purchase_documents": sum(row["documents"] for row in purchase_rows),
    })


@login_required
def supplier_bills(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view supplier bills.")
    bills = SupplierBill.objects.filter(school=school).select_related("supplier", "expense_account")
    return render(request, "finance/supplier_bills.html", {
        "school": school, "bills": bills, "can_manage": _can_manage(membership, request.user),
    })


@login_required
def supplier_bill_create(request):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can enter supplier bills.")
    ensure_finance_setup(school)
    form = SupplierBillForm(school, request.POST or None, initial={
        "issue_date": timezone.localdate(), "currency": "USD",
    })
    if request.method == "POST" and form.is_valid():
        bill = form.save(commit=False)
        bill.created_by = membership
        try:
            with transaction.atomic():
                bill.full_clean()
                bill.save()
                post_supplier_bill(bill=bill, actor=membership, campus=_campus_for_user(school, membership))
            messages.success(request, "Supplier bill posted to Accounts Payable.")
            return redirect("finance:supplier_bill_detail", bill_id=bill.pk)
        except ValidationError as exc:
            form.add_error(None, _error_text(exc))
    return render(request, "finance/supplier_bill_form.html", {"school": school, "form": form})


@login_required
def supplier_bill_detail(request, bill_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view supplier bill details.")
    bill = get_object_or_404(
        SupplierBill.objects.select_related("supplier", "expense_account", "journal_entry"),
        pk=bill_id, school=school,
    )
    payment_form = SupplierPaymentForm(school, initial={"payment_date": timezone.localdate()})
    return render(request, "finance/supplier_bill_detail.html", {
        "school": school, "bill": bill, "payment_form": payment_form,
        "can_manage": _can_manage(membership, request.user),
    })


@login_required
@require_POST
def supplier_payment_create(request, bill_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can pay supplier bills.")
    bill = get_object_or_404(SupplierBill, pk=bill_id, school=school)
    form = SupplierPaymentForm(school, request.POST)
    if form.is_valid():
        data = form.cleaned_data
        try:
            if bill.payments.filter(
                status="confirmed", amount=data["amount"], payment_account=data["payment_account"],
                payment_date=data["payment_date"], reference=data["reference"],
                created_at__gte=timezone.now() - timedelta(seconds=30),
            ).exists():
                raise ValidationError(REPEATED_ENTRY_MESSAGE)
            pay_supplier_bill(
                bill=bill, amount=data["amount"], payment_account=data["payment_account"],
                payment_date=data["payment_date"], actor=membership, reference=data["reference"],
            )
            messages.success(request, "Supplier payment recorded and posted.")
        except ValidationError as exc:
            messages.error(request, _error_text(exc))
    else:
        messages.error(request, "Payment not recorded. " + " ".join(
            f"{form.fields[name].label or name.replace('_', ' ').capitalize()}: {' '.join(errors)}" for name, errors in form.errors.items()
        ))
    return redirect("finance:supplier_bill_detail", bill_id=bill.pk)


@login_required
@require_POST
def supplier_payment_reverse(request, payment_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can reverse supplier payments.")
    payment = get_object_or_404(SupplierPayment, pk=payment_id, school=school, status="confirmed")
    reason = request.POST.get("reason", "").strip()
    if len(reason) < 5:
        messages.error(request, "Provide a reason of at least five characters.")
    else:
        try:
            reverse_supplier_payment(payment=payment, actor=membership, reason=reason)
            messages.success(request, "Supplier payment reversed.")
        except ValidationError as exc:
            messages.error(request, _error_text(exc))
    return redirect("finance:supplier_bill_detail", bill_id=payment.bill_id)


@login_required
@require_POST
def supplier_bill_reverse(request, bill_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can reverse supplier bills.")
    bill = get_object_or_404(SupplierBill, pk=bill_id, school=school)
    reason = request.POST.get("reason", "").strip()
    if len(reason) < 5:
        messages.error(request, "Provide a reason of at least five characters.")
    else:
        try:
            reverse_supplier_bill(bill=bill, actor=membership, reason=reason)
            messages.success(request, "Supplier bill reversed.")
        except ValidationError as exc:
            messages.error(request, _error_text(exc))
    return redirect("finance:supplier_bill_detail", bill_id=bill.pk)


def _reverse_with_reason(request, entry, membership):
    reason = request.POST.get("reason", "").strip()
    if len(reason) < 5:
        messages.error(request, "Please provide a clear reason of at least five characters.")
        return
    try:
        reverse_entry(entry=entry, actor=membership, reason=reason)
        messages.success(request, "Entry reversed with a matching audit trail.")
    except ValidationError as exc:
        messages.error(request, _error_text(exc))


@login_required
@require_POST
def reverse(request, entry_id):
    school, membership = _context(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can reverse entries.")
    entry = get_object_or_404(JournalEntry, pk=entry_id, school=school)
    if entry.correction_hint:
        messages.error(request, f"This entry was created by another screen. To correct it, {entry.correction_hint}.")
    else:
        _reverse_with_reason(request, entry, membership)
    return redirect("finance:journals")
