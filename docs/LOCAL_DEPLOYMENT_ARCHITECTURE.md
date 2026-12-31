# AcademiaLink Local-First Deployment Architecture

**Branch:** `academialink`  
**Decision:** Support both single-computer standalone deployments and school LAN deployments. Cloud synchronisation is optional.  
**Primary constraint:** A local school installation must be a complete, independently operable AcademiaLink deployment. It must not depend on internet access or the hosted cloud service for normal school operations.  
**Web protection:** Local desktop/server components are independently installed, run and released. They must not change or destabilise the existing hosted web ERP.

## 1. Product and deployment model

AcademiaLink has one product, one domain model and one Django codebase, with multiple clients and deployment targets:

1. Hosted cloud deployment.
2. Local standalone deployment on one school computer.
3. Local-network deployment hosted by one school computer/server and accessed by other school computers.
4. Optional, explicitly enabled cloud backup/synchronisation for a local deployment.

The local deployment is not a browser cache, PWA, or reduced offline mode. It owns a complete local database and file store and can perform the school's licensed, installed and role-authorised workflows without internet.

### 1.1 Standalone mode

One computer contains:
- AcademiaLink Desktop shell.
- Local AcademiaLink Django application service.
- Local PostgreSQL database.
- Local media/document storage.
- Background service manager, health checks and backup scheduler.

The desktop shell connects to the local service over loopback only. The school can use the same computer while completely disconnected from the internet. If the desktop shell crashes, the local Django service and database remain running; the user can reopen the desktop app or use an authorised local browser as a recovery path.

### 1.2 Local-network mode

One school-owned computer acts as the local server and hosts:
- Django application service.
- PostgreSQL.
- Media/document storage.
- Backup and optional sync services.

Other authorised computers on the school's LAN/Wi-Fi run the AcademiaLink Desktop client and connect to the host's private LAN address or school-local DNS name. The server is not exposed directly to the public internet. Firewall rules restrict access to the school network; user authentication and application permissions remain mandatory on every request.

If the host computer is shut down, other clients cannot access the local system until it is running again. The host should therefore be a reliable, backed-up computer; for larger schools, a dedicated small server is preferable to an ordinary staff workstation.

### 1.3 Cloud mode

The existing hosted web ERP continues to run independently. It uses the same Django domain logic and APIs but its own infrastructure and database. Local deployments must not depend on hosted infrastructure for login, authorisation, database access, licence validation or ordinary school workflows once locally activated.

## 2. Logical architecture

```
                 LOCAL SCHOOL DEPLOYMENT
  ┌──────────────────────────────────────────────────────┐
  │  Desktop client(s) / authorised local browser        │
  │       │ localhost (standalone) / HTTPS or LAN        │
  │       ▼                                              │
  │  AcademiaLink local application service              │
  │  Django views + APIs + domain services + permissions │
  │       │                         │                    │
  │       ▼                         ▼                    │
  │  Local PostgreSQL          Local file storage        │
  │       │                         │                    │
  │       └──────────┬──────────────┘                    │
  │                  ▼                                   │
  │       Backup + optional sync agent                   │
  └──────────────────┬───────────────────────────────────┘
                     │ Internet only when enabled
                     ▼
           Optional AcademiaLink cloud services
           Backup / controlled replication / updates

  Existing hosted web ERP remains a separate deployment
  with its own app service, database and release lifecycle.
```

The desktop shell is a client, not the server. It must never be the only process responsible for running the school database or Django application. The local application service and database run independently as managed operating-system services.

## 3. Technology decisions

### Desktop client

Use Electron as the initial desktop shell because it can host the existing AcademiaLink web interface without requiring a second ERP UI to be written. The desktop app loads the local Django interface in standalone/LAN mode and the hosted interface in cloud mode when configured.

Security requirements:
- Context isolation enabled.
- Node integration disabled for rendered application content.
- Strict Content Security Policy.
- No arbitrary remote content or untrusted navigation.
- Secure IPC allow-list for native capabilities.
- OS-protected credential storage.
- Signed installers and signed application updates.
- Desktop shell failure must not terminate the local server/database services.

Electron is not the local backend and does not replace Django.

### Local application service

Reuse the existing Django project, authentication, permission checks, forms/views, APIs and domain services. Do not fork a separate local ERP implementation. Package a supported Python runtime and application dependencies for local installation. Run Django through a production-capable WSGI/ASGI server as an operating-system service; do not use Django's development server in production.

### Database

Use PostgreSQL for both hosted and local deployments. Keep migrations compatible with the supported local PostgreSQL version. The local database is authoritative for that school's local deployment.

### File storage

Store uploaded documents, profile images, generated reports and LMS files in a managed local media directory. Database backups and file backups must be coordinated so restored records do not reference missing files.

### Initial platform

