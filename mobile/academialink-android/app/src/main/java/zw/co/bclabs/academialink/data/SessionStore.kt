package zw.co.bclabs.academialink.data

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

class SessionStore(context: Context) {
    private val prefs = EncryptedSharedPreferences.create(
        context,
        "academialink_session",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    fun serverUrl(): String = prefs.getString("server_url", "").orEmpty()
    fun csrfToken(): String = prefs.getString("csrf_token", "").orEmpty()
    fun userId(): String = prefs.getString("user_id", "").orEmpty()
    fun schoolId(): String = prefs.getString("school_id", "").orEmpty()
    fun activeTripRunId(): String = prefs.getString("active_trip_run_id", "").orEmpty()

    fun save(serverUrl: String, csrfToken: String, userId: String, schoolId: String) {
        prefs.edit()
            .putString("server_url", serverUrl.trimEnd('/'))
            .putString("csrf_token", csrfToken)
            .putString("user_id", userId)
            .putString("school_id", schoolId)
            .apply()
    }

    fun saveActiveTrip(runId: String) {
        prefs.edit().putString("active_trip_run_id", runId).apply()
    }

    fun clearActiveTrip() { prefs.edit().remove("active_trip_run_id").apply() }

    fun clear() { prefs.edit().clear().apply() }
}
