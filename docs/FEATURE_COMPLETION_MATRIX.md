# AcademiaLink Feature Completion Matrix

Last reviewed: 9 December 2026
Working branch: `academialink`

This matrix distinguishes catalogue availability from product completeness. A module marked "Available" can be installed, but that does not mean every feature in its long-term product scope is complete. The matrix is based on the current Django apps, URL routes, models, migrations and recent CI evidence; it is not a substitute for end-to-end browser acceptance testing with real school data.

## Core modules

| Module | Current implementation | Completion assessment | Remaining work |
|---|---|---|---|
| Students & Admissions | Student directory, profiles, create/edit, admissions review/enrolment, parent links, campus transfer, export and restore workflows | Operational foundation; needs acceptance testing | Full lifecycle testing, bulk import validation, document handling, guardian portal and advanced student history |
| Academics | Academic years, class levels, sections, subjects, teacher assignments, subject offerings/combinations, calendar and progression | Broad foundation; needs workflow polish | End-to-end promotion/progression testing, curriculum configuration, primary/secondary-specific workflows and reporting |
| Attendance | Session-based registers, marking, parent attendance view, reports and exports; settings controls | Operational foundation | Late/early departure workflows, leave/absence approvals, notifications, device/QR attendance and full mobile field testing |
| Examinations & Results | Terms, grade scales, assessment components, result entry, approvals, student results, progression and report output | Broad foundation; needs end-to-end validation | Assessment weighting edge cases, missing-mark handling, bulk entry QA, report-card review and locked-term regression tests |
| Fees | Fee structures, invoices, payments, credits, statements, receipts/PDF, expenses, bulk invoice generation and payment configuration | Broad foundation; accounting integration requires further reconciliation | Refund/credit lifecycle, payment gateway integrations, debtor ageing, reconciliation and full fees-to-ledger acceptance tests |
| Basic Accounting | Cashbook, income/expense transactions, summaries, monthly chart and transaction detail | Operational foundation | Cash/bank reconciliation workflow, controls, role/campus permission review and end-to-end finance tests |
| Full Accounting | Chart of accounts, journals, ledger, trial balance, financial statements, periods/closing, opening balances, suppliers/bills/payments, tax configuration/report and bank reconciliation | Substantial double-entry foundation; not yet a jurisdiction-certified accounting product | Tax automation on source documents, Zimbabwe tax rules and accountant validation, bank statement import/matching, full close/reopen and multi-currency acceptance tests |
| Timetable | Teachers, subjects, classrooms, classes, periods, timetable creation, generation, publish/unpublish, clone, entries and conflict checks | Broad foundation | Complex scheduling constraints, usability polish, print/export, teacher/parent/student views and load testing |
| Communication & Notifications | Direct messages, announcements, notifications and app settings | Partial-to-operational foundation | Delivery channels (email/SMS/WhatsApp), templates, delivery tracking, preferences, retries and notification centre UX |
| Reports & Analytics | Dashboards, saved report builder, date filters, PDF/Excel exports, report layouts and campus-scoped registers for students, attendance, fees, results, transport allocations and runs, hostel residents/roll calls/leave passes/visitors/inspections, transport maintenance, inventory, library copies/circulation/reservations and canteen sales | Partial; core reporting and access controls improved, but not fully accepted | Scheduled delivery, wider finance/progression analysis, export audit trail, role-by-role browser acceptance and additional report catalogue coverage |
| Inventory | Campus-scoped asset register, opening balances, auditable receipts/issues/returns/adjustments, movement history, asset editing/archive, reorder thresholds and stock valuation | Operational stock-control foundation; CI migration and regression tests passing | Physical stock counts/reconciliation, supplier and purchase-order workflows, approvals, richer depreciation/accounting integration and browser acceptance |

## Operations and roadmap modules

