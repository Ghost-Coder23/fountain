# AcademiaLink
### The connected operating system for modern schools

**Built by BC Labs** · *Technology that works for business*

AcademiaLink is a modular, web-based school ERP being developed to bring academic, financial, administrative and day-to-day school operations into one connected workspace.

The project is evolving from the original Fountain / EduCore codebase into a broader school management platform. The objective is not simply to replace paper forms. It is to give school leaders, administrators, teachers, bursars, parents and students one dependable place to manage information, complete workflows and understand what is happening across the school.

> **Product vision:** one school, one connected system, one trusted view of its operations — with the flexibility to start with essential modules and grow as the school grows.

---

## Contents

1. [Why AcademiaLink exists](#1-why-academialink-exists)
2. [Vision and product principles](#2-vision-and-product-principles)
3. [Who it serves](#3-who-it-serves)
4. [Core capabilities](#4-core-capabilities)
5. [Multi-campus model](#5-multi-campus-model)
6. [Modular application platform](#6-modular-application-platform)
7. [Parent and student portals](#7-parent-and-student-portals)
8. [AcademiaLink AI](#8-academialink-ai)
9. [Communication Centre](#9-communication-centre)
10. [User experience](#10-user-experience)
11. [Architecture and technology](#11-architecture-and-technology)
12. [Security and privacy](#12-security-and-privacy)
13. [Repository structure](#13-repository-structure)
14. [Local development setup](#14-local-development-setup)
15. [Environment configuration](#15-environment-configuration)
16. [Checks and tests](#16-checks-and-tests)
17. [Deployment](#17-deployment)
18. [Development standards](#18-development-standards)
19. [Current state and roadmap](#19-current-state-and-roadmap)
20. [Contributing and extension direction](#20-contributing-and-extension-direction)
21. [Project information](#21-project-information)

---

## 1. Why AcademiaLink exists

Schools often operate with disconnected tools, spreadsheets, paper records and manual communication. Student information may be duplicated across systems. Teachers, administrators and bursars may work from different records. Parents may have limited visibility into attendance, results and fees. Leadership may need to wait for manual reports to understand performance, finances or outstanding work.

AcademiaLink aims to address these problems through a shared school information system.

It is being designed to help schools:

- Keep student, parent, staff and academic records in one system.
- Manage admissions, enrolment, classes, subjects and academic progression.
- Record attendance and manage examinations, grades and report cards.
- Issue fee invoices, record payments and track balances.
- Coordinate staff, school operations and internal communication.
- Give parents and students secure access to information relevant to them.
- Generate useful academic and operational reports.
- Support multiple campuses without losing central oversight.
- Adopt optional applications as needs and budgets grow.
- Use AI to understand school data while keeping people in control.

The initial market focus is Zimbabwe and Southern Africa, with a product and architecture direction that can support broader adoption across Africa and other regions.

## 2. Vision and product principles

### One connected school workspace
Users should not need to jump between unrelated systems to complete normal school work. Applications should share consistent navigation, terminology, identity and school context.

### Modular by design
A school should be able to install and enable the applications it needs. Essential capabilities form the starting point; additional capabilities can be introduced as the school grows. Module installation, activation, dependencies, roles and subscription entitlements are managed by the platform.

### School-level data boundaries
Each school's operational records must remain within that school's authorised context. Users should only see schools and records for which they have permission.

### Multi-campus without fragmenting the school
A school may operate one campus or several. Each campus can manage its own academic calendar and local operations while the school retains central oversight and shared identity.

### Human decisions, assisted by software
Automation should reduce repetitive work, not remove accountability. AcademiaLink AI is intended to analyse, explain and recommend. It must not independently approve payments, alter student records, publish results or execute other consequential school operations.

### Practical affordability and gradual adoption
The product is intended to serve schools of different sizes and budgets. Schools should be able to start with core operations and adopt more modules over time.

### Reliability over visual tricks
The interface should feel modern and polished, but usability, accessibility, data integrity and predictable behaviour come first. Routine actions should not unnecessarily reload the whole page, lose form state or move the user's scroll position.

## 3. Who it serves

| Role | Typical responsibilities |
|---|---|
| School administrator | School setup, users, roles, configuration, student and staff administration, module access |
| Headteacher / headmaster | Academic oversight, approvals, school performance and operational supervision |
| Central bursar | Central financial oversight, accounting and school-wide financial controls |
| Campus bursar | Campus-level fee collection and cashbook responsibilities within assigned permissions |
| Teacher | Class and subject work, attendance, assessments, marks and learner progress |
| Parent / guardian | View linked children's permitted attendance, results, fee information and communication |
| Student | View their own academic profile, attendance, results, timetable and learning information |
| Platform administrator | Platform support, module catalogue and platform administration, subject to authorised access |

Permissions must be enforced by server-side access checks, not merely by hiding navigation links. Custom roles should allow schools to tailor access while retaining clear boundaries.

## 4. Core capabilities

The application is organised into connected functional areas. This section describes product scope; the completeness of individual workflows varies and must be verified against the implementation and tests before being considered production-ready.

### Student information and admissions
- Maintain student profiles and admission details.
- Organise students into grades, forms, classes and sections.
- Capture parent or guardian relationships.
- Support admissions and enrolment workflows.
- Support transfers and progression between classes and campuses.
- Retain a student's permanent student number across campus transfers.

### Academic administration
- Configure academic years, terms and campus calendars.
- Manage class levels, streams, subjects and curriculum structures.
- Assign teachers to relevant classes and subjects.
- Support primary and secondary school structures.
- Configure academic progression rules to suit each school.

### Attendance
- Record attendance against the relevant class and session.
- Review attendance history and summaries.
- Provide appropriate views to teachers, administrators, parents and students.
- Restrict parent and student access to the correct linked or personal records.

### Examinations and results
- Record continuous assessment and examination marks.
- Apply configurable grading scales and assessment weights.
- Support result review and approval workflows.
- Produce learner results and report cards.
- Support class ranking and academic reporting where configured.
- Preserve approval and locking controls around published academic records.

### Timetabling
- Configure teaching periods and school schedules.
- Organise classes, teachers, subjects and rooms into timetables.
- The intended workflow includes conflict detection, timetable review and publishing.
- Support the grade and form structures used by the school.

### Fees and financial operations
- Configure fee structures and student charges.
- Generate and manage invoices.
- Record payments and issue receipts.
- Track balances, arrears, credits and adjustments.
- Support campus-level collection with appropriate central oversight.
- Protect financial records from casual deletion.

### Accounting
The product direction separates straightforward school cash handling from fuller accounting:

- **Basic Accounting** is intended for accessible day-to-day income, expenditure and cashbook workflows.
- **Full Accounting** is a separate, more advanced application intended for formal accounting workflows and authorised finance roles.

Financial workflows require careful reconciliation, auditability and professional review before statutory or production use.

### Human resources and payroll
The HR and Payroll application is intended to support staff records and school payroll workflows, with Zimbabwe-specific requirements considered in its design. Payroll rules, statutory calculations, remittances and payslips must be validated against current local requirements by qualified payroll and accounting practitioners before real payroll use. Demonstration data or illustrative rates must never be treated as statutory values.

### Other school operations
The codebase also contains application areas for inventory, library, hostel, transport, canteen, student discipline, reports, analytics, notifications, audit trail, configuration and access control, and learning management.

## 5. Multi-campus model

AcademiaLink is designed around a school that may have one or multiple campuses. Campuses are not intended to behave as unrelated schools.

The target operating model includes:

- Each campus manages its own academic calendar and local academic operations.
- A student has one permanent student number across the school.
- A student belongs to one campus at a time.
- A parent or guardian account can be linked to multiple children, including children at different campuses.
- Student transfers preserve identity and carry outstanding fee balances through the appropriate transfer process.
- Each campus has a headteacher or designated campus leader.
- Campus bursars manage campus responsibilities; a central bursar oversees school-wide finance.
- Campus or central bursars may collect fees according to configured permissions.
- Staff may work across campuses where authorised.
- Campus creation is restricted to authorised school administrators.
- The school has a unified parent/student portal with information scoped to each linked child.
- The intended financial model combines a central ledger with campus-level cashbooks and a traceable audit history.

Campus boundaries must be enforced in server-side queries and permissions. A campus selector in the interface is not a security boundary by itself.

## 6. Modular application platform

AcademiaLink uses an application catalogue inspired by modern ERP application launchers.

The intended user experience is:

1. A user opens the school workspace.
2. The workspace displays applications available to that user.
3. The user opens the catalogue to discover available applications.
4. An application detail view explains its purpose and publisher.
5. An authorised user installs an available application.
6. The application is activated only when dependencies and subscription entitlements are satisfied.
7. Installed and accessible applications appear in workspace navigation.

The platform models module definitions, dependencies, school installations, activation state, allowed roles and subscription entitlement status.

Important lifecycle distinctions:

- **Available** means the module is offered by the catalogue.
- **In development** means it is not yet generally available for school installation.
- **Planned** means it is on the product roadmap.
- **Installed** means the school has registered the application.
- **Enabled** means the application is active, subject to role and entitlement checks.
- **Entitlement** represents the school's subscription state where a paid module requires one.

Installing or uninstalling a module must not silently delete business records. Financial applications have additional protections because of the importance of historical financial data.

The longer-term direction includes a BC Labs platform service for subscription verification and a controlled extension ecosystem. The current extension-submission model is a review reference; submitted repository code must not be executed automatically by the school application.

## 7. Parent and student portals

The portals are dedicated role experiences, not unrestricted views of the administration workspace.

### Parent portal
A parent should be able to:
- View the children linked to their parent account.
- Switch between children where more than one child is linked.
- View permitted attendance information.
- View published results and report information.
- View fee statements and balances where enabled.
- Receive relevant school announcements and communication.
- Access children across campuses without gaining access to unrelated students.

### Student portal
A student should be able to:
- View their own profile and admission information.
- See their class and campus information.
- View their own attendance.
- View published results and report cards.
- Access their timetable and learning resources as those workflows are enabled.
- Receive relevant school notices and announcements.

Parent access is based on verified parent-to-student relationships. Student access is limited to the student's own record. These boundaries must be tested for allowed and denied cases, including cross-school and cross-campus scenarios.

## 8. AcademiaLink AI

AcademiaLink AI is intended to be a school-aware assistant that helps authorised users understand information already held in the ERP.

### Two complementary AI experiences
- **AI Assistant:** a dedicated chat experience for questions, analysis and supported file workflows.
- **Contextual AI:** assistance embedded in relevant modules, so users can ask questions in context without leaving their current work.

Opening the AI Assistant should open the chat. Provider configuration belongs in a separate AI Provider Settings area and should only be accessible to authorised administrators.

### Intended AI capabilities
- Answer questions using school data the current user is authorised to access.
- Explain reports, trends and operational summaries.
- Identify patterns, anomalies and areas that may need attention.
- Help interpret academic and attendance information.
- Assist with report preparation and supported document or spreadsheet workflows.
- Offer recommendations and next steps in natural language.

### Human-in-the-loop rule
AI is recommendation-only. It may analyse, explain and suggest. It must not independently:
- Change student or staff records.
- Mark attendance or enter marks.
- Approve or publish examination results.
- Create, approve or record financial transactions.
- Change payroll or statutory values.
- Send communications or perform other consequential operational actions.

A person with the appropriate permission must review the recommendation and perform the actual action through the normal application workflow.

### Provider configuration and fallback
The provider layer is intended to support configurable providers, including:

- OpenRouter
- OpenAI
- DeepSeek
- Groq
- Anthropic (Claude)
- Google Gemini

Schools should be able to configure multiple provider credentials, including multiple keys for the same provider. The intended fallback mechanism tries active credentials in priority order when a provider request fails. Provider keys are encrypted at rest and should never be displayed again after saving.

Provider availability, model identifiers, quotas, pricing and regional availability are controlled by each provider and can change. Schools are responsible for their provider accounts and usage costs.

AI answers must respect the user's school, campus, role and record-level permissions. AI must not become a route around the ERP's normal access controls.

## 9. Communication Centre

Communication is organised under one **Communication Centre**, rather than scattering external messaging tools across unrelated applications.

The centre is intended to bring together:
- Internal school conversations.
- Email.
- SMS.
- WhatsApp.
- Message templates.
- Recipient and consent management.
- Campaign preparation and history.
- Provider connection settings.

Channel credentials are school-specific and should be stored securely. Communication must respect consent, school policies and applicable law.

**Important implementation boundary:** a channel configuration or campaign screen does not prove a message has actually been sent. Provider dispatch, delivery receipts, retries, opt-out handling and operational monitoring must be implemented and verified before a channel is represented as production-ready. The application must never report successful delivery when a provider has not confirmed it.

## 10. User experience

AcademiaLink aims for a clean, premium and approachable interface.

The design direction includes:
- A modern application launcher with clear visual application tiles.
- Consistent installed-app navigation.
- Light appearance as the default, with a restrained professional visual language.
- Responsive layouts for desktop, tablet and mobile.
- Clear forms, tables, filters, dashboards and empty states.
- Useful icons and visual feedback.
- Subtle animations and hover states that do not interfere with work.
- Consistent detail pages and navigation patterns across modules.

### Interaction and no-refresh expectations
Routine actions should preserve the user's context. Where practical, operations such as sending a chat message, saving a setting, marking attendance, recording a payment or installing an application should update the affected area without reloading the whole page.

The interface should preserve:
- Current scroll position.
- Conversation position and input state.
- Relevant filters and selected records.
- Clear success, validation and error messages.

Full-page navigation is appropriate when moving to a genuinely different page or workflow. It should not be the accidental result of an ordinary in-place action.

## 11. Architecture and technology

AcademiaLink is a Django-based web application organised into domain-specific Django apps.

### Main technologies

| Area | Technology |
|---|---|
| Backend | Python and Django |
| Database | PostgreSQL in hosted deployments; Django-supported database configuration for development |
| Frontend | Django templates, HTML, CSS, JavaScript and Bootstrap |
| API | Django REST Framework |
| Production application server | Gunicorn |
| Static assets | WhiteNoise |
| Database configuration | dj-database-url |
| Documents and reports | ReportLab |
| Spreadsheet processing and export | openpyxl |
| Image processing | Pillow |
| Secure credential storage | cryptography / Fernet |
| HTTP provider integrations | requests |
| Hosting configuration | Render configuration is included |

The codebase is a **modular monolith**: domain areas are separated into Django applications while sharing one deployment and common identity, school context and business rules. This keeps the system straightforward to develop and deploy while allowing individual domains to evolve independently.

### Architectural responsibilities
- **Accounts and schools** manage identity, memberships, school records and campus relationships.
- **Core** manages the application catalogue, module installation, access services and workspace experience.
- **Domain applications** own their specific business workflows and records.
- **Middleware and shared services** provide request context and common security or operational behaviour.
- **Templates and static assets** provide the browser interface.
- **API applications** expose supported integration and synchronisation endpoints.
- **Provider adapters** connect optional external services such as AI, email, SMS and WhatsApp.

### Multi-school data model
The platform uses explicit school relationships across operational records and school memberships. Queries and mutations must always be scoped to the active school and, where applicable, the user's campus assignment and role.

Do not assume that a user belongs to only one school, that a parent has only one child, or that a school has only one campus.

## 12. Security and privacy

School systems contain sensitive information about children, families, staff, academic performance and finances. Security is a core product requirement.

Development must preserve:
- Authentication for protected workflows.
- Server-side role and permission enforcement.
- School-level data isolation.
- Campus-level restrictions where relevant.
- Parent-to-child relationship checks.
- Student self-record access restrictions.
- CSRF protection for browser forms.
- Safe handling and validation of uploaded files.
- Secure password handling through Django authentication.
- Encrypted storage of provider credentials.
- No secrets committed to source control.
- Audit records for important changes and actions.
- Safe error handling that does not leak credentials or private records.

### AI and external providers
When AI is enabled, relevant user prompts and the context needed to answer them may be sent to the school's selected AI provider. Schools must understand the provider's privacy terms, data handling, retention and billing arrangements before enabling AI for real student or staff information.

Never put API keys, passwords, production database credentials, secret tokens or private student data in source code, issue comments or commit messages.

### Production readiness
Security controls in code are only one part of production readiness. A real deployment also requires secure environment configuration, HTTPS, backups, restore testing, monitoring, access reviews, incident procedures and an appropriate privacy and data-protection review.

## 13. Repository structure

The repository is organised by Django application and shared project infrastructure. Key areas include:

    .
    ├── accounts/          # Authentication, user accounts and access flows
    ├── academics/         # Students, classes, subjects and academic records
    ├── ai/                # AI assistant, provider settings and AI workflows
    ├── analytics/         # Dashboards and analytical views
    ├── api/               # API endpoints and synchronisation
    ├── attendance/        # Attendance workflows
    ├── audittrail/        # Audit history
    ├── canteen/           # Canteen operations
    ├── configcenter/      # School configuration and control centre
    ├── core/              # Workspace, app catalogue and shared platform rules
    ├── discipline/        # Student discipline workflows
    ├── educore_project/   # Django settings, root URLs and WSGI/ASGI
    ├── fees/              # Fees, invoices, payments and statements
    ├── finance/           # Accounting and finance workflows
    ├── hostel/            # Hostel operations
    ├── hr/                # Human resources and payroll
    ├── inventory/         # Inventory and stock
    ├── library/           # Library operations
    ├── lms/               # Learning management
    ├── messaging/         # Communication Centre and messaging
    ├── middleware/        # Request and tenant-related middleware
    ├── notifications/     # In-app notifications
    ├── reports/           # Reporting and document generation
    ├── results/           # Assessments, grading and results
    ├── schools/           # School, campus and school membership models
    ├── static/            # CSS, JavaScript, icons and images
    ├── templates/         # Shared and application templates
    ├── timetable/         # Timetabling
    ├── transport/         # School transport
    ├── requirements.txt   # Python dependencies
    ├── render.yaml        # Render deployment configuration
    └── manage.py          # Django management entry point

Other project documentation:
- **API_DOCUMENTATION.md** — API notes; review against current endpoint implementation before relying on it.
- **PRODUCTION_SETUP.md** — deployment guidance that may contain legacy EduCore naming and infrastructure assumptions.
- **PROJECT_SUMMARY.md** — historical summary of the original Fountain / EduCore project.
- **.env.example** — example environment variables.

## 14. Local development setup

### Requirements
- Python 3.11 or 3.12 (the CI workflow tests supported Python versions).
- pip and Git.
- A database supported by the configured Django settings. PostgreSQL is recommended for production-like development.
- Provider accounts only when testing external integrations such as AI, email, SMS or WhatsApp.

### Clone the repository

    git clone https://github.com/Ghost-Coder23/fountain.git
    cd fountain
    git checkout academialink

The active development branch is currently academialink. The repository name is historical; the product name is AcademiaLink.

### Create and activate a virtual environment

Linux / macOS:

    python3 -m venv .venv
    source .venv/bin/activate

Windows PowerShell:

    py -m venv .venv
    .venv\Scripts\Activate.ps1

### Install dependencies

    python -m pip install --upgrade pip
    pip install -r requirements.txt

### Configure environment variables
Create a local .env file based on .env.example. Use unique local secrets and database credentials. Do not commit the populated .env file.

### Apply migrations and create an administrator

    python manage.py migrate
    python manage.py createsuperuser

### Start the development server

    python manage.py runserver

Open the local URL printed by Django, usually http://127.0.0.1:8000/.

The exact first-run school setup depends on the current account and school onboarding workflow. Use a dedicated test school and synthetic records for development.

## 15. Environment configuration

The repository's .env.example documents the main environment settings. The exact settings consumed by Django should be checked in educore_project/settings.py before deployment.

| Variable | Purpose |
|---|---|
| DJANGO_SECRET_KEY | Django signing and security secret. Use a strong, unique value. |
| DJANGO_DEBUG | Enables or disables Django debug mode. Must be disabled in production. |
| DB_NAME | Database name where the configured backend uses individual connection settings. |
| DB_USER | Database username. |
| DB_PASSWORD | Database password. |
| DB_HOST | Database host. |
| DB_PORT | Database port. |
| DATABASE_URL | Common hosted-database connection string where supported by settings. |
| ACADEMIALINK_AI_ENCRYPTION_KEY | Stable secret used to derive the encryption key for stored AI provider credentials. |
| ACADEMIALINK_AI_MAX_TOKENS | Default AI response token ceiling where used by the AI service. |

Keep the AI encryption secret stable across deployments and backups. Changing it without a planned credential re-encryption process can make previously stored provider keys unreadable.

External provider credentials should be entered through the appropriate school settings interface, not placed in source code or committed environment files.

## 16. Checks and tests

Run the Django test suite:

    python manage.py test

Run Django's system checks:

    python manage.py check

Check migration consistency:

    python manage.py makemigrations --check --dry-run

The GitHub Actions workflow runs automated checks across supported Python versions, including migration checks, the test suite and static collection.

Tests should cover both successful and denied access. For school ERP workflows, a successful response for an authorised user is not enough: tests should also prove that another school, campus, parent or student cannot access records outside their permissions.

When adding or changing a module, include tests for:
1. Normal authorised use.
2. Invalid and incomplete input.
3. Role and permission boundaries.
4. School and campus isolation.
5. Relevant state transitions.
6. Failure handling for external providers.
7. In-place UI behaviour where applicable.
8. Migrations and compatibility with existing records.

## 17. Deployment

The repository includes a Render deployment configuration. Hosted deployments should use:
- A managed PostgreSQL database.
- A secure production secret key.
- DEBUG disabled.
- Correct allowed hosts and trusted origins.
- HTTPS.
- Gunicorn as the application server.
- Static asset collection and serving.
- Persistent media storage appropriate to the deployment.
- Automated database backups and tested restore procedures.
- Health checks, error monitoring and deployment alerts.

The current Render configuration should be reviewed before creating or changing production infrastructure. A staging environment should be used for acceptance testing before production release.

### Release discipline
- Develop and test on a feature or designated development branch.
- Keep production/main protected.
- Run the full CI suite.
- Review migrations and data impact.
- Verify the staging deployment and key workflows.
- Obtain explicit approval before production deployment or merging to the production branch.

A successful Git commit does not mean a staging or production deployment is live. Confirm the deployment's commit SHA and health before reporting a release as deployed.

## 18. Development standards

AcademiaLink is a long-running product, not a one-off demo. Changes should be made in small, reviewable increments.

### Code standards
- Keep business rules in domain services or appropriate model/form validation rather than duplicating them in templates.
- Scope queries to the active school and campus.
- Use Django's ORM safely and avoid raw SQL unless justified.
- Validate user-supplied data on the server.
- Use transactions for multi-step operations that must remain consistent.
- Keep external provider calls behind service/adaptor boundaries.
- Never fabricate provider success, message delivery, payment completion or deployment status.
- Avoid deleting financial or academic history to simplify a workflow.
- Add migrations for schema changes.
- Add automated tests for new behaviour and regressions.
- Keep documentation aligned with actual application behaviour.

### User experience standards
- Preserve scroll position and entered data during in-place actions.
- Avoid unnecessary full-page refreshes.
- Keep feedback close to the action that caused it.
- Use clear loading, empty, success and failure states.
- Ensure keyboard and mobile usability.
- Keep application navigation consistent.
- Do not expose administrator-only configuration screens to ordinary parent, student or teacher users.

## 19. Current state and roadmap

AcademiaLink is under active development. The repository contains a substantial set of Django applications and workflows, but the presence of an application folder, URL route or dashboard card does not prove every workflow is complete or production-ready.

The following roadmap describes product direction and work that must be verified or completed. It is not a claim that every item is already finished.

### Product foundation
- [x] Django application organised into domain-specific apps.
- [x] School and user membership foundations.
- [x] Application catalogue and per-school module installation model.
- [x] Shared workspace and role-aware navigation foundation.
- [x] Automated test and deployment configuration.
- [ ] Complete end-to-end acceptance testing for every enabled module.
- [ ] Complete operational monitoring, backup and restore drills.

### Academic and learner workflows
- [x] Core student, class, subject and results application areas exist.
- [x] Attendance, timetable and reporting application areas exist.
- [ ] Complete admissions, transfer and progression edge cases.
- [ ] Verify grading and report-card configurations against real school policies.
- [ ] Complete timetable conflict detection and publishing acceptance tests.
- [ ] Complete parent/student portal testing across linked children and campuses.

### Finance, HR and operations
- [x] Fees and finance application areas exist.
- [x] HR and payroll application area exists.
- [x] Inventory, library, hostel, transport and canteen application areas exist.
- [ ] Complete finance reconciliation, accounting controls and audit coverage.
- [ ] Obtain qualified review of Zimbabwe payroll and statutory calculations before real payroll use.
- [ ] Complete operational workflows and access tests for each supporting application.

### AI and communication
- [x] Dedicated AI application and provider configuration foundation.
- [x] Provider integrations are structured around configurable providers.
- [x] Communication Centre models and channel configuration foundation.
- [ ] Verify multiple-key fallback behaviour and provider failure scenarios in CI and staging.
- [ ] Complete school-data permission filtering for every AI context and tool.
- [ ] Complete contextual AI coverage across target modules.
- [ ] Complete message dispatch, delivery tracking, retries and consent enforcement before enabling real campaigns.
- [ ] Verify provider cost, usage limits and school-level usage reporting.

### Platform and ecosystem
- [x] Module catalogue and dependency model.
- [x] School-level installation and entitlement state model.
- [ ] Complete external subscription verification with the BC Labs platform service.
- [ ] Establish a secure, reviewed developer extension lifecycle.
- [ ] Publish user, administrator and developer documentation for supported workflows.

### Release readiness
Before a module is labelled production-ready, it should have:
- A complete user workflow, not just a dashboard or form.
- Correct permissions and tenant/campus isolation.
- Validation and safe failure handling.
- Tests for important success and failure paths.
- Auditability for consequential changes.
- Usable mobile and desktop layouts.
- Documentation and support guidance.
- Verified staging behaviour.

## 20. Contributing and extension direction

The project is developed under BC Labs' product direction. Contributions should follow the project's security, testing and architectural standards.

Before submitting a change:
1. Understand the relevant domain application and shared access services.
2. Avoid broad refactors when a focused fix is sufficient.
3. Add or update automated tests.
4. Add migrations where the data model changes.
5. Update documentation when behaviour or setup changes.
6. Confirm the change does not weaken school or campus boundaries.
7. Report exactly what was tested and what remains unverified.

The longer-term product direction is to support a controlled developer ecosystem. Extensions should have explicit manifests, declared dependencies and permissions, versioning, validation and review. Untrusted extension code must not be executed simply because a repository URL was submitted.

## 21. Project information

- **Product name:** AcademiaLink
- **Publisher:** BC Labs
- **Tagline:** Technology that works for business.
- **Historical repository name:** fountain
- **Current development branch:** academialink
- **Framework:** Django
- **Primary product domain:** School ERP and school operations
- **Intended first market:** Zimbabwe and Southern Africa, with a broader regional and international direction.

This README describes the product vision, architecture and development direction. It should be maintained as the source of truth for the project's purpose, while module-specific user guides and technical documents describe the exact workflows currently supported.

---

*AcademiaLink — one connected workspace for the whole school.*

## LMS video and media storage

LMS lessons support secure YouTube and Vimeo embeds, plus uploaded MP4, WebM, and OGV videos (up to 500 MB). Uploaded videos and lesson resources use Django's default media storage backend.

For the current Render staging test service, direct local uploads are enabled when Render reports a service name containing `staging`. You can also explicitly set `LMS_ALLOW_LOCAL_VIDEO_UPLOADS=true`. These test uploads are stored on the service filesystem and can be lost after a restart, redeploy, or instance replacement; use small test clips and do not treat this as durable storage.

For production, configure an S3-compatible bucket and set `LMS_ALLOW_LOCAL_VIDEO_UPLOADS=false` before accepting real school content. Set these environment variables on the application service:

- `AWS_STORAGE_BUCKET_NAME` — bucket name (enables durable LMS uploads)
- `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` — storage credentials
- `AWS_S3_REGION_NAME` — bucket region, when required by the provider
- `AWS_S3_ENDPOINT_URL` — optional endpoint for S3-compatible providers
- `AWS_S3_CUSTOM_DOMAIN` — optional CDN/custom media domain

Keep the bucket private and allow the application credentials to read/write objects. Media URLs are signed by default. Do not enable local video uploads in production on an ephemeral filesystem; the application enables LMS uploads automatically when `AWS_STORAGE_BUCKET_NAME` is configured. In development, local uploads can also be enabled explicitly with `LMS_ALLOW_LOCAL_VIDEO_UPLOADS=true`.

Students can watch uploaded videos in the built-in HTML5 player. Completing playback marks that lesson complete automatically; embedded YouTube/Vimeo lessons retain the explicit **Mark as complete** action because provider-specific playback tracking is not enabled yet.
