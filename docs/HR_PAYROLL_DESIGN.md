# AcademiaLink HR & Payroll — Zimbabwe Education Sector Design

**Product:** AcademiaLink  
**Working branch:** `academialink`  
**Initial sector profile:** Zimbabwe education and welfare institutions  
**Currencies:** USD, ZiG (ZWG), and mixed-currency remuneration  
**Scope:** Full HR and Payroll  
**Status:** Approved design baseline; implementation follows in phased releases

## 1. Product goals

Deliver an integrated HR and Payroll application for schools, colleges and education institutions. It must support the employee lifecycle and produce reproducible, auditable payroll calculations aligned with the applicable Zimbabwe laws, ZIMRA tax tables, NSSA schedules and relevant National Employment Council (NEC) collective bargaining agreements.

This is a configurable product, not a hard-coded tax calculator. Statutory rates, ceilings, tax tables, NEC classifications, minimum wage schedules and effective dates must be stored as versioned rules. A payroll run snapshots the exact rule versions used so historical payroll can be explained and reproduced.

The first release targets education employers. The architecture must allow additional sectors and NEC agreements without changing the core payroll engine.

## 2. Application workspaces

### Human Resources
- Employee directory and employee profile
- Personal/contact details, next of kin and emergency contacts
- Employee documents with restricted access and retention controls
- Departments, campuses, job positions, grades and reporting lines
- Employment contracts, renewals, probation, confirmation and termination
- Qualifications, professional registrations and training history
- Leave types, accrual policies, balances, requests, approvals and leave calendar
- Staff attendance, shifts, timesheets, overtime and absence records
- Recruitment, vacancies, applicants, interview stages and onboarding
- Performance reviews, disciplinary records and staff development (restricted)
- Employee self-service for personal details, leave, payslips and documents

### Payroll
- Salary structures and salary scales
- Basic salary, hourly/daily rates and pay frequencies
- Recurring and once-off earnings: housing, transport, responsibility, acting, overtime, bonus, allowances and other taxable/non-taxable items
- Deductions: PAYE, AIDS Levy, NSSA, NEC, union dues (only where authorised), pension, medical aid, loans, advances and other approved deductions
- Payroll calendars and pay periods
- Payroll input/import and variable-pay review
- Payroll calculation preview, exceptions and variance checks
- Multi-step review and approval
- Finalisation, immutable payslips and payroll register
- Payment batches, bank export formats and payment reconciliation
- Statutory liabilities and return schedules
- Payroll-to-accounting journals and cost allocation by campus/department
- Historical payroll, reversals and off-cycle adjustments

## 3. Zimbabwe compliance profile

### PAYE and AIDS Levy
- Maintain separate effective-dated USD and ZiG tax tables and credits.
- Model taxable remuneration, exemptions, allowable deductions and tax credits as distinct calculation stages.
- Apply the applicable 3% AIDS Levy to PAYE after the relevant tax calculation and credits, in accordance with current ZIMRA guidance.
- Mixed USD/ZiG remuneration must use the applicable ZIMRA mixed-currency method and preserve currency-specific tax liabilities and remittances.
- Support monthly, weekly and other payroll frequencies through an explicit periodisation layer.
- Store the source document, publication date, effective dates, currency and version for every tax table.
- Do not activate an unverified or outdated tax table. Require a compliance administrator to approve a newly sourced table before payroll can use it.

### NSSA
- Configure employee and employer pension contributions independently, with effective-dated rates and insurable earnings ceilings.
- Support ceiling changes during a year and retain the exact ceiling applied to each payroll period.
- Configure age/eligibility rules and exceptions from current NSSA guidance.
- Keep Accident Prevention and Workers Compensation Scheme (APWCS) as a separate employer cost, configurable by industry classification and applicable rate; do not assume it is a universal employee deduction.

