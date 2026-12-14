# AcademiaLink HR & Payroll completion plan

**Working branch:** `academialink`  
**Protected branch:** `main` — do not modify  
**Deployment:** No production deployment or statutory rule seeding without explicit approval.

## Product contract

HR & Payroll is a full school-sector workforce and payroll application for Zimbabwean schools. It supports USD and ZiG (ZWG) as separate payroll currencies, multi-campus schools, role/action permissions, effective-dated configuration, maker-checker approval, immutable payroll snapshots and Professional Accounting integration.

The existing Odoo Zimbabwe payroll implementation supplied by the product owner is a workflow and domain reference only. Do not copy client-specific records, tax rates, employee data, account codes or unverified statutory assumptions into AcademiaLink.

## Release workstreams

### 1. Compensation and adjustment control
- Provide reusable salary components for earnings, employee deductions and employer contributions.
- Support recurring and one-off employee compensation items.
- Require a documented request, supporting reason/reference, effective dates and currency.
- Enforce maker-checker approval before an adjustment can affect a payroll calculation.
- Prevent edits to approved items; use a superseding adjustment or reversal.
- Snapshot the approved adjustment and its approver into payroll lines.

### 2. Payroll correction lifecycle
- Support off-cycle runs linked to an original approved payroll period.
- Support correction runs with a reason, affected employee(s), original run reference and recalculation preview.
- Reverse posted payroll journals through balanced reversal entries; never mutate posted journals or payslip snapshots.
- Prevent duplicate payment or duplicate loan repayment when a correction is run.
- Reconcile the corrected net amount against payments already made.

### 3. Statutory returns and remittances
- Build remittance obligations from approved effective-dated statutory rule metadata and actual payroll component totals.
- Track authority, period, currency, due date, amount due, amount paid, payment reference, evidence attachment, status and reconciliation.
- Support partial payments and multiple remittances without overwriting the original liability.
- Export configurable authority schedules and retain the exact source rule version used.
- Do not label an export as an official statutory return unless its format has been verified against the authority's current specification.

### 4. Reporting and audit
- Provide payroll register, gross-to-net, employer-cost, deductions, benefits, leave balances, overtime, loans, statutory liabilities, payment reconciliation and campus cost reports.
- Support XLSX/PDF exports where available, with school/campus scope and export audit events.
- Keep salary, bank and tax identifiers masked except for roles with explicit permission.
- Record who created, changed, approved, calculated, posted, exported, paid, reconciled and reversed each sensitive record.

### 5. Security and operational acceptance
- Verify school and campus isolation for every list, detail, mutation, report and export.
- Verify teacher, secretary, bursar, headteacher, central bursar and administrator permissions independently.
- Verify employee self-service exposes only the employee's own profile, leave and payslips.
- Verify cross-school and cross-campus object IDs are rejected.
- Test complete browser workflows on desktop and mobile.
- Require a Zimbabwe payroll practitioner/accountant to approve effective-dated 2026/2027 rule packs and worked examples before production use.

## Implementation sequence

1. Add approval-controlled employee compensation adjustments.
2. Add correction/off-cycle payroll run semantics and safe accounting reversal.
3. Add statutory remittance obligations, payment allocation and reconciliation.
4. Complete report catalogue, audit coverage and permission matrix tests.
5. Run clean-database migrations, Django checks, full tests and static collection.
6. Complete browser/mobile UAT and practitioner review.

## Definition of done

A workstream is complete only when its models, validation, permissions, user interface, audit trail, automated tests, migration and documentation are all present. CI success alone is not a release approval.

## Known design hazards from the supplied Odoo payroll migration reference

- Never calculate a company-wide payroll charge repeatedly on each employee payslip; employer liabilities must be allocated at the correct employee/run level.
- Do not use arbitrary balancing or adjustment plugs to hide incomplete accounting mappings.
- Do not replace historical payroll records when introducing a new calculation engine.
- Preserve salary attachments/loans and one-off adjustments as explicit, traceable inputs.
- Compare old and new payroll outputs using controlled, anonymised worked examples before any production migration.

These are design lessons, not statutory rates or certification.


## Delivery notes — 14 December 2026

- Compensation adjustment requests now use maker-checker approval and preserve decided requests as audit records. Approved requests create effective-dated employee pay items.
- Payroll journal reversal requests now require an independent approver. Approval creates a balanced counter-entry through the Finance reversal service and retains the original posted journal.
- Reversal requests and decisions are audited. Payment preparation and payment completion are blocked while a reversal is pending or approved. The workflow explicitly excludes reversing an employee payment that has already been made.
- A payroll accrual reversal is currently allowed only when the run is posted and no payment batch has been completed. Reversing the accrual does not itself create a corrected payroll calculation or a replacement payslip.
- **Still outstanding in workstream 2:** dedicated off-cycle calculation semantics, employee-scoped correction runs, duplicate-payment and loan-repayment reconciliation, and corrected payslip versioning. These must be designed and tested before the workstream can be marked complete.
- The reversal workflow is on the `academialink` branch. Automated checks are running; browser/mobile UAT and accountant review remain release gates.
