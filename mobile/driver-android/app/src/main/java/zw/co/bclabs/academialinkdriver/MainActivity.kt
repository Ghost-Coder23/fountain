package zw.co.bclabs.academialinkdriver

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

class MainActivity : Activity() {
    private lateinit var server: EditText
    private lateinit var token: EditText
    private lateinit var status: TextView
    private val permissionRequest = 4102

    private fun securePrefs() = EncryptedSharedPreferences.create(
        this, "driver_tracking_secure",
        MasterKey.Builder(this).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = securePrefs()
        val layout = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(36, 48, 36, 36) }
        fun field(hintText: String, value: String = "") = EditText(this).apply { hint = hintText; setText(value); singleLine = true }
        layout.addView(TextView(this).apply { text = "AcademiaLink Driver Tracking"; textSize = 23f })
        layout.addView(TextView(this).apply {
            text = "Enter the school's HTTPS AcademiaLink address and the vehicle tracker token issued by the transport administrator."
            textSize = 14f
        })
        server = field("AcademiaLink URL (https://school.example.com)", prefs.getString("server", "") ?: "")
        token = field("Vehicle tracking token", prefs.getString("token", "") ?: "")
        layout.addView(server); layout.addView(token)
        status = TextView(this).apply { text = "Tracking is off. Location is shared only while a trip is active."; textSize = 14f }
        layout.addView(status)
        layout.addView(Button(this).apply { text = "Start background tracking"; setOnClickListener { requestAndStart() } })
        layout.addView(Button(this).apply {
            text = "Stop tracking"
            setOnClickListener { stopService(Intent(this@MainActivity, LocationTrackingService::class.java)); status.text = "Tracking stopped." }
        })
        layout.addView(TextView(this).apply {
            text = "You can leave this screen while tracking runs. Keep location and notifications enabled. Some Android manufacturers apply battery restrictions; allow unrestricted background use."
            textSize = 12f
        })
        setContentView(layout)
    }

    private fun requestAndStart() {
        val base = server.text.toString().trim().trimEnd('/')
        val secret = token.text.toString().trim()
        if (!base.startsWith("https://") || secret.length < 24) {
            status.text = "Enter a valid HTTPS AcademiaLink address and a valid tracker token."
            return
        }
        val permissions = mutableListOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33) permissions.add(Manifest.permission.POST_NOTIFICATIONS)
        val missing = permissions.filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isNotEmpty()) ActivityCompat.requestPermissions(this, missing.toTypedArray(), permissionRequest)
        else startTracking(base, secret)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == permissionRequest && grantResults.isNotEmpty() && grantResults.all { it == PackageManager.PERMISSION_GRANTED }) {
            startTracking(server.text.toString().trim().trimEnd('/'), token.text.toString().trim())
        } else if (requestCode == permissionRequest) status.text = "Location and notification permissions are required."
    }

    private fun startTracking(base: String, secret: String) {
        securePrefs().edit().putString("server", base).putString("token", secret).apply()
        val intent = Intent(this, LocationTrackingService::class.java).apply {
            putExtra(LocationTrackingService.EXTRA_SERVER, base)
            putExtra(LocationTrackingService.EXTRA_TOKEN, secret)
        }
        ContextCompat.startForegroundService(this, intent)
        status.text = "Background tracking started. You can leave this screen; a persistent notification remains visible."
    }
}
