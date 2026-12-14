# AcademiaLink Stability & Release Polish

**Working branch:** `academialink`  
**Protected branch:** `main` — do not modify during this pass.  
**Production:** No production deployment, data migration, or production configuration change without explicit approval.

## Objective

Stabilise the existing AcademiaLink ERP before expanding functionality. A module is not complete merely because its tile appears, its URL opens, or its code passes import checks. Each module must prove its critical workflows, permissions, tenant/campus boundaries, error states, and reports/exports.

## Release gates

### Gate 1 — Runtime and deployment configuration
- [x] CI runs on Python 3.11 and 3.12 (matching the current staging runtime family).
- [x] CI runs a Django settings smoke check with `DEBUG=False`.
- [x] PWA manifest uses AcademiaLink branding and existing 192px/512px app icons.
- [x] Service-worker cache namespace/version is refreshed for the AcademiaLink shell.
- [ ] CI matrix and production-settings smoke check pass on every matrix runtime.
- [ ] Verify staging runtime, database connection, static assets, health endpoint and durable media configuration.
- [ ] Verify backups and a tested restore procedure before production use.

### Gate 2 — Database and data integrity
- [ ] Clean-database migration from zero succeeds.
- [ ] Upgrade migration from the current staging schema succeeds without data loss.
- [ ] Constraints, unique keys, foreign keys, transaction boundaries and deletion policies are reviewed.
- [ ] Duplicate submissions/payments and repeated background jobs are safely idempotent.
- [ ] No destructive migration or silent historical-record rewrite.

### Gate 3 — Security and access control
- [ ] Test school isolation across every module, API, report, export and file download.
- [ ] Test campus scoping and central-vs-campus roles.
- [ ] Verify module entitlement and subscription checks fail closed.
- [ ] Verify role/action permissions for read, create, edit, approve, delete and export.
- [ ] Verify parent/student self-service cannot access unrelated records.
- [ ] Verify sensitive HR, payroll, bank and tax data is masked and permission-protected.
- [ ] Verify CSRF, session security, upload validation, rate limiting and error pages.

### Gate 4 — Module workflow acceptance
For every app in the marketplace, record its actual state as Available, In development, or Planned based on tested behaviour—not a marketing label.

For each available module, test:
- Create, view, edit and archive/deactivate where supported.
- Required-field and invalid-data validation.
- Empty, loading, success and failure states.
- Search, filtering, pagination and bulk actions.
- Role and campus restrictions.
- Reports, print and exports.
- Audit history for sensitive actions.
- Navigation into and back out of the module without lost work.

Priority core workflows:
1. Admissions → enrolment → class/campus placement → student record.
2. Academic year/term → classes/subjects → timetable.
3. Attendance session → recording → correction → reporting.
4. Assessment/examination → marks → moderation/approval → publication.
5. Fee structure → invoice → payment/allocation → receipt → statement.
6. Finance journal → approval/posting → reconciliation/report.
7. Staff record → contract/leave/attendance → payroll calculation → review/approval → payment.
8. Parent/student portal access to only linked/authorised information.

### Gate 5 — Interface and browser polish
- [ ] One consistent shell, page title, breadcrumbs, forms, tables, filters and action placement.
- [ ] No white screens, duplicate sidebar entries, broken app tiles or dead buttons.
- [ ] No unnecessary full-page refresh for actions that should be asynchronous.
- [ ] Preserve scroll position and form state where appropriate after validation or navigation.
- [ ] Consistent loading indicators, success/error feedback and confirmation for destructive actions.
- [ ] Desktop, tablet and mobile checks for navigation, dialogs, tables and data-entry forms.
- [ ] Keyboard navigation, focus visibility, contrast and readable empty/error states.

### Gate 6 — Release evidence
- [ ] CI passes on all supported Python versions.
- [ ] Clean install/migration and upgrade migration both pass.
- [ ] Full automated regression suite passes.
- [ ] Browser UAT evidence captured for core roles and workflows.
- [ ] Completion matrix reconciled against code and test evidence.
- [ ] Known limitations documented; no unfinished module labelled Available.
- [ ] Production readiness review and explicit deployment approval.

## Initial findings and work completed — 14 December 2026

- The latest payroll-reversal milestone passed CI before this polish pass: Django checks, migration verification/application, full test suite and static collection succeeded.
- The previous CI workflow tested Python 3.11 only, while the Render configuration specifies Python 3.12.8. CI now tests both Python 3.11 and 3.12.
- The previous CI workflow did not explicitly run Django checks with `DEBUG=False`. A production-settings smoke check has been added.
- The PWA manifest still advertised the legacy Fountain name and pointed its 512px icon at `fountain.jpg` with a PNG MIME type. It now uses AcademiaLink branding and the existing `icon-512.png`.
- The service worker used an EduCore cache namespace. It now uses a new AcademiaLink cache namespace so clients do not retain the old application-shell cache.
- The HR & Payroll completion plan still records off-cycle payroll, employee-scoped corrections, duplicate-payment/loan reconciliation, corrected payslip versioning, statutory remittances, reports, and practitioner review as outstanding work.
- The original module seed migration relies on the catalogue model's default `available` status for several initial apps. Later migrations explicitly change selected modules, but the catalogue must be reconciled against tested workflows before any module is described as fully available. Do not bulk-change statuses until each module has been reviewed.
- The current catalogue history explicitly promotes Hostel, Library, LMS, Canteen, Discipline and Transport to Available in migrations. Those labels need acceptance evidence for their complete advertised workflows, not just successful migrations.
- CI does not replace real browser/mobile testing. No claim of full release readiness is made until the browser and data-integrity gates are complete.

## Working rule

Do not hide a defect by changing a module's status, disabling validation, swallowing an exception, or inserting balancing values. Reproduce it, fix the underlying workflow, add a regression test, and record the evidence.