Prioritise Windows 10/11 64-bit for the first local installer, subject to a documented supported-version matrix. Design packaging so Linux server deployment and macOS desktop clients can be considered later without changing the domain model.

## 4. Feature availability and role permissions

When online or offline, a local deployment exposes all features that are:
- installed/enabled for that school;
- included in the school's local product entitlement; and
- authorised for the signed-in user's role, campus and assignments.

There is no separate "offline feature set" for normal local operation. The distinction is whether a feature depends on an external service.

Local-capable workflows should include students/admissions, academics, attendance, examinations, timetable, fees, accounting, HR/payroll, reports, assets, maintenance, transport, and locally stored LMS content, subject to the same server-side validations and permissions as cloud mode.

External integrations need explicit capability handling:
- Online payment gateways: unavailable without connectivity; allow controlled recording of cash/offline payments if existing accounting rules permit, with receipts and audit trail.
- Email and WhatsApp: queue messages locally and send only when the configured provider is reachable; show pending/failed delivery.
- Maps/geocoding: use downloaded/cached map data only where licensing and storage permit; otherwise show locally stored route and stop information.
- AI: local AI requires a separately installed compatible model and adequate hardware; cloud AI providers require internet. The app must clearly show which AI mode is available.
- External identity, SMS, cloud storage and other APIs: never make them hard dependencies for ordinary local login or school operations.

## 5. Local network and security

- Bind standalone services to loopback only.
- In LAN mode, bind only to the configured private network interface.
- Never expose PostgreSQL directly to client computers; all clients communicate through Django.
- Use HTTPS for LAN connections with a managed local certificate/trust setup. Do not silently fall back to insecure public exposure.
- Require unique user accounts; do not use a shared school-wide login.
- Apply school, campus, role, module, record and action permissions on the server for every request.
- Keep secrets in OS-protected storage and restrict filesystem permissions.
- Encrypt backups and sensitive local data at rest where supported.
- Provide automatic session timeout, audit logs, login throttling and administrator-controlled account recovery.
- Support local admin recovery without a cloud connection, with audited, secure recovery procedures.
- Keep the local server off the public internet by default. Remote access, if later offered, must use a separately secured VPN/relay design.

## 6. Optional cloud backup and synchronisation

Cloud synchronisation is opt-in per school and must never be required for local operation. Provide separate, clearly labelled controls for:
1. Encrypted cloud backup/restore.
2. Data synchronisation/replication with a hosted AcademiaLink environment.
3. Software update checks/downloads.

A school may enable backup without enabling live data synchronisation.

### Critical consistency rule

The first release must not implement unrestricted multi-master synchronisation where users can edit the same school records independently in both local and cloud databases. That creates unsafe conflicts for balances, payments, payroll, student enrolments, results and audit history.

For the initial local product:
- The local database remains the active write authority.
- Cloud backup uploads encrypted backup sets and verifies restore metadata/checksums.
- If record-level replication is introduced, it must use a documented, versioned change log, stable entity IDs, idempotent operation IDs, ordering, acknowledgements, retry and conflict queues.
- Financial postings, payroll approvals, published results, student transfers and permission changes must never be silently merged or overwritten.
- A school must choose a controlled migration/cutover process before switching its active write authority between local and cloud.
- Sync status must show last successful sync, pending changes, errors and conflicts.

Future true bidirectional sync requires explicit conflict policies per domain, server-side reconciliation and acceptance tests. It is a separate phase, not a hidden property of the first installer.

## 7. Backup, restore and disaster recovery

- Schedule automatic local database backups.
- Back up media files as well as PostgreSQL.
- Support encrypted removable-drive backups for schools with no internet.
- Offer optional encrypted off-site cloud backups.
- Retain multiple restore points and protect backups from ordinary user deletion.
- Provide an administrator-visible backup health indicator and last successful backup time.
- Test full restoration onto a replacement computer, including media and configuration.
- Document the recovery point objective and recovery time objective for each deployment profile.
- Do not treat RAID or file synchronisation as a backup.

A school should be able to restore its local installation on replacement hardware without depending on a cloud login.

## 8. Updates and support

- Local application updates are downloaded only when internet is available or supplied through an approved offline installer/USB process.
- Verify installer signatures and package integrity before applying updates.
- Back up database and media before schema migrations.
- Use backward-compatible expand-and-contract migrations.
- Run health checks and migration preflight checks before switching versions.
- Keep a rollback/recovery plan; database rollback must use tested backups or forward-fix migrations, not assume every migration is reversible.
- Do not automatically update during school operating hours without an administrator-approved maintenance window.
- Local update failures must not affect the hosted web deployment, and hosted deployments must not be restarted by local updates.

## 9. Mobile clients on local deployments

The unified native AcademiaLink Android app should be able to connect to the local server when the phone is on the school's Wi-Fi/LAN and the administrator enables mobile access. It authenticates against the local Django service and receives the same server-side permissions and role workspaces.

