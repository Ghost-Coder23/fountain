# AcademiaLink Driver for Android

This companion app runs trip location sharing in an Android foreground location service after the driver leaves the app screen. It is the backup source; a dedicated vehicle tracker remains the preferred primary source.

## Build

Open this folder in Android Studio (Giraffe or newer), sync Gradle and build the app debug APK. It uses Android Gradle Plugin 8.7.3, Kotlin 2.0.21 and compile SDK 35.

## Pair a vehicle

1. Open Transport → Vehicle GPS trackers in AcademiaLink.
2. Register a tracker against the bus and copy the token shown once.
3. Install this app on the driver's Android phone.
4. Enter the school's HTTPS AcademiaLink URL and the issued vehicle token.
5. Grant precise location and notification permissions, then start background tracking.
6. The driver can leave the app screen. Android displays a persistent notification while sharing runs.

The token is stored using Android encrypted shared preferences. The service sends GPS updates to POST /transport/api/gps/location/ with X-Transport-Device-Token and X-Transport-Source: driver_phone.

## Operating notes

- The school must register a token for the vehicle before pairing.
- AcademiaLink accepts updates only while a trip is active for that vehicle.
- Android may require exemption from manufacturer battery optimisation for dependable background operation.
- Network outages are not queued in this first version; the dashboard marks the last signal delayed/offline.
- Drivers must be informed when tracking is active. Stop sharing when not on duty.
- This source project has not yet been built, signed or tested on a physical Android device. Build and test before distributing an APK.
