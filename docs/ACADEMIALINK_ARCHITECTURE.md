# AcademiaLink Architecture Baseline

**Product:** AcademiaLink School ERP  
**Product owner:** BC Labs  
**Starting codebase:** Ghost-Coder23/fountain  
**Development branch:** academialink  
**Status:** Approved product direction; implementation baseline

## 1. Product definition

AcademiaLink is a modular, extensible school ERP inspired by the application model and usability of Odoo, but purpose-built for schools.

Each customer school receives its own installation and database. A school can operate multiple campuses inside that installation. This is not a shared multi-school tenant database.

Fountain is the name of an existing client system. It is the source code foundation only; AcademiaLink receives its own product identity, interface and configuration.

## 2. Non-negotiable development protections

- Keep `main` stable for the existing client. Do not develop on or deploy from `main`.
- Develop AcademiaLink on the `academialink` branch.
- Use a separate development database and staging deployment.
- Never use live student, guardian, staff or financial data in development unless properly anonymised and authorised.
- Preserve existing workflows until their replacements have been tested.
- Do not merge to `main`, deploy to a client, or change production configuration without explicit approval.
- Review and remediate inherited credentials/configuration before any deployment. Secrets belong in environment variables or a secret manager, never source control.

## 3. Product experience

### 3.1 Login and home

After login, users land on a configurable hybrid dashboard containing:
- relevant application shortcuts;
- role-appropriate school/campus KPIs;
- pending tasks and approvals;
- notifications and recent activity;
- quick actions;
- optional widgets selected by the user or administrator.

An Apps launcher remains available from the navigation shell.

### 3.2 Navigation

Use a hybrid navigation model:
- Dashboard at the top;
- installed, activated and user-accessible applications grouped in an expandable sidebar;
- application-specific menus appear when a group is expanded;
- Apps and Settings remain available near the bottom;
- global search, notifications, campus selector and user menu live in the top bar.

The sidebar is generated from module navigation metadata, not a hard-coded list. The server must enforce access on every route and object query; hiding a menu item is not security.

### 3.3 Visual design

Create a consistent premium enterprise SaaS design system:
- deep navy/charcoal navigation;
- light neutral workspace surfaces;
- restrained blue/teal accent;
- accessible typography, spacing, contrast and focus states;
- reusable cards, tables, filters, forms, dialogs, empty states and status indicators;
- responsive desktop, tablet and mobile layouts;
- consistent loading, success, validation and error feedback.

Preserve useful existing workflows while progressively modernising screens. Do not perform a disruptive full redesign without validating the affected workflow.

## 4. Platform architecture

Use four logical layers.

### A. Platform Core

- identity, authentication and sessions;
- school profile and branding;
- campus management and active-campus context;
- users, role assignments and permissions;
- module catalogue, module registry and activation;
- subscription entitlements and licensing client;
- navigation registry and dashboard widget registry;
- audit trail;
- notifications and event dispatch;
- shared files/media and settings;
- API foundations and integration credentials.

### B. School applications

**Academic operations**
- Students and guardians
- Admissions
- Academics: academic years, terms, classes, streams, subjects and teacher allocations
- Attendance
- Examinations, marks, grading and report cards
- Timetable

**Business operations**
- Fees and receivables
- Basic Accounting
- Professional Accounting
- Expenses and purchasing
- Inventory and assets
- Human Resources and Payroll

**Engagement and services**
- Parent Portal
- Student Portal
- Communication
- Help Desk
- Reports and Analytics
- Transport
- Library

### C. BC Labs private extensions

- Only BC Labs can author, sign, approve and distribute modules initially.
- Keep the extension API and package format private to BC Labs for the first release.
- External developer marketplace and third-party submissions are out of scope for now.
- Design stable extension points so a future SDK can be introduced without exposing internal models or bypassing security.

### D. External BC Labs services

- Master licensing/subscription system;
- module catalogue and release metadata;
- AI provider gateway and usage controls;
- central BC Labs support operations.

## 5. Module lifecycle and access rules

Django application code is deployed with the product. A school-level module activation is a database-controlled capability; it is not runtime mutation of Django's INSTALLED_APPS and must never uninstall code or delete data.

Represent these states separately:

1. **Catalogue visibility:** BC Labs allows the school to see the module.
2. **Install eligibility:** the school's plan or entitlement permits installation.
3. **Installed:** module package/code is present and its database migrations are applied.
4. **Activated:** the school has enabled the module.
5. **Subscribed/entitled:** the licensing service confirms the current commercial entitlement.
6. **User accessible:** the signed-in user has the necessary role and permissions.

A module is available in the user's sidebar only when the module is installed, activated, entitled where required, and the user is authorised.

Module metadata must include at least:
- stable technical key and display name;
- description, icon and category;
- version and compatibility range;
- dependencies and optional integrations;
- required permissions;
- navigation entries;
- settings schema;
- migration/upgrade metadata;
- commercial classification (included, paid, trial, internal);
- licence/entitlement key.

Dependency checks must prevent activation of a module whose required dependencies are unavailable. Deactivation hides entry points but preserves records. Uninstalling, if ever supported, must be a separate privileged maintenance operation with dependency checks and data-retention safeguards.

## 6. Licensing and subscriptions

Build a local licensing integration boundary now; connect the remote BC Labs master system later.

The local installation must be able to store:
- installation identifier;
- module entitlement state;
- subscription plan and validity dates;
- last successful verification;
- signed entitlement payload and signature metadata;
- grace-period state;
- licensing events and verification errors.

The remote master system is authoritative for commercial entitlements. The local installation verifies signed responses and caches them securely. It must not trust a client-side flag or a plain editable database boolean as proof of payment.

