package zw.co.bclabs.academialinkdriver

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.util.concurrent.Executors

class LocationTrackingService : Service() {
    companion object {
        const val EXTRA_SERVER = "server"
        const val EXTRA_TOKEN = "token"
        private const val CHANNEL_ID = "academialink_trip_tracking"
        private const val NOTIFICATION_ID = 4102
    }

    private val executor = Executors.newSingleThreadExecutor()
    private val client by lazy { LocationServices.getFusedLocationProviderClient(this) }
    private var callback: LocationCallback? = null
    private var server = ""
    private var token = ""

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        server = intent?.getStringExtra(EXTRA_SERVER).orEmpty()
        token = intent?.getStringExtra(EXTRA_TOKEN).orEmpty()
        if (server.isBlank() || token.isBlank()) {
            val key = MasterKey.Builder(this).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
            val prefs = EncryptedSharedPreferences.create(
                this, "driver_tracking_secure", key,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            )
            server = prefs.getString("server", "").orEmpty()
            token = prefs.getString("token", "").orEmpty()
        }
        if (server.isBlank() || token.isBlank()) { stopSelf(); return START_NOT_STICKY }
        val notification = buildNotification("Sharing trip location with AcademiaLink")
        if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        else startForeground(NOTIFICATION_ID, notification)
        beginLocationUpdates()
        return START_STICKY
    }

    private fun beginLocationUpdates() {
        val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 15_000L)
            .setMinUpdateIntervalMillis(10_000L).setMinUpdateDistanceMeters(15f).build()
        callback = object : LocationCallback() {
            override fun onLocationResult(result: LocationResult) {
                result.lastLocation?.let { location -> executor.execute { sendLocation(location) } }
            }
        }
        try { callback?.let { client.requestLocationUpdates(request, it, mainLooper) } }
        catch (_: SecurityException) { stopSelf() }
    }

    private fun sendLocation(location: android.location.Location) {
        var connection: HttpURLConnection? = null
        try {
            connection = (URL("$server/transport/api/gps/location/").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"; connectTimeout = 10_000; readTimeout = 10_000; doOutput = true
                setRequestProperty("Content-Type", "application/json")
                setRequestProperty("X-Transport-Device-Token", token)
                setRequestProperty("X-Transport-Source", "driver_phone")
            }
            val payload = JSONObject().put("latitude", location.latitude).put("longitude", location.longitude)
                .put("accuracy_metres", location.accuracy.toDouble())
                .put("speed_kph", if (location.hasSpeed()) location.speed * 3.6 else JSONObject.NULL)
                .put("heading_degrees", if (location.hasBearing()) location.bearing.toDouble() else JSONObject.NULL)
                .put("recorded_at", Instant.ofEpochMilli(location.time).toString())
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }
            connection.responseCode
        } catch (_: Exception) {
            // A later GPS update retries. The dashboard marks old signals delayed/offline.
        } finally { connection?.disconnect() }
    }

    private fun stopTracking() {
        callback?.let { client.removeLocationUpdates(it) }; callback = null
        if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE)
        else @Suppress("DEPRECATION") stopForeground(true)
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(CHANNEL_ID, "Trip location sharing", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun buildNotification(message: String): Notification =
        if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("AcademiaLink trip tracking").setContentText(message)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation).setOngoing(true).build()
        else {
            @Suppress("DEPRECATION")
            Notification.Builder(this).setContentTitle("AcademiaLink trip tracking")
                .setContentText(message).setSmallIcon(android.R.drawable.ic_menu_mylocation).setOngoing(true).build()
        }

    override fun onDestroy() { stopTracking(); executor.shutdown(); super.onDestroy() }
}
