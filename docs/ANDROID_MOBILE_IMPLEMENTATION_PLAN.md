# AcademiaLink Unified Android App Implementation Plan

**Branch:** `academialink`  
**Product:** One unified AcademiaLink Android app for all roles  
**Offline policy:** Essential operations only  
**Backend:** Existing Django application and PostgreSQL database  
**Design:** Match the AcademiaLink web ERP's branding, colours, typography, icons, terminology, module structure and familiar navigation. Adapt responsively for phones.  
**Web constraint:** Preserve existing web navigation and app shell.

## 1. One app, not separate driver and ERP apps

Build one native Android application at `mobile/academialink-android/`. There must be one AcademiaLink app identity, launcher, installation, package, release pipeline and APK/AAB.

The same app serves teachers, parents, students, bursars, administrators, headteachers, drivers and transport staff through role-authorised workspaces. Driver GPS tracking is a Driver workspace/mode inside the AcademiaLink app, not a separate product or installation. A driver signs into AcademiaLink and sees assigned trips and permitted GPS functions. Other users see only their authorised modules. Users with multiple authorised responsibilities can access those workspaces in the same app.

Consolidate the existing `mobile/driver-android/` GPS service, secure token handling and GPS API integration into the unified app. Reuse and adapt working code; do not discard it. Retire the standalone driver app project/build only after the integrated Driver workspace is tested and the unified app builds successfully.

The web ERP remains the full administration workspace. Android is the same AcademiaLink product optimised for mobile, not a second ERP or database. Both clients use the existing Django backend and its school, campus, role, module-entitlement and permission rules.

The unified Android app must also support connecting to a school's local AcademiaLink server over the school LAN when mobile access is enabled. In that mode, Android authenticates against the local Django service and uses the local PostgreSQL-backed deployment as its source of truth; it must not require cloud connectivity. Outside the school LAN, access to a local-only installation is unavailable unless the school separately configures a secure remote-access service. Optional cloud backup does not automatically provide remote access or imply bidirectional record synchronisation. See `docs/LOCAL_DEPLOYMENT_ARCHITECTURE.md` for the local-first deployment design.

## 2. Visual and navigation consistency

- Reuse the web ERP logo, design tokens, light-default premium visual direction, typography, colours, icons, component styling and terminology.
- Preserve the familiar app/module information architecture and role-based visibility.
- Use school-specific branding from the existing central settings, with tenant isolation.
- Adapt navigation responsively (such as a mobile drawer or bottom navigation) without inventing a different module taxonomy.
- Use Android-native interaction patterns only where needed for usability and accessibility; the app must still look and feel like AcademiaLink.
- Do not modify existing web navigation as part of this work.

## 3. Role workspaces

- **Teachers:** assigned timetable, classes, attendance, lesson notes and selected assessment capture.
- **Parents:** linked-child timetable, attendance, published results, fee statements, announcements and downloaded learning materials.
- **Students:** own timetable, results, attendance, announcements and downloaded learning materials.
- **Bursars:** initially read-only cached summaries; permitted transaction capture must remain visibly pending until server acceptance.
- **Administrators/headteachers:** role-permitted dashboards, alerts and operational summaries.
- **Drivers/transport staff:** assigned trips, trip details, authorised trip actions, background GPS sharing, location-source health and tracking status.

The app must never broaden web permissions. Enforce school, campus, teacher assignment, linked-child and driver-trip boundaries on every API request and in local cache.

## 4. Essential offline behaviour

Use Room/SQLite for scoped local cache and durable outbox, WorkManager for constrained background sync, and Android Keystore-backed credential storage.

Offline in the initial releases:
- View previously synchronised permitted timetables, class lists, linked-child details, published results, attendance summaries and announcements.
- Download and view selected LMS resources.
- Teachers can capture attendance for previously synchronised class rosters.
- Drivers can view previously downloaded trip/route details. GPS pings can be buffered during network outages and uploaded later with their original timestamps.
- Show pending, syncing, synced, rejected and conflict states plus last successful sync.
- Retry safely after connectivity returns, app closure and device restart.

Online/server-confirmed only:
- Authentication, password changes, permissions and entitlements.
- School structure, users, campuses, classes and payroll configuration changes.
- Final payment confirmation, journal posting, payroll approval and result publication.
- Starting/changing a trip if current assignment state cannot be verified.
- Any action where authority or conflict safety cannot be established.

The Django server remains authoritative. Every queued write must be re-authenticated, re-authorised, validated against current school/campus/role/assignment state and deduplicated. Never show an offline payment as paid or attendance as accepted before server acknowledgement. Delayed GPS must never be represented as live.

## 5. Architecture

