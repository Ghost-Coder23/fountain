# AcademiaLink Android

This is the single native Android client for AcademiaLink. It will serve school staff, parents, students and authorised transport drivers in one installation. The driver GPS service is being consolidated here; the standalone `mobile/driver-android/` project remains untouched until the unified implementation is verified.

## Stack

- Kotlin + Jetpack Compose
- Room for school/user-scoped local cache and durable outbox
- WorkManager for constrained background synchronisation (worker implementation follows)
- Android Keystore-backed encrypted session storage
- Google Play Services fused location provider for authorised driver tracking
- Existing Django application and PostgreSQL remain authoritative

## Build

Use JDK 17, Android SDK platform 35 and Gradle 8.9:

```sh
gradle --no-daemon -p mobile/academialink-android assembleDebug
```

## Important current boundary

The initial native shell and local persistence foundation are in place. The sign-in screen intentionally does not send credentials yet: the current repository does not expose a verified versioned mobile authentication/bootstrap API contract. The mobile API must be implemented and tested in Django before enabling real sign-in or displaying live school records. Never ship hard-coded demo identities or bypass server-side school, campus, role, module, linked-child, class-assignment or trip-assignment checks.

## Driver tracking

The existing GPS ingestion route is `POST /transport/api/gps/location/`, using `X-Transport-Device-Token` and `X-Transport-Source: driver_phone`. The integrated service must reuse this route and the existing tracker-token lifecycle. Do not enable tracking until a driver has an authorised active trip and an issued device token.

## Offline and security rules

- Cache records under both school ID and user ID.
- Clear user-scoped cache and outbox on logout/account switch.
- Only queue explicitly supported, idempotent operations.
- A queued operation is not accepted until Django acknowledges it.
- Payments, payroll approvals, result publication and other high-impact actions remain online/server-confirmed.
- Delayed GPS must never be shown as live.