### Education NEC and employment conditions
- Allow each employer to select the applicable NEC, institution classification and agreement version.
- Maintain job grades and minimum wage schedules by institution classification and effective date.
- Support the Welfare and Educational Institutions NEC agreement, including the relevant school/college categories.
- Configure NEC levy, employer levy, union dues and employer-association dues as separate rules. Union dues require the applicable membership/stop-order authority; do not deduct them automatically from every employee.
- Preserve more favourable contractual terms where applicable and flag pay below the configured statutory/NEC minimum for review.
- Allow employer-specific top-ups and negotiated conditions without altering the underlying statutory minimum.

### Compliance source register and initial evidence
- ZIMRA PAYE guidance: https://www.zimra.co.zw/domestic-taxes/individual/paye-explained
- ZIMRA tax tables: https://www.zimra.co.zw/domestic-taxes/tax-tables
- NSSA contributions: https://www.nssa.org.zw/contributions/
- NSSA insurable earnings schedule: https://www.nssa.org.zw/scheduleofinsurableearnings/
- NEC Welfare and Educational Institutions, S.I. 79 of 2026: https://www.veritaszim.net/node/7980

The sources available at design time indicate ZIMRA's public tax-table page still lists 2025 tables, while ZIMRA's PAYE guidance describes the mixed-currency method. NSSA's published contribution page states 4.5% employee and 4.5% employer contributions against an insurable earnings ceiling, and the displayed ceiling is USD 700. NEC S.I. 79 of 2026 contains classification-specific minimum wages and a 2% employee plus 2% employer NEC levy. These are source observations, not hard-coded constants. Confirm current effective rates, tables, institution classification and legal interpretation with ZIMRA/NSSA/NEC or a qualified Zimbabwe payroll practitioner before enabling production payroll.

## 4. Currency and exchange-rate design

- Store every earning, deduction, employer contribution and liability with an explicit currency.
- Never add USD and ZiG amounts directly.
- Store exchange-rate source, rate, rate date, quote direction and approval metadata.
- Keep original currency amounts immutable; calculate reporting/base-currency equivalents separately.
- Support an employee paid wholly in USD, wholly in ZiG, or a defined split of both.
- Payroll output must show gross, deductions, net and employer costs by currency, plus any approved consolidated reporting equivalent.
- Mixed-currency PAYE must follow the official ZIMRA method, not a generic FX conversion shortcut.

## 5. Core data model (planned)

- Department: school, optional campus, code, name, parent department and active status.
- JobPosition: school, optional campus, department, title, grade and headcount.
- Employee: school, linked user (optional), employee number, identity/contact details, employment status and primary campus.
- EmployeeCampusAssignment: employee, campus, assignment type and effective dates.
- EmploymentContract: employee, contract type, start/end dates, probation, status, pay basis, currency and salary structure.
- SalaryStructure / SalaryComponent: versioned pay package and earning/deduction definitions.
- EmployeePayItem: employee-specific recurring or scheduled component, currency, amount/formula and effective dates.
- LeaveType / LeavePolicy / LeaveBalance / LeaveRequest: configurable accrual and approval lifecycle.
- StaffAttendance / Timesheet / OvertimeRequest: time capture and approval records.
- PayrollWorkCalendarDay / PayrollPeriod / PayrollRun: dated school calendar, controlled pay-cycle lifecycle and calendar-locked historical runs.
- EmployeeLoan / EmployeeLoanRepayment: approved staff advances with immutable repayment ledger.
- PayrollInput: approved variable earnings/deductions with source and audit metadata.
- PayrollSlip / PayrollLine: immutable per-employee results and line-level calculations.
- StatutoryRuleSet / StatutoryRule / TaxTableBand / NECGradeSchedule: effective-dated compliance configuration.
- PayrollApproval: reviewer, decision, timestamp and comments.
- PayrollPaymentBatch / PayrollPayment: payment instruction, status, reference and reconciliation.
- PayrollJournalLink: idempotent link to posted finance journal entries.

