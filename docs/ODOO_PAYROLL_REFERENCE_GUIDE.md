# Odoo Zimbabwe Payroll — Functional Reference Standard for AcademiaLink

**Reference source:** user-supplied `payroll-zimbabwe-19.zip` (Odoo 19 localization) and its `Zimbabwe_Payroll_UAT_Test_Guide.docx`.
**Purpose:** functional and workflow reference for AcademiaLink HR & Payroll. This is not a code port, legal opinion, or certification of the source module's statutory calculations.
**Target product:** AcademiaLink, multi-school and multi-campus, USD and ZiG (ZWG).

## 1. How the reference module is organised

The Odoo module manifest identifies these functional building blocks:

- Payroll definitions: work-entry types, calendars, salary structures, structure types, salary-rule categories, rule parameters, salary inputs and salary rules.
- Employee configuration: currency and banking details, statutory identifiers and eligibility switches, NEC grade, benefit/policy affiliations, tax credits, leave values, employee-specific calculations, overtime and leave lines.
- Pay execution: worked-day lines, overtime and absence valuation, payslips and batch processing.
- Additional employee-related records: loans/attachments, leave days, medical expenses and coinage.
- Outputs: payslips and statutory/management reports including ZIMRA P2/ITF16, NSSA P4 and remittance, NEC, pension, ZIMDEF, SDL, tax credits, trade union, TARMS, medical, bank/cash, department and payroll summaries.

The Odoo source paths reviewed include:

- `payroll/__manifest__.py`
- `payroll/models/employee.py`
- `payroll/models/calculations.py`
- `payroll/models/employee_loans.py`
- `payroll/models/leave_days.py`
- `payroll/models/overtime.py`
- `payroll/models/worked_days.py`
- `payroll/models/payslip.py`
- `payroll/data/work_entry_types.xml`
- `payroll/data/rule_categories.xml`
- `payroll/data/rule_parameters.xml`
- `payroll/data/salary_rules/batch_1.xml` and `batch_2.xml`
- `payroll/payroll_reports/` and `payroll/reports/`

## 2. Functional workflow standard

The supplied UAT guide describes a sequential chain. AcademiaLink should preserve this dependency order:

1. **Company and period configuration:** currencies, effective-dated exchange rates, statutory rule versions, work-entry types, overtime types, calendars and accounting mappings.
2. **Employee setup:** employee and contract details, payroll identifiers, bank/payment instructions, NEC classification and grade, applicable benefit/deduction elections, tax-credit evidence and leave policy.
3. **Compensation configuration:** salary structure, reusable earning/deduction definitions, recurring pay items and one-off adjustments.
4. **Time capture:** attendance/work entries, leave, absence, approved overtime and other approved variable-pay inputs.
5. **Individual calculation preview:** basic pay, approved variable earnings, deductions and employer costs shown by currency and line item.
6. **Payroll batch:** calculate multiple employees for a defined pay period; validate, review, approve and finalise as a controlled run.
7. **Outputs:** immutable payslips, payroll register, statutory schedules, management summaries, payment batch and accounting journal.
8. **Reconciliation and correction:** reconcile payments and liabilities; correct a finalised run through reversal/adjustment, never by silently editing historical results.

## 3. Concepts to adopt

| Odoo reference concept | AcademiaLink standard |
|---|---|
| Salary structures and salary rules | Reusable salary structures with ordered, typed components; no arbitrary executable Python rules |
| Calculation descriptions | Reusable school-owned salary component catalogue |
| Employee calculation lines | Effective-dated employee pay items with currency, source and reference |
| Work-entry types | Explicit work, leave, absence and overtime classifications |
| Overtime types and approval | Rate templates plus submitted/approved overtime records; only approved time enters payroll |
| Worked-day lines | Period-specific work and absence snapshots used by the calculation run |
| Employee statutory switches | Explicit employee eligibility/election records with supporting authority where needed; never default all deductions on |
| Leave balance fields and leave-day records | Leave ledger: opening, accrual, approved usage, adjustments and closing balance |
| Loan lines and attachments | Loan/advance register with principal, currency, instalments, repayments and outstanding balance |
| Medical expense/policy records | Restricted benefit and reimbursement records with approval and attachments |
| Coinage carry-over | Optional payment denomination/carry-forward subledger only if a school actually needs it; separate from payroll earnings and bank settlement |
| Payslip batches | Payroll calendar, period, run, employee snapshot, calculation lines and approval lifecycle |
| Statutory and management reports | Report catalogue generated from finalised payroll snapshots and reconciled totals |