| Module | Catalogue status | Current implementation | Remaining work |
|---|---|---|---|
| Transport | In development | Vehicles, drivers, routes, stops, student allocations, daily trip sheets, trip start/complete/cancel, student pickup/drop-off/absence register, vehicle maintenance schedules/costs/completion records, route-linked incident register and resolution tracking, school/campus validation | CI passes for core transport and the added maintenance/incident workflows; report builder includes maintenance register | Parent notifications, GPS/tracking integration, driver mobile optimisation, incident escalation and browser acceptance |
| Hostel & Boarding | Available | Buildings, rooms, beds, resident allocations, capacity/gender/campus integrity, morning/evening roll calls, per-resident attendance, leave-pass approval/check-out/return, visitor check-in/check-out, room inspections with cleanliness/safety/maintenance ratings and follow-up dates, administrator-restricted welfare/incident register with resolution tracking | Guardian notifications, resident mobile workflow, incident escalation and richer boarding analytics. No automatic boarding-fee integration is intended. |
| Library | Available (initial workflows) | School book catalogue, ISBN validation, campus-level physical copies, accession/barcode uniqueness, issue/return register, overdue indicators, configurable loan period/renewal limits, renewals, optional estimated overdue fines (not posted automatically to Fees), FIFO reservation queue, automatic copy hold on return, collection expiry, staff fulfilment, cancellation, tenant/campus validation and Library Copy/Circulation/Reservations reports | Supplier acquisitions, digital resources, barcode scanning UX, guardian notices, circulation permissions and browser acceptance |
| Learning Management System | Available (initial workflows) | School/campus-scoped courses linked to class, subject and teacher; sequenced lessons and file resources; published assignments with due dates and late-submission policy; student submissions; teacher grading, feedback and score validation | Quizzes/attempts, discussions, announcements, progress analytics, rubric-based grading, content packages, learner/parent notifications, richer mobile workflows and browser acceptance |
| Assets & Maintenance | Planned | Catalogue entry only; basic Inventory is separate | Asset lifecycle, work orders, maintenance schedules, service providers, costs and service history |
| Canteen & Meals | Available (initial workflows) | Campus-specific menu and prices, available/unavailable items, student and walk-in sales, payment method capture, daily totals and campus-scoped Canteen Sales report. Sales are separate from school fees and do not automatically create fee invoices. | Multi-item POS/cart, meal plans/subscriptions, inventory stock integration, dietary/allergen controls, kitchen preparation, parent pre-orders, student meal accounts, refunds and browser acceptance |
| Health & Clinic | Planned | Catalogue entry only | Clinic visits, incidents, medication records, consent, follow-up and strict access controls |
| HR & Payroll | Planned | Catalogue entry only | Employee records, contracts, leave, attendance, payroll, payslips, statutory deductions and approvals |
| Parent & Student Portal | Planned as a dedicated app | Limited parent-linked dashboard views already exist | Dedicated portals, authentication/onboarding, messaging, consent, documents, fee payments and mobile-first workflows |
| Discipline & Safeguarding | Available (restricted initial workflows) | Administrator/headteacher-only case register, school/campus/student integrity checks, severity and category tracking, intervention assignments limited to school members, resolution workflow and manual guardian-contact log | Guardian messaging integration, referral workflows, immutable safeguarding audit events, finer-grained safeguarding roles, retention policies, escalation automation and browser acceptance |

## Platform-wide work still required

- **Visual QA:** responsive browser checks at desktop, tablet and phone widths for every major workflow; CI does not prove visual quality.
- **Mobile experience:** the product is being made responsive as a web application. A native Android/iOS application is not included in the current implementation.
- **Developer Studio:** extension manifest validation, version history and submission foundations exist; a complete visual module builder, safe runtime, packaging, install/upgrade and rollback lifecycle remain unfinished.
- **Marketplace:** catalogue, app availability, install/activate/deactivate controls and dependencies exist; full external extension execution, signing, compatibility testing, billing and publisher lifecycle need completion.
- **Security and tenancy:** complete cross-school/campus permission testing, role matrix review, audit coverage and file-access checks remain required before production.
- **Integrations:** production-ready email/SMS/WhatsApp, payment providers, bank feeds and external identity integrations require configuration and end-to-end verification.
- **Operations:** production monitoring, backups/restore drills, background job reliability, performance/load tests and deployment acceptance remain separate from application CI.

## Completion rule

Do not call a module fully developed solely because it has a dashboard or appears in the Apps catalogue. A module should be promoted to production-ready only after its core workflows, permissions, tenant isolation, validation, audit trail, responsive UI, regression tests and browser acceptance checks pass.