Every tenant-owned record is school-scoped. Campus-specific responsibilities must be enforced in querysets and services. Staff may have multiple campus assignments; one primary assignment is used for default allocation, not as a restriction on all employment relationships.

## 6. Payroll lifecycle and controls

1. **Draft period:** create period and import approved attendance/variable-pay inputs.
2. **Validate:** check employee status, contract dates, duplicate pay items, bank/payment details, missing statutory profile, minimum-wage compliance and negative/exceptional results.
3. **Calculate:** calculate all currencies independently, then apply statutory mixed-currency rules where required.
4. **Review:** payroll officer checks variances, exceptions, statutory totals and campus cost allocations.
5. **Approve:** authorised reviewer(s) approve; maker/checker separation is configurable but enforced when enabled.
6. **Finalise:** lock the run, snapshot rule versions and inputs, generate payslips and statutory registers.
7. **Pay:** create payment batches and export bank instructions; payment execution remains external unless an approved provider integration is configured.
8. **Post:** create balanced, idempotent journals in Professional Accounting by currency and campus/department.
9. **Reconcile:** match payment evidence and statutory remittances.
10. **Correct:** never edit a finalised payroll in place; use a reversal and adjustment/off-cycle run with a full audit trail.

No payroll run may be finalised while blocking validation errors remain. The application must clearly distinguish calculated, approved, finalised, paid and posted states.

## 7. Accounting integration

Payroll posts through the existing `finance.services.post_entry` service. Each currency has a balanced journal entry. Typical accounts include:
- Salary and wage expense
- Employer NSSA expense
- Employer NEC/APWCS expense
- Net salaries payable
- PAYE payable
- AIDS Levy payable
- Employee NSSA payable
- Employee NEC/union deductions payable
- Other deduction liabilities

The exact account mapping is school-configurable and validated against the school's chart of accounts. Posting is idempotent by payroll run and currency. Posted journals are immutable and corrected through reversals.

## 8. Security and privacy

- Employee personal, banking, salary, medical and disciplinary information is highly restricted.
- Permissions are separated by HR profile, contract, compensation, leave, attendance, payroll preparation, payroll approval, payment and statutory reports.
- A user may view staff directory information without being able to view salary information.
- Teachers and general staff receive only their own employee self-service records.
- Campus HR officers see only assigned campus staff where authorised; central HR/payroll may see the whole school.
- No salary or sensitive HR details are sent to the AI provider by default.
- All sensitive reads, exports, changes, approvals, payroll calculations, finalisations and reversals are audit logged.
- Documents and payslips must be served through authorised views, not public media URLs.

## 9. Reports and outputs

- Employee register and headcount by campus/department/grade
- Contract expiry and probation review register
- Leave balances and leave liability
- Attendance, absence and overtime summaries
- Payroll register and variance report
- Individual payslips
- PAYE and AIDS Levy summaries by currency
- NSSA employee/employer schedule
- NEC levy and union deduction schedules
- Employer payroll cost by campus, department and currency
- Payment batch and unpaid salary register
- Payroll journal and accounting reconciliation
- Historical payroll audit and adjustment report

## 10. Delivery phases and acceptance gates

### Phase 0 — Compliance and architecture baseline
- Confirm applicable NEC classification(s) for target school types.
- Confirm current ZIMRA USD/ZiG tax tables and mixed-currency algorithm.
- Confirm current NSSA ceiling/rates and APWCS treatment.
- Approve employee, payroll and statutory data model.
- Define payroll roles and segregation of duties.

### Phase 1 — HR foundation
- Create HR app, tenant/campus-scoped models, admin and migrations.
- Employee directory, departments, positions, contracts and employee documents.
- Employee number uniqueness and lifecycle state transitions.
- HR permissions and audit coverage.

### Phase 2 — Leave and attendance
- Leave types/policies/balances/requests/approvals.
- Staff attendance, shifts, timesheets and overtime.
- Optional controlled integration with existing staff user and timetable records.

