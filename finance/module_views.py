"""Module landing pages and simple cashbook views for Finance."""
from datetime import date
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from core.utils import get_default_school
from schools.models import SchoolUser, CampusUserAssignment
from .models import Account, JournalEntry, JournalLine, SupplierBill
from .services import CURRENCIES, ensure_finance_setup, exclude_year_end_closing
from fees.models import FeeInvoice


def _school_membership(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school workspace is configured.")
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None and not request.user.is_superuser:
        raise PermissionDenied("You are not an active member of this school.")
    return school, membership


def _can_manage(membership, user):
    return bool(user.is_superuser or (
        membership and membership.role in {"admin", "headmaster", "central_bursar"}
    ))


def _can_record_basic(membership, user):
    return _can_manage(membership, user) or bool(
        membership and CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).exists()
    )


def _currency(request):
    currency = request.GET.get("currency", "USD").upper()
    return currency if currency in CURRENCIES else "USD"


@login_required
def basic_transactions(request):
    """A plain-language cashbook; does not require the Full Accounting module."""
    school, membership = _school_membership(request)
    currency = _currency(request)
    entries = JournalEntry.objects.filter(
        school=school, currency=currency, status__in=("posted", "reversed")
    ).select_related("journal", "campus").prefetch_related("lines__account").annotate(
        cash_in=Sum("lines__debit", filter=Q(lines__account__is_cash_account=True)),
        cash_out=Sum("lines__credit", filter=Q(lines__account__is_cash_account=True)),
    )
    if membership and membership.role not in {"admin", "headmaster", "central_bursar"}:
        assigned_campuses = list(CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).values_list("campus_id", flat=True))
        if assigned_campuses:
            entries = entries.filter(campus_id__in=assigned_campuses)
        else:
            entries = entries.none()

    kind = request.GET.get("kind", "all")
    if kind not in {"all", "money_in", "money_out", "fees"}:
        kind = "all"
    if kind == "money_in":
        entries = entries.filter(status="posted", cash_in__gt=0)
    elif kind == "money_out":
        entries = entries.filter(status="posted", cash_out__gt=0)
    elif kind == "fees":
        entries = entries.filter(source__in=("fee_invoice", "fee_payment"))

    query = request.GET.get("q", "").strip()
    if query:
        entries = entries.filter(
            Q(description__icontains=query)
            | Q(reference__icontains=query)
            | Q(source__icontains=query)
        )

    start_value = request.GET.get("start", "").strip()
    end_value = request.GET.get("end", "").strip()
    start_date = end_date = None
    try:
        start_date = date.fromisoformat(start_value) if start_value else None
    except ValueError:
        start_value = ""
    try:
        end_date = date.fromisoformat(end_value) if end_value else None
    except ValueError:
        end_value = ""
    if start_date:
        entries = entries.filter(entry_date__gte=start_date)
    if end_date:
        entries = entries.filter(entry_date__lte=end_date)

    date_error = bool(start_date and end_date and start_date > end_date)
    if date_error:
        entries = entries.none()
    page = Paginator(entries.order_by("-entry_date", "-id"), 25).get_page(
        request.GET.get("page")
    )
    return render(request, "finance/basic_transactions.html", {
        "school": school,
        "entries": page,
        "currency": currency,
        "currencies": CURRENCIES,
        "kind": kind,
        "query": query,
        "start": start_value,
        "end": end_value,
        "date_error": date_error,
        "can_manage": _can_record_basic(membership, request.user),
    })


@login_required
def basic_transaction_detail(request, entry_id):
    school, membership = _school_membership(request)
    entry = JournalEntry.objects.filter(
        school=school, pk=entry_id, status__in=("posted", "reversed")
    ).select_related("journal", "campus", "created_by__user").prefetch_related(
        "lines__account", "reversal_entries"
    ).first()
    if entry is None:
        from django.http import Http404
        raise Http404("Transaction not found.")
    if membership and membership.role not in {"admin", "headmaster", "central_bursar"}:
        assigned = set(CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).values_list("campus_id", flat=True))
        if entry.campus_id not in assigned:
            raise PermissionDenied("You cannot view transactions for this campus.")
    return render(request, "finance/basic_transaction_detail.html", {
        "school": school, "entry": entry,
        "lines": entry.lines.select_related("account").all(),
        "can_manage": _can_manage(membership, request.user),
        "can_reverse": _can_manage(membership, request.user) and entry.status == "posted"
        and entry.source in ("basic_income", "basic_expense"),
    })


