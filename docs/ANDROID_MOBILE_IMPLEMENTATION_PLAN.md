# AcademiaLink Android Mobile Implementation Plan

**Branch:** `academialink`  
**Product direction:** Hybrid mobile companion  
**Offline policy:** Essential operations only  
**Backend:** Existing AcademiaLink Django application and PostgreSQL database  
**Navigation constraint:** Preserve the current web ERP navigation and app shell.

## 1. Product boundary

Build a native Android application alongside the existing web ERP. The web ERP remains the full administration workspace. The Android app is a role-aware companion for daily school operations. It must use the same school, campus, user, module-entitlement and permission rules as the Django application; it must not create a second source of truth.

The existing `mobile/driver-android/` project remains a separate, focused driver GPS application. The full companion app will live in `mobile/academialink-android/`.

## 2. Target users and first mobile workflows

- **Teachers:** assigned timetable, assigned class lists, attendance capture, lesson notes and selected assessment capture.
- **Parents:** linked-child timetable, attendance, published results, fee statements, announcements and downloaded learning materials.
- **Students:** own timetable, published results, own attendance, announcements and downloaded learning materials.
- **Bursars:** read-only cached summaries initially; any permitted transaction capture must be queued and visibly pending until the server accepts it.
- **School administrators:** role-permitted dashboards, alerts and read-only operational summaries initially.

The mobile app must never broaden a role's web permissions. Campus and linked-child boundaries apply to every API request and every locally cached record.

## 3. Offline-first design

Use Room (SQLite) as a local cache and durable outbox, WorkManager for constrained background synchronisation, Android Keystore-backed storage for credentials/tokens, and an explicit sync state for each queued operation.

Offline capabilities in the first release:
- View previously synchronised timetable, class lists, linked-child information, published results, attendance summaries, announcements and downloaded LMS resources.
- Teachers can record attendance for classes already synchronised to the device.
- Queue only explicitly supported, idempotent write operations (initially attendance submissions and lesson notes).
- Display pending, syncing, synced, rejected and conflict states with last successful sync time.
- Retry safely after connectivity returns, including after the app is closed or the device restarts.

Online-only or server-confirmed operations:
- Authentication, password changes, permission and entitlement changes.
- Creating or editing school structure, users, campuses, classes and payroll configuration.
- Finalising or confirming payments, posting accounting journals, approving payroll, publishing results and other high-impact actions.
- Any operation whose data is stale, whose authority cannot be verified, or whose conflict cannot be resolved safely.

The server remains authoritative. Every queued write must be re-authenticated, re-authorised, validated against current school/campus/role state and deduplicated on the server. Never represent an offline payment as paid or an offline attendance submission as accepted before server acknowledgement.

## 4. Architecture

```
AcademiaLink Android (Kotlin + Jetpack Compose)
  ├── Role-aware mobile screens
  ├── Room local database (scoped cache + outbox)
  ├── Repository layer (local-first reads)
  ├── WorkManager sync worker (network-constrained retries)
  └── Secure session storage (Android Keystore)
             ⇅ HTTPS / versioned JSON API
Existing Django backend
  ├── Authentication and session/token lifecycle
  ├── School, campus and role permission checks
  ├── Module installation and entitlement checks
  ├── Validated, idempotent sync endpoints
  └── Existing domain services and audit trail
             ⇅
Existing PostgreSQL database
```

Do not duplicate business rules in the Android client. API serializers/services should call existing Django domain logic wherever possible. Use versioned endpoints under `/api/mobile/v1/`; document request/response contracts and error codes before implementing client screens.

## 5. Delivery phases

### Phase 0 — Foundation and contracts
- Create `mobile/academialink-android/` as an independent Android application.
- Establish package identity, build configuration, CI, app signing strategy and environment configuration.
- Audit current authentication, school membership, module access, campus scoping and relevant domain services.
- Define API contracts for sign-in/session refresh, bootstrap, profile, timetable, attendance, announcements, results, fees and LMS downloads.
- Add API tests proving tenant, campus, teacher-assignment and parent-child isolation.

### Phase 1 — Read-only companion MVP
- Login and secure session lifecycle.
- Role-aware home screen and permitted navigation within the app.
- Online data refresh and locally cached read-only views.
- Timetable, attendance summaries, published results, linked-child views and announcements.
- Logout and account switching must clear the previous user's local data.

### Phase 2 — Essential offline workflows
- Room schema and scoped cache.
- Teacher attendance capture for previously synchronised class rosters.
- Durable outbox with idempotency keys, retries, server acknowledgements and conflict/rejection display.
- WorkManager sync and reconnect/restart tests.
- Audit trail records the acting user, school, campus, client operation ID and server acceptance time.

### Phase 3 — Learning and family workflows
- Downloadable LMS documents and videos with storage controls.
- Parent/student views for linked children/self only.
- Notifications and deep links into permitted mobile screens.
- Add further offline workflows only after risk and conflict analysis.

### Phase 4 — Finance and wider operations
- Read-only cached finance summaries first.
- Consider queued transaction capture only with explicit pending status, idempotency, reconciliation and server confirmation.
- Expand other modules only where the mobile experience adds clear value and the permission model is tested.

### Phase 5 — Release readiness
- Automated unit, repository, API contract, UI and sync tests.
- Android emulator tests for airplane mode, flaky connectivity, app termination, device restart, token expiry and account switching.
- Security review of local data, backups, screenshots, logs and stored credentials.
- Signed APK for controlled pilots; signed AAB and Play Console release preparation later.
- Pilot with a small number of schools before general availability.

## 6. Acceptance criteria

1. Web ERP routes, sidebar, app tiles and existing navigation remain unchanged.
2. Android sign-in resolves the user's active school membership and permitted role.
3. No cross-school, cross-campus, unassigned-class or unlinked-child data appears in API responses or local storage.
4. Previously synchronised permitted read data remains available offline.
5. A supported offline attendance action survives app closure and device restart.
6. Repeated sync attempts cannot create duplicate attendance records.
7. Rejected or conflicting operations are clearly shown and never silently discarded.
8. User logout/account switch removes or isolates all private cached data.
9. High-impact financial and payroll actions remain server-confirmed and online-only in the initial release.
10. Android CI builds a debug APK; release builds are signed through protected release configuration.

## 7. Immediate next engineering tasks

1. Resolve and verify the existing driver Android build pipeline separately; it is not the full companion app.
2. Add `mobile/academialink-android/` with a minimal Compose shell, Gradle wrapper/build workflow and automated build.
3. Audit Django authentication and API dependencies before choosing the mobile session mechanism.
4. Implement and test the versioned mobile bootstrap/auth API before building feature screens.
5. Deliver the read-only companion MVP, then add the attendance offline outbox.
