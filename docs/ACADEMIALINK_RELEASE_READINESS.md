# AcademiaLink release-readiness tracker

**Target review:** Monday, 21 December 2026  
**Working branch:** `academialink`  
**Protected branch:** `main` — do not modify from this work  
**Deployment:** No production deployment without explicit approval

This tracker distinguishes an installable core release from statutory certification and customer acceptance. A Marketplace status must never be changed merely to hide unfinished work.

## Release rules

- Every code change stays on `academialink`.
- Run Django checks, migration-state verification, migrations, the full test suite and static collection after each coherent batch.
- Fix regressions rather than weakening tests.
- Keep school and campus data isolation, role/action permissions, audit events and export restrictions in the acceptance gate.
- No production deployment, production data migration or statutory-rate seeding without approval.
- Do not claim browser/mobile UAT unless it was actually performed.

## Marketplace modules

| Module | Current release state | Required release evidence / remaining work |
|---|---|---|
| Transport | Available — core release | Core trip, allocation, maintenance, incident, guardian notification and Fees integration tests. Remaining: GPS provider integration, mobile field acceptance, expanded reports and school UAT. |
| HR & Payroll | In development | Core employee, contract, leave, attendance, overtime, loan, statutory calculation, approval, payslip, payment register and Accounting workflows are being completed and tested. Remaining: true dated school calendar and partial-contract allocation; statutory return formats/remittance reconciliation; reversal/off-cycle adjustments; broader benefits/deductions; verified current Zimbabwe rule packs and practitioner review; browser/mobile UAT. |
| Hostel | Available | Continue regression and operational UAT; do not imply Hostel automatically posts accommodation charges into Fees. |
| Library | Available | Continue regression and operational UAT. |
| LMS | Available — core learning workflows; video lessons and lesson progress added | Continue regression and teacher/student workflow acceptance, especially real media uploads/streaming, browser playback, student completion tracking and campus restrictions. Sanitized Markdown authoring with a formatting toolbar is implemented and covered by tests. Full browser/mobile UAT remains outstanding. The current Render staging service is on the free plan with no persistent media disk. Local video uploads are therefore disabled by default when DEBUG is false; enable LMS_ALLOW_LOCAL_VIDEO_UPLOADS only after durable object storage or a persistent disk is configured. External YouTube/Vimeo embeds do not depend on local media persistence. |
| Canteen | Available | Continue sales, payment and stock-control regression. |
| Discipline | Available | Continue privacy, case workflow and campus-scope regression. |
| AI Assistant | Available | Recommendation-only autonomy; verify every data adapter respects permissions and campus scope. |

Other planned catalogue apps remain on the roadmap; they are not represented as available until their own acceptance gates pass.

## HR & Payroll acceptance checklist

### Employee and workforce administration
- [ ] Employee, department, position and campus assignment CRUD and validation.
- [ ] Contract creation, amendments, start/end dates and attachment handling.
- [ ] Role and campus restrictions on employee records and payroll data.
- [ ] Employee lifecycle changes and audit events.
- [ ] Staff attendance, leave approval, leave balance ledger and overtime approval.

### Payroll calculation
- [x] USD and ZiG contract currencies.
- [x] Progressive PAYE from approved, effective-dated rule bands.
- [x] Employee-eligible tax-credit rule codes.
- [x] AIDS Levy after PAYE credits.
- [x] Mixed USD/ZiG PAYE using an approved USD-to-ZWG rate and apportionment.
- [x] Rule-driven NSSA, education NEC and employer APWCS components.
- [x] Employee-authorised union deductions.
- [x] Monthly, fortnightly, weekly, daily and hourly salary bases.
- [x] Configurable overtime multipliers and tax/pension treatment.
- [x] Approved loan instalments and immutable repayment ledger.
- [x] Complete attendance register and configured working-day divisor required before calculation.
- [x] Dated school calendar with working days, weekends, holidays, closures, complete-range validation and partial-contract allocation.
- [ ] Additional benefits and deductions, including approved adjustment workflow.
- [ ] Accountant-reviewed worked examples for all current Zimbabwe statutory rules.

### Payroll lifecycle
- [x] Draft/calculated/reviewed/approved/posted lifecycle with maker-checker approval.
- [x] Immutable payslip snapshots and employee self-service access to own payslip.
- [x] Currency-specific payment registers and CSV export using masked account references.
- [x] External payment reference reconciliation.
- [x] Balanced currency/campus journals through school-configured Professional Accounting mappings.
- [x] Statutory component register CSV export and due-date schedule from approved effective-dated rule metadata.
- [ ] Official statutory return formats, remittance reconciliation and due-date reporting.
- [ ] Reversal, off-cycle and correction workflow.
- [ ] Full audit review and report catalogue.

### Security and user acceptance
- [ ] Teacher/secretary cannot view payroll or another employee's payslip.
- [ ] Bursar access is limited to explicitly granted payroll actions.
- [ ] Campus-restricted users see only assigned-campus employee records and reports.
- [ ] Cross-school employee, contract, loan, payslip and payment IDs are rejected.
- [ ] Exports require authorised access and create audit events.
- [ ] Browser/mobile UAT for HR admin, headteacher and bursar workflows.
- [ ] Zimbabwe payroll practitioner review of configured 2026/2027 rule packs.

## Final CI gate

A release batch is not complete until the latest `academialink` workflow run for the exact branch head reports success for:

1. Django system checks.
2. Migration state verification (`makemigrations --check --dry-run`).
3. Applying migrations from a clean test database.
4. Full automated test suite.
5. Static-file collection.

CI success is necessary but not sufficient: the relevant workflow acceptance checklist and school UAT must also pass.

## Statutory configuration warning

No unverified statutory rates or tax thresholds are embedded as current law. Zimbabwe tax, NSSA, APWCS and education NEC schedules must be loaded as effective-dated, source-backed, approved rule sets and reconciled against current official publications and a qualified payroll practitioner's worked examples. A configurable payroll engine is not, by itself, a statutory compliance certification.
