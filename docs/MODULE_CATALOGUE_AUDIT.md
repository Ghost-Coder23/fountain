# AcademiaLink Module Catalogue Audit

**Branch:** `academialink`  
**Audit baseline:** `797bbdd911548be62816f4c91eaf60a47bb96572`  
**Purpose:** reconcile what the marketplace says with what the code and automated tests actually prove. This is a code-evidence audit, not a claim of completed browser UAT or production certification.

## Executive finding

The catalogue currently has a material trust risk: `ModuleDefinition.availability_status` defaults to `available`, and the original module seed migration does not explicitly set a status for its ten initial modules. A module can therefore appear available because of a database default rather than an explicit release decision.

Later roadmap modules were explicitly seeded as planned, then some were promoted by data migrations. Those promotions are not, by themselves, proof that every advertised workflow has passed acceptance testing. The current module lifecycle tests also assert several of those status values, which protects the catalogue values but does not establish end-to-end completeness.

**No bulk status changes are made by this audit.** Existing installations may already contain catalogue rows, and changing their status without a reviewed workflow can unexpectedly hide apps or block installation. Each status correction should be a deliberate migration backed by the acceptance evidence below.

## Catalogue status audit

| Marketplace module | Catalogue evidence | Automated code evidence reviewed | Audit disposition |
|---|---|---|---|
| Students | Seeded in `0002_seed_academialink_modules`; status omitted, so model default applies | Student model/forms/views and academic app tests exist; admissions and campus transfer surfaces exist | **Needs end-to-end acceptance**; do not treat default status as release evidence |
| Academics | Seeded in `0002`; status omitted | Academic year, class, subject, teacher assignment, progression and admission surfaces/tests exist | **Needs end-to-end acceptance** |
| Attendance | Seeded in `0002`; status omitted | Register workflow tests cover session creation, finalisation, invalid status and correction-role rule | **Promising; browser and report/export acceptance still required** |
| Examinations & Results | Seeded in `0002`; status omitted | Results app and tests exist; full moderation, approval, publication and transcript acceptance not established by this pass | **Needs end-to-end acceptance** |
| Fees | Seeded in `0002`; status omitted | Tests cover payment method restrictions, campus-aware billing periods and bulk billing; finance integration tests cover invoice/payment journals | **Promising; full allocation, refunds, statements and reconciliation acceptance required** |
| Reports & Analytics | Seeded in `0002`; status omitted | Report models, dashboard/export/report-builder views exist; this pass did not establish all report types, permissions or export formats end to end | **Needs report-by-report acceptance** |
| Timetable | Seeded in `0002`; status omitted | Timetable models/views/tests exist, including campus/classroom validation | **Needs scheduling, conflict, publish and print acceptance** |
| Inventory | Seeded in `0002`; status omitted | Inventory app exists; full stock lifecycle and accounting acceptance not reviewed here | **Needs end-to-end acceptance** |
| Communication | Seeded in `0002`; status omitted | Messaging app exists; delivery, recipient scoping and failure handling not verified in this pass | **Needs end-to-end acceptance** |
| Notifications | Seeded in `0002`; status omitted | Notifications app exists; delivery channels, preferences and unread-state acceptance not verified in this pass | **Needs end-to-end acceptance** |
| Library | Seeded as planned in `0011`; explicitly promoted to available in `0015` | Tests cover school/campus boundaries, copy/loan constraints, overdue state, fines, reservations and purchase-order receiving | **Good model/workflow test evidence; browser UAT, permissions and exports still required** |
| Transport | Seeded as planned in `0011`; moved to development in `0012`; promoted to available in `0022` | Transport tests exist; full operational lifecycle and guardian notification acceptance not established by this pass | **Promoted status needs full acceptance evidence** |
| Hostel & Boarding | Seeded as planned in `0011`; promoted to available in `0014` | Tests cover school/campus boundaries, room capacity, active resident/bed uniqueness, gender policy, moves and allocation release | **Good integrity evidence; roll-call, leave, inspections/incidents and browser UAT still required** |
| Learning Management System | Seeded as planned in `0011`; promoted to available in `0016` | Tests cover course/lesson/assignment/submission/quiz constraints and student campus scope; recent work added lesson content/video support | **Good foundation; durable media, full teacher/student browser flow and accessibility UAT required** |
| Assets & Maintenance | Seeded as planned in `0011`; promoted to available in `0029` after workflow coverage was added | Asset register, campus-scoped records, staff maintenance requests, managed work-order transitions, preventive schedules and duplicate-generation protection have model and workspace tests | **Available for installation; staging/browser acceptance and asset-history review remain required** |
| Canteen & Meals | Seeded as planned in `0011`; promoted to available in `0017` | Tests cover menu and meal account/sale data integrity; full stock, refunds, cash-up and reconciliation not established | **Promoted status needs full acceptance evidence** |
| Health & Clinic | Seeded as planned in `0011`; no promotion migration found in reviewed sequence | No dedicated acceptance suite reviewed | **Planned until role-restricted clinic workflow is demonstrated** |
| HR & Payroll | Seeded as planned in `0011`; explicitly marked in development in `0021` | Extensive tests and workflows exist; compensation approvals and journal reversal were recently added, but off-cycle corrections, corrected payslip versioning, statutory returns/remittances and reconciliation remain | **In development — status is appropriate** |
| Parent & Student Portal | Seeded as planned in `0011`; no promotion migration found in reviewed sequence | Portal app exists; parent multi-child/multi-campus and student record-scope acceptance not established in this pass | **Planned until end-to-end role-specific acceptance** |
| Discipline & Safeguarding | Seeded as planned in `0011`; promoted to available in `0018` | Tests cover case data and validation; full restricted access, escalation, safeguarding follow-up and audit acceptance not established | **Promoted status needs security and workflow acceptance** |
| AI Assistant | Added by `0019` | AI features and permissions require separate safety/data-access verification | **Audit separately; recommendation-only behavior and role-scoped data access must be demonstrated** |
| Access Control | Added by `0020` | Permission and module access code exists; exhaustive role/action/campus matrix not verified in this pass | **Platform-critical; must pass security matrix before release** |

