package zw.co.bclabs.academialink.data

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import org.json.JSONArray
import org.json.JSONObject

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

    fun saveServerAddress(serverUrl: String) {
        prefs.edit().putString("server_url", serverUrl.trim().trimEnd('/')).apply()
    }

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

    fun saveIdentity(identity: MobileIdentity) {
        val modules = JSONArray()
        identity.modules.forEach { module ->
            modules.put(JSONObject().put("key", module.key).put("label", module.label))
        }
        val payload = JSONObject()
            .put("user_id", identity.userId)
            .put("display_name", identity.displayName)
            .put("username", identity.username)
            .put("role", identity.role)
            .put("school_id", identity.schoolId)
            .put("school_name", identity.schoolName)
            .put("csrf_token", identity.csrfToken)
            .put("driver_access", identity.driverAccess)
            .put("primary_color", identity.primaryColor)
            .put("secondary_color", identity.secondaryColor)
            .put("accent_color", identity.accentColor)
            .put("logo_url", identity.logoUrl)
            .put("modules", modules)
        prefs.edit().putString("cached_identity", payload.toString()).apply()
    }

    fun cachedIdentity(): MobileIdentity? {
        val raw = prefs.getString("cached_identity", null) ?: return null
        return try {
            val payload = JSONObject(raw)
            val modulesJson = payload.optJSONArray("modules") ?: JSONArray()
            val modules = buildList {
                for (index in 0 until modulesJson.length()) {
                    val item = modulesJson.optJSONObject(index) ?: continue
                    add(MobileModule(item.optString("key"), item.optString("label")))
                }
            }
            MobileIdentity(
                userId = payload.getString("user_id"),
                displayName = payload.optString("display_name"),
                username = payload.optString("username"),
                role = payload.optString("role"),
                schoolId = payload.getString("school_id"),
                schoolName = payload.optString("school_name"),
                csrfToken = payload.optString("csrf_token"),
                driverAccess = false,
                modules = modules,
                primaryColor = payload.optString("primary_color", "#356AE6"),
                secondaryColor = payload.optString("secondary_color", "#172B4D"),
                accentColor = payload.optString("accent_color", "#3978C5"),
                logoUrl = payload.optString("logo_url").takeIf { it.isNotBlank() },
                isOffline = true
            )
        } catch (_: Exception) {
            null
        }
    }

    fun clear() { prefs.edit().clear().apply() }
}
