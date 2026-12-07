from django.urls import path
from . import views

app_name = "finance"
urlpatterns = [
    path("basic/", views.basic_dashboard, name="basic_dashboard"),
    path("basic/transactions/new/", views.simple_transaction, name="simple_transaction"),
    path("accounting/accounts/", views.account_list, name="accounts"),
    path("accounting/journals/", views.journal_list, name="journals"),
    path("accounting/journals/new/", views.journal_create, name="journal_create"),
    path("accounting/trial-balance/", views.trial_balance, name="trial_balance"),
    path("accounting/reports/", views.financial_reports, name="financial_reports"),
    path("accounting/bank-reconciliation/", views.bank_reconciliation, name="bank_reconciliation"),
    path("accounting/ledger/<int:account_id>/", views.ledger, name="ledger"),
    path("accounting/journals/<int:entry_id>/reverse/", views.reverse, name="reverse"),
]
