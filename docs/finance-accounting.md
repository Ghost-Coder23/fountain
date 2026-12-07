# AcademiaLink Finance and Accounting

## Application split

Finance is delivered as two separate catalogue applications. They share one ledger and can be installed independently:

- **Basic Finance** (basic-finance) provides simplified income/expense entry, a school finance overview, fee-balance visibility and recent posted activity.
- **Full Accounting** (accounting) provides the chart of accounts, multi-line journals, general ledger, trial balance, profit and loss, statement of financial position, and reversal controls.

The existing **Fees** application remains responsible for fee structures, student invoices, receipts and payment capture. It is not replaced by either finance module.

## Financial engine

The finance Django app owns school-scoped accounts, journals, journal entries and journal lines. Each posted journal entry must have at least two lines and equal total debits and credits in a single currency. Accounts and journals are unique by school and code.

Posted and reversed journal entries are immutable through the model save/delete paths. Corrections are made using a counter-entry. A reversal retains a link to the original entry and is written to the Audit Trail.

Default accounts are provisioned idempotently when a finance workspace is first opened. They include cash, bank, mobile-money clearing, receivables, payables, student advances, equity, fee income, other income and expense accounts. The initial journals are General, Cash and Bank. Bank reconciliation allows an authorised finance user to select unreconciled posted ledger lines for a bank/cash account and match the opening balance plus selected movement to the statement closing balance. A journal line can only be reconciled once.

## Fees integration

New fee invoices are posted as debit Accounts Receivable / credit School Fees Income. Confirmed fee payments are posted as debit to the relevant cash, bank or mobile-money clearing account, credit Accounts Receivable for the applied amount, and credit Student Credits and Advances for any overpayment.

Changes to confirmed payments reverse the previous posting and create a new versioned posting. Reversed payments create a counter-entry. Ledger-linked fee invoices and payments are protected from unsafe deletion. Existing fee invoices and confirmed payments are backfilled by migration finance.0002_backfill_legacy_fee_records; the migration is idempotent and does not delete the source records.

## Currency and campuses

Reports and ledgers are viewed one currency at a time (USD, ZWG, ZAR or BWP). Amounts in different currencies are never added together. Finance entries created by a campus-assigned bursar are tagged to the assigned campus (or the school's default campus); central bursar entries are school-level.

## Important release limitations

This is the first usable accounting foundation, not yet a complete statutory accounting package. Before production use, complete and verify:

- Bank statement file import (CSV/OFX), automated matching suggestions and reconciliation exception handling.
- Supplier records, purchase bills, payable ageing and supplier payments.
- Tax/VAT setup, tax reports and tax-inclusive/exclusive transaction handling.
- Fixed assets and depreciation.
- Financial periods, posting locks, year-end close and retained earnings carry-forward.
- Exchange rates, realised/unrealised FX gains and losses, and currency revaluation.
- Multi-line allocation workflows for fee receipts, refunds, discounts, credit notes and write-offs.
- Opening balance import and assisted migration/reconciliation of legacy balances.
- Role-specific approval limits, campus cash-office selection and end-to-end browser QA.
- Formal review of all report calculations and accounting policies by a qualified accountant.

The trial balance and financial statements currently reflect posted entries only. Schools must verify opening balances and accounting setup before relying on the reports for statutory or external reporting.
