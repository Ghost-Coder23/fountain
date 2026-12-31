package zw.co.bclabs.academialink.transport

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import zw.co.bclabs.academialink.data.EncryptedCookieJar
import zw.co.bclabs.academialink.data.SessionStore
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Publishes GPS only for a trip returned by the authenticated driver's
 * assigned-trip endpoint. Django checks the signed-in driver against the run
 * on every ping; no reusable vehicle-device token is embedded in the app.
 */
class DriverLocationService : Service() {
    companion object {
        const val EXTRA_RUN_ID = "run_id"
        private const val CHANNEL_ID = "academialink_trip_tracking"
        private const val NOTIFICATION_ID = 4102
    }

    private val executor = Executors.newSingleThreadExecutor()
    private val locationClient by lazy { LocationServices.getFusedLocationProviderClient(this) }
    private var locationCallback: LocationCallback? = null
    private var server = ""
    private var runId = ""
    private var csrfToken = ""
    private val jsonType = "application/json; charset=utf-8".toMediaType()
    private val http by lazy {
        OkHttpClient.Builder()
            .cookieJar(EncryptedCookieJar(this))
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val session = SessionStore(this)
        server = session.serverUrl()
        runId = intent?.getStringExtra(EXTRA_RUN_ID).orEmpty().ifBlank { session.activeTripRunId() }
        csrfToken = session.csrfToken()
        if (!server.startsWith("https://") || runId.isBlank() || csrfToken.isBlank()) {
            stopSelf()
            return START_NOT_STICKY
        }

        val notification = buildNotification("Sharing location for your assigned trip")
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        startLocationUpdates()
        return START_STICKY
    }

    private fun startLocationUpdates() {
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 15_000L)
            .setMinUpdateIntervalMillis(10_000L)
            .setMinUpdateDistanceMeters(15f)
            .build()
        locationCallback = object : LocationCallback() {
            override fun onLocationResult(result: LocationResult) {
                result.lastLocation?.let { location ->
                    executor.execute { publishLocation(location) }
                }
            }
        }
        try {
            locationCallback?.let { locationClient.requestLocationUpdates(request, it, mainLooper) }
        } catch (_: SecurityException) {
            stopSelf()
        }
    }

    private fun publishLocation(location: android.location.Location) {
        val payload = JSONObject()
            .put("latitude", location.latitude)
            .put("longitude", location.longitude)
            .put("accuracy_metres", location.accuracy.toDouble())
            .put("speed_kph", if (location.hasSpeed()) location.speed * 3.6 else JSONObject.NULL)
            .put("heading_degrees", if (location.hasBearing()) location.bearing.toDouble() else JSONObject.NULL)
            .put("recorded_at", java.time.Instant.ofEpochMilli(location.time).toString())
        val request = Request.Builder()
            .url("$server/transport/runs/$runId/location/update/")
            .header("X-CSRFToken", csrfToken)
            .post(payload.toString().toRequestBody(jsonType))
            .build()
        try {
            http.newCall(request).execute().use { response ->
                if (response.code == 401 || response.code == 403 || response.code == 404) {
                    // Session expired, driver permission revoked, or trip ended.
                    stopSelf()
                }
            }
        } catch (_: Exception) {
            // Network retry/buffering is handled in the next offline-sync phase.
            // Do not report the ping as live until Django acknowledges it.
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(
                CHANNEL_ID, "AcademiaLink trip location", NotificationManager.IMPORTANCE_LOW
            )
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun buildNotification(message: String): Notification =
        if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("AcademiaLink")
                .setContentText(message)
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setOngoing(true)
                .build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
                .setContentTitle("AcademiaLink")
                .setContentText(message)
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setOngoing(true)
                .build()
        }

    override fun onDestroy() {
        locationCallback?.let { locationClient.removeLocationUpdates(it) }
        locationCallback = null
        executor.shutdown()
        if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE)
        else {
            @Suppress("DEPRECATION")
            stopForeground(true)
        }
        super.onDestroy()
    }
}