When outside the school network, the phone cannot reach the local installation unless a separately secured remote-access path is configured. Optional cloud synchronisation does not automatically imply remote access to the local server.

The driver GPS workspace remains part of the one unified AcademiaLink Android app. GPS events captured while disconnected can be queued locally and submitted to the local server when connectivity to that server returns.

## 10. Deployment profiles

| Capability | Standalone PC | School LAN | Hosted cloud |
|---|---|---|---|
| Internet required for normal school work | No | No | Yes |
| Local PostgreSQL | Yes | Yes, on host | No |
| Local media storage | Yes | Yes, on host | Cloud/server storage |
| Multiple computer access | One computer | Yes | Yes |
| Desktop install | Yes | Yes, on clients | Optional client |
| Local browser access | Loopback | LAN | Internet |
| Optional cloud backup | Yes | Yes | Provider backups |
| Optional data sync | Controlled future phase | Controlled future phase | Controlled future phase |

## 11. Failure isolation requirements

1. Desktop shell crash does not stop Django, PostgreSQL, backup or sync services.
2. Django service restart does not corrupt PostgreSQL or media files.
3. PostgreSQL failure does not affect the separate hosted deployment.
4. Local installer, migration or update failure cannot deploy to or restart the hosted web application.
5. Hosted cloud outage does not stop a locally activated school installation.
6. Internet outage does not stop local authentication or normal local workflows.
7. A LAN host outage is clearly reported to client computers; clients do not silently switch to a different database.
8. Cloud sync failure queues/retries safely and never blocks local transactions.
9. Desktop and Android clients cannot bypass Django permissions by reading another user's local cached data.

## 12. Delivery phases

### Phase A — Discovery and packaging audit
- Audit current Django settings, static/media handling, database extensions, background jobs, scheduled tasks, email, payment, maps, AI and external dependencies.
- Identify production startup commands and all services needed for a complete school installation.
- Confirm supported Windows versions, local hardware requirements and storage sizing.

### Phase B — Local server foundation
- Create an isolated local deployment configuration and installer/service manager.
- Install PostgreSQL, Django runtime, static assets and media directories.
- Provide first-run school setup, local admin creation and health checks.
- Verify operation with network interfaces disconnected.

### Phase C — Desktop application
- Create the Electron desktop shell around the existing AcademiaLink interface.
- Add standalone localhost and configured LAN/cloud connection profiles.
- Add secure session handling, connection status and native installer.
- Ensure closing/crashing the shell does not stop the server service.

### Phase D — LAN and mobile access
- Add secure host discovery/configuration, LAN TLS, firewall guidance and client onboarding.
- Connect the unified Android app to the local server over school Wi-Fi.
- Validate concurrent users and LAN permission boundaries.

### Phase E — Backup and optional cloud services
- Deliver encrypted local backup and restore first.
- Add opt-in encrypted cloud backup.
- Design and validate record-level sync separately before enabling it for any production school.

### Phase F — Acceptance and release
- Test all enabled modules and role workflows offline.
- Test standalone, LAN, power loss, process crash, disk-full, backup restore, update failure and cloud outage.
- Test multiple concurrent users and campus/tenant boundaries.
- Pilot with a school before general release.

## 13. Release acceptance criteria

- A fresh standalone install completes without internet after the installer and required packages are available.
- A school can sign in and use all locally supported, installed and role-authorised modules with the internet disconnected.
- A LAN installation supports multiple authorised computers without internet.
- The local system retains records after restart and power loss, subject to database durability guarantees.
- The desktop shell can crash or be closed without stopping the local backend/database.
- The existing hosted web ERP remains operational and is not changed by local installation, updates or failures.
- Cloud backup/sync is off unless explicitly enabled by an authorised school administrator.
- Backup restore recovers database, media and essential configuration on replacement hardware.
- No payment, payroll, result, student or audit records are silently overwritten by sync.
- Android can connect to the local server on the school LAN when enabled.
- CI independently tests the hosted web app and local deployment packaging.

## 14. Immediate engineering sequence

1. Audit the current repository for deployment dependencies and identify any external-service assumptions that prevent fully offline operation.
2. Define local deployment settings, service lifecycle, file layout, backup/restore and health-check contracts.
3. Build a reproducible local server package before building the desktop shell.
4. Build the Electron shell to launch/connect to the local server; do not move Django into the Electron process.
5. Validate standalone mode with network disconnected.
6. Add LAN access and Android local-server connection.
7. Add encrypted backup/restore.
8. Implement cloud data synchronisation only after a separate domain-by-domain consistency design and test plan.

**Non-negotiable:** Preserve the existing web ERP navigation and hosted deployment. Local deployment is a separate installation target of the same AcademiaLink product, not a rewrite of the main web application.