## Required acceptance gates

For every module labelled **Available**, record evidence for:

1. Create, view, edit, archive and validation behavior.
2. Search, filtering, pagination and bulk actions where applicable.
3. School and campus isolation, including direct URL access and exports/downloads.
4. Role permissions for read, create, edit, approve, delete and export.
5. Empty, loading, success and error states; no dead buttons or white screens.
6. Reports, print layouts and Excel/PDF exports advertised by the module.
7. Audit history for sensitive or financial changes.
8. Browser UAT on desktop and a narrow/mobile viewport.

Workflow-specific critical paths:

- Admissions → enrolment → campus/class placement → student profile.
- Academic year/term → class/subject setup → timetable generation → conflict check → publish.
- Attendance session → mark → finalise → authorised correction → report.
- Assessment → marks → moderation/approval → publish → transcript/report card.
- Fee structure → invoice → payment/allocation → receipt → statement → reconciliation.
- Journal → approval/posting → bank/cash reconciliation → financial reports.
- Staff/contract/leave → payroll calculation → review/approval → payment → payslip.
- Parent/student sign-in → only linked child/learner records, including multiple children across campuses where authorised.

## Stabilisation actions

1. Keep the current marketplace statuses unchanged until the acceptance matrix is completed; do not infer completeness from a migration or a green CI run.
2. Add an explicit catalogue-status migration for the original ten seeded modules after their acceptance reviews. The model default should not be used as a substitute for a release decision.
3. Review each promoted roadmap module against its advertised feature list and actual routes, permissions, tests and exports.
4. Keep HR & Payroll marked **In development** until the outstanding payroll correction and statutory workflows are complete and reviewed.
5. Do not mark this audit as browser UAT, penetration testing, accountant sign-off or production certification.

## CI baseline

At the audit baseline, GitHub Actions run **49260209988** completed with conclusion **success**. This confirms the configured CI workflow passed; it does not replace live staging/browser acceptance, data migration rehearsal, backup/restore verification or a security review.

## Safety boundary

All audit work is on `academialink`. Do not merge to `main`, change production data or deploy production without explicit approval.