```
ONE AcademiaLink Android app (Kotlin + Jetpack Compose)
  ├── AcademiaLink design system + responsive module navigation
  ├── Role workspaces (teacher, parent, student, bursar, admin, driver)
  ├── Room local cache + durable outbox
  ├── Repository layer (local-first reads)
  ├── WorkManager synchronisation
  ├── Android Keystore-backed session/token storage
  └── Background GPS service for authorised driver roles
             ⇅ HTTPS / versioned JSON API
Existing AcademiaLink Django backend
  ├── Authentication/session lifecycle
  ├── School, campus, role, module and trip-assignment checks
  ├── Existing transport GPS ingestion and monitoring
  ├── Validated, idempotent sync endpoints
  └── Existing domain services and audit trail
             ⇅
Existing PostgreSQL database
```

Do not duplicate business rules in Android. API services should call existing Django domain logic wherever possible. Use versioned endpoints under `/api/mobile/v1/` and document contracts and error codes.

## 6. Delivery phases

### Phase 0 — Unified foundation
- Create the single project at `mobile/academialink-android/`.
- Consolidate existing driver GPS service and token/API functionality into the same project.
- Establish one package identity, launcher, CI workflow, signing strategy and environment configuration.
- Audit web design tokens, branding, navigation, authentication, module access, campus scoping, driver assignments and domain services.
- Define API contracts for authentication/bootstrap, profile/roles, timetable, attendance, announcements, results, fees, LMS downloads, driver trips and GPS.
- Test tenant, campus, teacher-assignment, parent-child and driver-trip isolation.

### Phase 1 — Unified web-consistent MVP
- Secure login/session lifecycle.
- AcademiaLink-branded mobile shell and familiar module navigation.
- Role-aware home and module destinations.
- Driver workspace appears only for authorised users in the same app.
- Online refresh and locally cached read-only views.
- Timetable, attendance summaries, published results, linked-child views, announcements and assigned trip details.
- Logout/account switching clears prior user cache and tracking credentials.

### Phase 2 — Essential offline operations
- Room cache and scoped durable outbox.
- Teacher attendance capture for downloaded class rosters.
- Idempotency keys, retries, acknowledgements and conflict/rejection display.
- WorkManager reconnect/restart tests.
- Integrated driver background GPS service and safe buffering/retry of GPS pings.
- Audit actor, school, campus, operation ID and server acceptance time.

### Phase 3 — Learning, family and transport
- Downloadable LMS documents/videos with storage controls.
- Parent/student views restricted to linked children/self.
- Notifications and permitted deep links.
- Driver trip status, tracking health and route details within the same app.

### Phase 4 — Finance and wider operations
- Read-only cached finance summaries first.
- Consider transaction capture only with pending state, idempotency, reconciliation and server confirmation.
- Expand other mobile workflows only after security and conflict tests.

### Phase 5 — Release readiness
- Unit, repository, API contract, UI and sync tests.
- Emulator tests for airplane mode, flaky connectivity, app termination, restart, token expiry and account switching.
- Security review of local data, backups, screenshots, logs and credentials.
- Verify background GPS on supported Android versions and battery-management configurations.
- Produce one signed APK for pilots and one signed AAB for Play Store preparation.
- Pilot before general availability.

## 7. Acceptance criteria

1. One AcademiaLink Android app and one installation; no separate driver app.
2. Driver GPS is a role-authorised workspace/service inside the same app.
3. Android matches the web ERP visual identity and familiar module information architecture, responsively adapted for phones.
4. Existing web navigation and app shell remain unchanged.
5. Sign-in resolves active school membership and permitted roles.
6. No cross-school, cross-campus, unassigned-class, unlinked-child or unauthorised-trip data leaks into API responses or local storage.
7. Previously synchronised permitted data remains available offline.
8. Attendance actions and buffered GPS pings survive app closure/restart.
9. Repeated sync cannot create duplicate attendance records or GPS events.
10. Rejections/conflicts are visible and never silently discarded.
11. Logout/account switch clears or isolates private cached data and local tracking credentials.
12. High-impact finance/payroll actions remain server-confirmed and online-only initially.
13. CI builds one unified debug APK; release builds use protected signing configuration.

## 8. Immediate next engineering tasks

1. Verify and reuse the existing driver GPS implementation and Django GPS endpoints.
2. Establish `mobile/academialink-android/` as the single Android project and integrate driver tracking as its Driver workspace.
3. Apply the web ERP design language and responsive module navigation.
4. Audit Django authentication/API dependencies and implement secure mobile bootstrap/auth.
5. Implement and test role-scoped mobile data APIs.
6. Deliver read-only unified mobile MVP, then attendance and GPS offline outbox.
7. Retire standalone driver project/build only after the integrated Driver workspace passes tests and the unified APK builds.