### Phase 3 — Payroll configuration
- Salary component catalogue, salary structures, effective-dated structure lines and employee recurring/one-off pay items (initial configuration models and a pre-statutory salary preview service are implemented).
- Statutory rule versioning and NEC grade/classification configuration with source evidence and immutable approved versions (initial rule-set/item models are implemented; no unverified statutory rates are seeded).
- Currency and exchange-rate records with explicit quote direction and approval (initial model implemented).
- A rule-driven progressive PAYE service now reads approved, effective-dated ZIMRA rule sets, applies credits before the AIDS Levy, and supports USD-only, ZiG-only and mixed USD/ZiG taxable remuneration using an approved USD-to-ZWG rate. Mixed-currency PAYE and AIDS Levy are split into separate currency liabilities for payroll lines.
- A statutory composition service assembles PAYE, AIDS Levy, age-gated NSSA, education NEC, employer-only APWCS and employee-authorised union dues from approved rule sets. Tax credits are applied only when their rule codes are recorded as eligible on the employee payroll profile.
- Payroll periods can use an imported dated school calendar with one record per date, including working days, weekends, public holidays and school closures. The engine verifies full calendar coverage, derives the period divisor, validates daily attendance only on scheduled working dates, and allocates part-period contracts to their actual scheduled days. A manually configured divisor remains available as a controlled fallback for periods without a dated calendar.
- Approved weekday, weekend and public-holiday overtime is calculated from school-approved effective-dated multiplier rules, with tax and pension treatment configured on each rule item. Missing hours or multiplier rules block payroll.
- Approved employee loans/advances are deducted in scheduled instalments. Repayments are written to an immutable ledger and loan terms cannot be edited or deleted after approval.
- Maker/checker approval generates immutable employee payslip snapshots. Employees can view their own payslips through an authorised view; payroll administrators can view the school's payslips.
- Approved payroll runs can create currency-specific payment registers, export CSVs containing masked account references, and reconcile external payments using recorded references.
- Payroll accounting mappings are school-configurable. Approved runs can post balanced currency/campus journal entries through Professional Accounting with idempotent source references.
- HR screens support restricted employee payroll profiles, statutory schedule/item creation and approval, exchange-rate creation and approval, payroll period working-day configuration, payroll-run review/approval, payslips, payment registers and accounting mapping/posting.
- Use `docs/ODOO_PAYROLL_REFERENCE_GUIDE.md` as the functional workflow and UAT baseline, not as a source of current statutory rates.

### Phase 4 — Payroll execution
- Payroll inputs, calculation previews, exception reports and maker/checker approvals.
- Immutable finalisation, payslips, payment batches and reversals.
- Permission tests for preparer, reviewer, approver, finance and employee self-service.

### Phase 5 — Accounting and statutory outputs
- Multi-currency journal posting and reconciliation.
- ZIMRA/NSSA/NEC schedules and export formats.
- Reconcile output against accountant-approved worked examples.

### Phase 6 — UI, reports and acceptance
- Premium responsive HR and Payroll workspaces.
- End-to-end browser acceptance using synthetic data.
- Campus isolation, role security, export/file access and regression suite.
- Promote catalogue availability only after acceptance gates pass.

## 11. Definition of done

HR & Payroll is not production-ready until:
- employee lifecycle and leave workflows pass end-to-end tests;
- payroll calculations match independently verified Zimbabwe payroll examples for USD, ZiG and mixed remuneration;
- effective-dated rule changes preserve historical results;
- campus and role restrictions pass server-side tests;
- maker/checker and immutable finalisation/reversal controls pass;
- payslips, statutory schedules and payment exports reconcile;
- payroll journals balance and cannot be duplicated;
- sensitive documents and data are inaccessible to unauthorised roles;
- responsive browser acceptance is completed;
- a Zimbabwe payroll practitioner or qualified accountant has reviewed the compliance configuration.

Until then, the module remains **In development** and must not be marketed as a certified payroll product.
