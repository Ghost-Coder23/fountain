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
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.util.concurrent.Executors

/**
 * Background location publisher used by the authorised Driver workspace.
 *
 * The backend remains responsible for validating the tracker token, school,
 * vehicle and active trip. The UI must only start this service after the
 * server has confirmed the driver's active assignment.
 */
class DriverLocationService : Service() {
    companion object {
        const val EXTRA_SERVER = "server"
        const val EXTRA_TRACKER_TOKEN = "tracker_token"
        private const val CHANNEL_ID = "academialink_trip_tracking"
        private const val NOTIFICATION_ID = 4102
    }

    private val executor = Executors.newSingleThreadExecutor()
    private val locationClient by lazy { LocationServices.getFusedLocationProviderClient(this) }
    private var locationCallback: LocationCallback? = null
    private var server = ""
    private var trackerToken = ""

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        server = intent?.getStringExtra(EXTRA_SERVER).orEmpty().trimEnd('/')
        trackerToken = intent?.getStringExtra(EXTRA_TRACKER_TOKEN).orEmpty()
        if (server.isBlank() || trackerToken.isBlank() || !server.startsWith("https://")) {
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
        return START_NOT_STICKY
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
        var connection: HttpURLConnection? = null
        try {
            connection = (URL("$server/transport/api/gps/location/").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 10_000
                readTimeout = 10_000
                doOutput = true
                setRequestProperty("Content-Type", "application/json")
                setRequestProperty("X-Transport-Device-Token", trackerToken)
                setRequestProperty("X-Transport-Source", "driver_phone")
            }
            val payload = JSONObject()
                .put("latitude", location.latitude)
                .put("longitude", location.longitude)
                .put("accuracy_metres", location.accuracy.toDouble())
                .put("speed_kph", if (location.hasSpeed()) location.speed * 3.6 else JSONObject.NULL)
                .put("heading_degrees", if (location.hasBearing()) location.bearing.toDouble() else JSONObject.NULL)
                .put("recorded_at", Instant.ofEpochMilli(location.time).toString())
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            val response = connection.responseCode
            if (response !in 200..299) {
                // Do not present a rejected ping as delivered. A later fix retries.
                connection.errorStream?.close()
            }
        } catch (_: Exception) {
            // Network buffering/outbox is a follow-up phase; the dashboard will
            // correctly mark the last accepted server ping delayed or offline.
        } finally {
            connection?.disconnect()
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
