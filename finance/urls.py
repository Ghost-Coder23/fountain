from django.urls import path
from . import views, module_views

app_name = "finance"
urlpatterns = [
    path("basic/", views.basic_dashboard, name="basic_dashboard"),
    path("basic/transactions/", module_views.basic_transactions, name="basic_transactions"),
    path("basic/transactions/<int:entry_id>/", module_views.basic_transaction_detail, name="basic_transaction_detail"),
    path("basic/transactions/new/", views.simple_transaction, name="simple_transaction"),
    path("accounting/", module_views.accounting_dashboard, name="accounting_dashboard"),
    path("accounting/periods/", views.accounting_periods, name="accounting_periods"),
    path("accounting/opening-balances/", views.opening_balances, name="opening_balances"),
    path("accounting/tax-settings/", views.tax_settings, name="tax_settings"),
    path("accounting/tax-report/", views.tax_report, name="tax_report"),
    path("accounting/periods/<int:period_id>/close/", views.accounting_period_close, name="accounting_period_close"),
    path("accounting/periods/<int:period_id>/reopen/", views.accounting_period_reopen, name="accounting_period_reopen"),
    path("accounting/accounts/", views.account_list, name="accounts"),
    path("accounting/journals/", views.journal_list, name="journals"),
    path("accounting/journals/new/", views.journal_create, name="journal_create"),
    path("accounting/trial-balance/", views.trial_balance, name="trial_balance"),
    path("accounting/reports/", views.financial_reports, name="financial_reports"),
    path("accounting/bank-reconciliation/", views.bank_reconciliation, name="bank_reconciliation"),
    path("accounting/suppliers/", views.supplier_list, name="suppliers"),
    path("accounting/supplier-bills/", views.supplier_bills, name="supplier_bills"),
    path("accounting/supplier-bills/new/", views.supplier_bill_create, name="supplier_bill_create"),
    path("accounting/supplier-bills/<int:bill_id>/", views.supplier_bill_detail, name="supplier_bill_detail"),
    path("accounting/supplier-bills/<int:bill_id>/payments/", views.supplier_payment_create, name="supplier_payment_create"),
    path("accounting/supplier-bills/<int:bill_id>/reverse/", views.supplier_bill_reverse, name="supplier_bill_reverse"),
    path("accounting/supplier-payments/<int:payment_id>/reverse/", views.supplier_payment_reverse, name="supplier_payment_reverse"),
    path("accounting/ledger/<int:account_id>/", views.ledger, name="ledger"),
    path("accounting/journals/<int:entry_id>/reverse/", views.reverse, name="reverse"),
]