## 4. Currency handling standard

The reference UAT guide tests USD as the primary currency and ZiG/ZWL as a secondary currency and warns that the exchange rate influences the calculation. AcademiaLink must retain the concept of dual-currency pay but improve the data design:

- Store each earning, deduction, employer contribution and liability in its original currency.
- Never add USD and ZiG amounts as though they were the same unit.
- Store exchange-rate direction explicitly: quote-currency units for one unit of base currency.
- Store source, effective date, approval and the exact rate snapshot used by a payroll run.
- Preserve original currency values on payslips and reports.
- Mixed-currency PAYE is a separate statutory calculation path and must follow verified ZIMRA guidance; a generic FX conversion is not an acceptable substitute.
- A rate change creates a new effective-dated record; it does not rewrite prior payroll.

The Odoo source includes historical ZWL-named fields and conversions. AcademiaLink uses the current product currency code `ZWG` for ZiG and should label it clearly in the UI. Historical source field names are retained here only to help trace the reference implementation.

## 5. Zimbabwe education-sector configuration

The reference contains switches and report concepts for PAYE, AIDS levy, NSSA, WCIF/APWCS, NEC, ZIMDEF, SDL, pension, tax credits, medical aid, funeral policies and trade-union deductions. These are configuration categories, not universal deductions.

AcademiaLink rules:

- Each statutory rule version must record authority, source title/reference/URL, publication date, currency, effective dates and approval.
- USD and ZiG tax tables are separate where the official method requires them.
- NSSA employee and employer components, ceilings and APWCS must be independently configurable.
- NEC wage schedules must be keyed by the correct employer/institution classification and grade.
- Union dues require an employee's valid membership/stop-order authority.
- Benefit and policy deductions apply only where the employee is eligible/enrolled and the applicable authority exists.
- A missing or unverified rule must block statutory finalisation or clearly block that calculation; it must never silently use a stale table.
- Do not seed the example rates, exchange rates, employee wages or statutory values from the Odoo XML as current values.

## 6. Controls and security standard

The supplied UAT guide explicitly tests user access levels and data quality. AcademiaLink must additionally enforce:

- school tenancy on every HR and payroll record;
- campus restrictions for campus HR/payroll users;
- separate permissions for employee directory, contracts, compensation, payroll preparation, approval, payment and statutory exports;
- maker/checker separation when enabled;
- sensitive banking, tax, medical and salary data hidden from ordinary staff and AI providers by default;
- approval and audit events for pay changes, variable inputs, rule changes, exports, payroll approval, finalisation and reversals;
- private document and payslip delivery through authorised views, never public media URLs.

## 7. UAT acceptance checklist adopted from the source guide

The source UAT guide groups tests into these sections. AcademiaLink's test plan should cover every group:

- Installation, navigation and role-based access.
- Company currency, exchange-rate effective date, statutory parameter version, leave accrual policy and payroll journal mapping.
- Work-entry types, overtime types, calculation templates and salary structure.
- Employee payroll profile, statutory identifiers, bank details, classification/grade, eligibility and employee-specific benefits.
- Recurring and once-off compensation adjustments.
- Overtime submission, approval and work-entry generation.
- Leave accrual, request, approval, use and balance reconciliation.
- Single-employee calculation and payslip line-by-line verification.
- Payslip state changes, payment and any denomination/carry-forward records.
- PDF payslip access and privacy.
- Batch payroll calculation, exceptions, approval and finalisation.
- Statutory and management report reconciliation.
- Negative tests: missing rates, stale rates, cross-currency errors, invalid employee eligibility, overlapping effective dates, duplicate payroll, incorrect leave/overtime and negative net pay.
- Security and data-quality tests across roles, schools and campuses.

## 8. Current AcademiaLink implementation status

