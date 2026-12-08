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


## Current module experience

Basic Finance now has its own cashbook and searchable transaction history. Users can filter by currency, money-in/money-out/fee activity, date range and reference/description. It does not link users into Full Accounting-only routes. Campus bursars can record everyday Basic Finance transactions; chart-of-accounts changes, journal posting, supplier management and bank reconciliation remain restricted to central finance roles and school administrators.

Full Accounting has a dedicated landing page with current-year ledger summaries, account and entry counts, supplier payable totals and direct access to its professional accounting tools.

Existing legacy school expense records are synchronised into the shared ledger. New and amended expense records are posted as balanced entries; amendments create a reversal and corrected posting. Existing expense records are backfilled by finance.0005_backfill_legacy_expenses.

## Known accounting assumptions and release gates

The legacy Fees expense form does not currently capture a payment account or payment method. Until that form is upgraded, expense records are posted against the default Cash on Hand account. Schools must verify that this matches how the expense was actually paid; bank/mobile-money expense selection is still required for a fully reliable cashbook.

The current release does not yet provide formal financial periods/closing, tax/VAT setup, fixed assets and depreciation, multi-currency revaluation, a full cash-flow statement, or accountant-approved statutory report packs. Bank reconciliation is manual line matching; bank statement file import and automated matching are not included. Campus tagging is supported for transactions entered through Basic Finance and manual journals, but legacy fee and expense records do not yet capture a campus/cash-office assignment.

The current feature set should be treated as a functional finance foundation for staging and controlled pilot testing, not a completed statutory accounting product. Do not rely on the financial statements for statutory filing until opening balances, expense payment accounts, campus attribution, tax handling and reporting calculations have been reviewed and signed off by a qualified accountant.