@login_required
def journal_detail(request, entry_id):
    """The lines of any ledger entry, for users working in Full Accounting."""
    school, membership = _school_membership(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view full accounting records.")
    entry = get_object_or_404(
        JournalEntry.objects.select_related("journal", "campus", "created_by__user").prefetch_related("reversal_entries"),
        pk=entry_id, school=school,
    )
    return render(request, "finance/basic_transaction_detail.html", {
        "school": school, "entry": entry, "full_accounting": True,
        "lines": entry.lines.select_related("account"), "can_manage": True,
    })


@login_required
def accounting_dashboard(request):
    """Professional accounting landing page with a quick view of the ledger."""
    school, membership = _school_membership(request)
    if not _can_manage(membership, request.user):
        raise PermissionDenied("Only authorised finance managers can view the full accounting dashboard.")
    accounts = ensure_finance_setup(school)
    currency = _currency(request)
    today = timezone.localdate()
    year_start = date(today.year, 1, 1)
    entries = JournalEntry.objects.filter(
        school=school, currency=currency, status__in=("posted", "reversed")
    )
    period_entries = entries.filter(entry_date__gte=year_start, entry_date__lte=today)
    lines = exclude_year_end_closing(JournalLine.objects.filter(entry__in=period_entries))
    income = lines.filter(account__account_type="income").aggregate(
        value=Sum("credit") - Sum("debit")
    )["value"] or Decimal("0.00")
    expenses = lines.filter(account__account_type="expense").aggregate(
        value=Sum("debit") - Sum("credit")
    )["value"] or Decimal("0.00")
    cash_movement = lines.filter(account__is_cash_account=True).aggregate(
        value=Sum("debit") - Sum("credit")
    )["value"] or Decimal("0.00")
    open_bills = SupplierBill.objects.filter(
        school=school, currency=currency, status__in=("posted", "partial")
    )
    payable_balance = sum(
        (bill.balance for bill in open_bills), Decimal("0.00")
    )
    recent_entries = entries.select_related("journal", "campus").prefetch_related(
        "lines__account"
    ).order_by("-entry_date", "-id")[:8]
    return render(request, "finance/accounting_dashboard.html", {
        "school": school,
        "currency": currency,
        "currencies": CURRENCIES,
        "year": today.year,
        "income": income,
        "expenses": expenses,
        "net": income - expenses,
        "cash_movement": cash_movement,
        "account_count": Account.objects.filter(school=school, is_active=True).count(),
        "entry_count": entries.count(),
        "payable_balance": payable_balance,
        "open_bills": open_bills.count(),
        "recent_entries": recent_entries,
        "can_manage": _can_manage(membership, request.user),
    })


@login_required
def financial_overview(request):
    """Owner/bursar overview of school money, sourced from the shared ledger."""
    school, membership = _school_membership(request)
    if not _can_record_basic(membership, request.user):
        raise PermissionDenied("You are not authorised to view the school's financial overview.")

    currency = _currency(request)
    today = timezone.localdate()
    year_start = date(today.year, 1, 1)
    entries = JournalEntry.objects.filter(
        school=school, currency=currency, status__in=("posted", "reversed")
    )
    invoices = FeeInvoice.objects.filter(school=school, currency=currency, is_void=False)
    bills = SupplierBill.objects.filter(
        school=school, currency=currency, status__in=("posted", "partial")
    )

    if membership and membership.role not in {"admin", "headmaster", "central_bursar"}:
        campus_ids = list(CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True, role="bursar"
        ).values_list("campus_id", flat=True))
        entries = entries.filter(campus_id__in=campus_ids)
        invoices = invoices.filter(student__current_class__campus_id__in=campus_ids)
        # Supplier bills are school-level records; scope them through their ledger campus.
        bills = bills.filter(journal_entry__campus_id__in=campus_ids)

    # This is a cumulative balance, not the current year's cash movement.
    cash_totals = JournalLine.objects.filter(
        entry__in=entries, account__is_cash_account=True
    ).aggregate(debit=Sum("debit"), credit=Sum("credit"))
    cash_position = (cash_totals["debit"] or Decimal("0.00")) - (cash_totals["credit"] or Decimal("0.00"))

    year_entries = entries.filter(entry_date__gte=year_start, entry_date__lte=today)
    year_lines = exclude_year_end_closing(JournalLine.objects.filter(entry__in=year_entries))
    income = year_lines.filter(account__account_type="income").aggregate(
        value=Sum("credit") - Sum("debit")
    )["value"] or Decimal("0.00")
    expenses = year_lines.filter(account__account_type="expense").aggregate(
        value=Sum("debit") - Sum("credit")
    )["value"] or Decimal("0.00")
    cash_year = year_lines.filter(account__is_cash_account=True).aggregate(
        received=Sum("debit"), spent=Sum("credit")
    )
    cash_received = cash_year["received"] or Decimal("0.00")
    cash_spent = cash_year["spent"] or Decimal("0.00")

    fee_outstanding = invoices.aggregate(value=Sum("balance"))["value"] or Decimal("0.00")
    unpaid_invoices = invoices.filter(status__in=("unpaid", "partial", "overdue")).count()
    supplier_outstanding = sum((bill.balance for bill in bills), Decimal("0.00"))
    open_bills = bills.count()

    source_rows = year_lines.values("entry__source").annotate(
        income=Sum("credit", filter=Q(account__account_type="income")) - Sum("debit", filter=Q(account__account_type="income")),
        expenses=Sum("debit", filter=Q(account__account_type="expense")) - Sum("credit", filter=Q(account__account_type="expense")),
    ).order_by("entry__source")
    labels = {
        "fee_invoice": "School fees", "fee_payment": "Fee collections",
        "hr_payroll": "Payroll", "supplier_bill": "Supplier bills",
        "supplier_payment": "Supplier payments", "basic_income": "Other money received",
        "basic_expense": "Recorded expenses", "manual": "Manual accounting entries",
        "opening_balance": "Opening balances", "reversal": "Reversals",
    }
    source_breakdown = []
    for row in source_rows:
        inc = row["income"] or Decimal("0.00")
        exp = row["expenses"] or Decimal("0.00")
        if inc or exp:
            source_breakdown.append({
                "label": labels.get(row["entry__source"], row["entry__source"].replace("_", " ").capitalize()),
                "income": inc, "expenses": exp,
            })

    recent_entries = entries.select_related("journal", "campus").order_by("-entry_date", "-id")[:10]
    return render(request, "finance/financial_overview.html", {
        "school": school, "currency": currency, "currencies": CURRENCIES,
        "year": today.year, "cash_position": cash_position,
        "cash_received": cash_received, "cash_spent": cash_spent,
        "net_cash_movement": cash_received - cash_spent,
        "income": income, "expenses": expenses, "net": income - expenses,
        "fee_outstanding": fee_outstanding, "unpaid_invoices": unpaid_invoices,
        "supplier_outstanding": supplier_outstanding, "open_bills": open_bills,
        "source_breakdown": source_breakdown, "recent_entries": recent_entries,
    })