The first implementation slice now includes:

- salary component catalogue (earning, employee deduction, employer contribution);
- salary structures and effective-dated structure lines;
- employee-specific recurring and one-off pay items;
- school-scoped statutory rule sets and rule items with source metadata;
- draft/approved/retired rule lifecycle and immutable approved versions;
- effective-dated USD/ZiG exchange-rate records with explicit quote direction;
- a pre-statutory salary preview service that preserves currency lines independently;
- a rule-driven progressive PAYE service that selects approved effective-dated ZIMRA rules, applies configured credits before the AIDS Levy, and supports USD, ZiG and mixed-currency taxable income with an approved USD-to-ZWG rate;
- synthetic unit tests for progressive tax bands, credits, levy order, mixed-currency allocation and missing-rule guards;
- a statutory composition service for PAYE, AIDS Levy, age-gated NSSA, education NEC, employer-only APWCS and employee-authorised union dues;
- HR screens for restricted employee payroll profiles, statutory schedule/item approval, exchange-rate approval and payroll-run component breakdowns.

The payroll engine now integrates monthly, fortnightly, weekly, daily and hourly salary bases; configured attendance/regular-hour proration; approved overtime multipliers with rule-specific tax/pension treatment; approved employee loan deductions and immutable repayment records; statutory composition; maker/checker approval; immutable payslip snapshots; payment-register CSV export/reconciliation; statutory register CSV export; and balanced currency/campus accounting journals. Remaining gaps include a true dated school calendar and part-period contract allocation, official statutory return formats/remittance reconciliation, additional benefit and deduction categories, reversal/off-cycle workflows and full browser/UAT acceptance. No current statutory rates are seeded; each school must load approved effective-dated rules. Production values and mixed-currency treatment must be independently verified by a qualified Zimbabwe payroll practitioner before operational use.

## 9. Source limitations and interpretation

The uploaded archive is an Odoo 19 module. Its README also mentions Odoo 16/17/18, while its manifest explicitly identifies version 19.0. The supplied UAT guide is a functional test plan, not evidence that all tests passed. The module contains fixed parameter/rule XML and historical currency field names; those values must not be treated as current law. AcademiaLink uses the archive as a reference for breadth, workflow and test coverage, while implementing its own tenant model, permission model, immutable audit history and verified statutory configuration.


## 10. AcademiaLink implementation checkpoint — 14 December 2026

The following foundations are present on the `academialink` branch:

- Employee, department, position, campus assignment and employment-contract records.
- School-owned salary components and salary structures with effective-dated lines.
- Employee recurring and one-off pay items.
- Source-backed, versioned statutory rule sets and rule items, with approval metadata and immutable approved versions.
- Effective-dated USD/ZWG exchange-rate records with explicit base/quote direction.
- Restricted employee payroll profile for tax/NSSA identifiers, NEC/APWCS category, union election and masked bank reference.
- Leave types, requests, review workflow and append-only leave balance ledger.
- Staff attendance, overtime requests, approved work-entry records.
- Payroll periods, payroll runs, employee payroll-line snapshots, review state and payment batch/payment records.
- School/campus-scoped HR registers and role-restricted payroll registers.

### Explicitly not production-complete

The payroll run now performs configured monthly attendance proration and approved-rule statutory composition, and supports independent approval, immutable payslips, payment-register exports/reconciliation and balanced currency/campus accounting journals. The following gates remain before the module can be considered production-ready:

1. A true dated school working calendar, including public/school holidays, part-period contracts and frequency-specific daily, hourly, weekly and fortnightly calculations.
2. Additional employee benefit/deduction categories and their employee-specific eligibility/consent controls beyond approved loans and advances.
3. Statutory return schedules and jurisdiction-specific export formats.
4. Reversal and off-cycle adjustment workflows with complete audit history.
5. Verified current ZIMRA, NSSA and NEC rule packs and reconciliation against accountant-approved Zimbabwe worked examples.
6. End-to-end security, campus isolation, responsive browser/mobile acceptance and school UAT.

Do not seed unverified tax tables or claim statutory certification. Approval is only as accurate as the school's approved rule configuration and completed attendance register.