Support configurable grace periods for temporary connectivity failures. Expiration blocks paid functionality according to policy but never deletes customer data. Provide clear renewal notices and safe read/export paths.

BC Labs controls which modules are offered and which schools may install them. School administrators can install only eligible modules and only if their role grants module-management permission.

## 7. Identity, roles and campus model

- One installation represents one school.
- A school may have multiple campuses.
- A person has one account and may hold different role assignments at different campuses.
- Student identity and permanent student number are separate from campus enrolment and academic-year enrolment.
- A student is enrolled at one campus at a time; transfers preserve historical enrolments and records.
- Parent/guardian accounts may link to multiple children and support multiple authorised guardians.
- Campus selection is context, never an authorisation mechanism by itself.
- Every campus-sensitive view, API, report and background job must scope data on the server.

Role and campus scope are separate. Support school-wide, selected-campus and assigned-campus permissions.

## 8. Accounting architecture

Basic and Professional Accounting share one financial engine and one source of truth.

**Basic Accounting** provides guided everyday workflows: receive money, record expenses, view balances, outstanding fees, daily collections and simple reports. It should not require users to understand debits, credits or journals.

**Professional Accounting** exposes chart of accounts, journals, double-entry ledger, trial balance, financial statements, bank reconciliation, periods and controlled adjustments.

Fees and payment workflows must generate the corresponding financial transactions exactly once. Receipts represent actual payment transactions. Reversals and refunds are new auditable events, not destructive edits. Campus cashbooks reconcile to the central ledger.

## 9. Help Desk

Include a customer-facing Help Desk module with:
- ticket submission, category and priority;
- attachments and conversation history;
- status, assignment and escalation;
- customer-visible replies and internal BC Labs notes;
- knowledge base and FAQs;
- BC Labs-wide support queue across installations.

The Help Desk must not expose another school's tickets or attachments.

## 10. AI architecture

Provide a shared AI service boundary, not direct model calls scattered through modules.

Initial use cases:
- narrative report generation from verified report data;
- academic, attendance and finance trend summaries;
- suggestions and exception detection;
- Help Desk categorisation and response drafting;
- contextual product assistance.

Controls:
- user and campus permissions apply to all retrieved data;
- calculations and totals come from application services, never model guesses;
- AI outputs cite the underlying period/figures where possible and distinguish facts from suggestions;
- require approval for external communications and consequential actions;
- log model/provider, usage, actor, purpose and outcome without unnecessarily storing sensitive prompts;
- support per-school enablement, quotas and future paid AI entitlements.

## 11. Initial Django code organisation target

Keep existing applications working while introducing platform packages incrementally. Do not mass-rename Django apps or rewrite migrations as a first step.

Target logical structure:

```
config/                         # project settings, URLs, ASGI/WSGI
platform_core/
  identity/                     # users, roles, assignments
  tenancy/                      # one-school installation and campuses
  modules/                      # registry, catalogue, activation, dependencies
  navigation/                   # menu registry and visibility policy
  licensing/                    # local entitlement cache and master API client
  audit/                        # append-only audit events
  events/                       # internal event contracts
  ai/                           # provider gateway, policies, usage
  support/                      # shared support foundations if separated
modules/
  students/
  admissions/
  academics/
  attendance/
  examinations/
  timetable/
  fees/
  accounting_basic/
  accounting_pro/
  expenses/
  inventory/
  hr/
  payroll/
  communications/
  parent_portal/
  student_portal/
  helpdesk/
  reports/
  transport/
  library/
ui/
  templates/
  static/
  components/
docs/
tests/
```

This is a target logical organisation, not an instruction to move every current Django app immediately. Existing `accounts`, `schools`, `academics`, `fees`, `results`, `attendance`, `analytics`, `inventory`, `messaging`, `timetable` and other apps should first be mapped to these capabilities. Refactor incrementally with migration compatibility.

## 12. Delivery sequence

### Phase 0 — safety and discovery
- Verify branch isolation and clean development workflow.
- Audit existing apps, models, URLs, templates, migrations, tests and dependencies.
- Identify and remediate committed secrets.
- Establish isolated development settings/database and staging plan.
- Map existing features to the target modules; record gaps and regressions.

### Phase 1 — platform shell
- AcademiaLink branding and design tokens;
- login and hybrid dashboard;
- responsive application shell;
- module registry and navigation registry;
- Apps launcher and dynamic sidebar;
- initial role-aware navigation tests.

### Phase 2 — platform foundations
- campus context and campus-aware access;
- role and permission assignments;
- audit events;
- module dependencies and activation;
- licensing client interface and local entitlement model.

### Phase 3 — existing applications
- migrate and improve existing student, academic, attendance, results, fees, reports and timetable workflows;
- resolve known data correctness and access-control issues;
- preserve historical records and existing client behaviour.

### Phase 4 — commercial and service modules
- shared financial engine and Basic/Professional accounting interfaces;
- Help Desk;
- AI service gateway and first safe reporting assistant.

### Phase 5 — quality and rollout
- automated tests, security review, data migration rehearsal and performance checks;
- staging acceptance;
- explicit approval before any production release.

## 13. Acceptance principles

- A module hidden from a user is also inaccessible through direct URL/API unless permission is granted.
- A module cannot be activated without required dependencies and valid entitlement.
- Deactivation never deletes business data.
- A user cannot access an unauthorised campus by changing a selector or request parameter.
- Basic and Professional Accounting show consistent balances from the same transactions.
- AI summaries reproduce source figures accurately and disclose recommendations as recommendations.
- Help Desk data is isolated by school installation.
- Existing client `main` and production environment remain unchanged.
