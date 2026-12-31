# AcademiaLink Android

The unified native Android client lives here. It is a single Kotlin + Jetpack Compose application for school staff, parents, students and authorised transport drivers. The existing standalone `mobile/driver-android/` prototype remains untouched until this unified project has passed build, API and device acceptance.

## Implemented foundation

- Native AcademiaLink-branded sign-in screen.
- Django session login over HTTPS with CSRF protection; session and CSRF cookies are stored using Android encrypted preferences.
- Server-side bootstrap returns active school membership, role, accessible installed modules and driver-workspace eligibility.
- Role-based app launcher displays only modules returned by the server.
- Room database for school/user-scoped cache records and durable outbox records.
- Offline relaunch can use the last verified encrypted identity for read-only cached access; driver tracking is disabled while offline.
- Cached module views currently display scoped student, academic, attendance-session/mark, published-result, fee and announcement snapshots.
- Teachers can submit today's attendance register online from assigned classes; the existing Django attendance rules, audit and absence notifications remain authoritative.
- WorkManager performs connected-only initial sync and periodic refresh from the existing `/api/initial-sync/` endpoint.
- Logout invalidates the server session, stops driver tracking and clears that user's local cache/outbox.
- Driver workspace lists only in-progress trips assigned to the authenticated driver.
- Driver GPS foreground service sends location to the new session-authenticated mobile endpoint. Django rechecks active membership, transport entitlement, driver identity and active trip on every ping.
- GitHub Actions builds a unified debug APK artifact.

## Stack

- Kotlin + Jetpack Compose
- Room / SQLite for scoped local cache and outbox
- WorkManager for constrained background sync
- Android Keystore-backed encrypted preferences for session and cookies
- OkHttp for HTTPS and persisted Django session cookies
- Google Play Services fused location provider for driver tracking
- Existing Django application and PostgreSQL remain authoritative

## Build

Use JDK 17, Android SDK platform 36 and Gradle 8.11.1:

```sh
gradle --no-daemon -p mobile/academialink-android assembleDebug
```

CI workflow: `.github/workflows/academialink-android.yml`.

## Backend routes used

- `GET /api/mobile/csrf/`
- `POST /api/mobile/session/`
- `POST /api/mobile/session/logout/`
- `GET /api/mobile/bootstrap/`
- `GET /api/mobile/initial-sync/` (teacher payloads are queried from assigned classes/subjects only)
- `GET /api/mobile/driver/active-trips/`
- `POST /api/mobile/driver/trips/<run_id>/location/`

The native GPS endpoint requires the authenticated Django session and the explicit `X-AcademiaLink-Client: android` header. It only accepts pings for an active trip assigned to that driver account. It does not use a shared vehicle-device token.

## Known work still required

This is an active implementation, not a release-ready app.

- Complete the remaining mobile screens and real workflows for teachers, parents, students, bursars and administrators. The current launcher is role-filtered and several read-only cached views are connected; timetable, full attendance workflows, finance actions and other operational screens remain to be implemented.
- Build dedicated mobile read APIs for timetable, attendance registers, published results, fees, LMS resources, notifications and role dashboards rather than treating the general initial-sync payload as the final mobile contract.
- Implement the attendance outbox with server-side idempotency, rejection/conflict states and safe replay. Attendance submission is currently online-only; the Room outbox schema exists, but no write operation is enabled yet.
- Buffer driver GPS pings durably during network outages and upload them with original timestamps after reconnection.
- Expand session restoration, including explicit UI handling for revoked access and cache invalidation.
- Test background location on real Android devices and manufacturer battery-management settings.
- Add UI, repository, API contract, offline/restart, tenant-isolation and security tests.
- Produce a signed pilot APK/AAB with protected release signing configuration.

## Security and offline rules

- The server is authoritative for school, campus, role, module, class, linked-child and driver-trip access.
- Cache records are tagged with both school ID and user ID.
- Logout clears that user's cached records and pending outbox.
- A queued action is not accepted until Django acknowledges it.
- Payments, payroll approvals, journal posting and result publication remain online/server-confirmed.
- Delayed GPS is never represented as live.
- Do not enable a workflow until the relevant server-side validation and tests are in place.
