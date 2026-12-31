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
    fun accessToken(): String = prefs.getString("access_token", "").orEmpty()
    fun userId(): String = prefs.getString("user_id", "").orEmpty()
    fun schoolId(): String = prefs.getString("school_id", "").orEmpty()

    fun save(serverUrl: String, accessToken: String, userId: String, schoolId: String) {
        prefs.edit()
            .putString("server_url", serverUrl.trimEnd('/'))
            .putString("access_token", accessToken)
            .putString("user_id", userId)
            .putString("school_id", schoolId)
            .apply()
    }

    fun clear() { prefs.edit().clear().apply() }
}
