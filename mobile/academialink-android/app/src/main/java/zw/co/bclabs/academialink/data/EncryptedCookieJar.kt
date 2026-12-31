package zw.co.bclabs.academialink.data

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import org.json.JSONArray
import org.json.JSONObject

/** Encrypted persistence for Django sessionid and csrftoken cookies. */
class EncryptedCookieJar(context: Context) : CookieJar {
    private val prefs = EncryptedSharedPreferences.create(
        context,
        "academialink_http_cookies",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    @Synchronized
    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        val stored = JSONArray(prefs.getString("items", "[]"))
        val items = mutableMapOf<String, JSONObject>()
        for (index in 0 until stored.length()) {
            val item = stored.optJSONObject(index) ?: continue
            val key = item.optString("host") + "|" + item.optString("cookie")
            items[key] = item
        }
        cookies.forEach { cookie ->
            val key = url.host + "|" + cookie.name
            if (cookie.expiresAt <= System.currentTimeMillis()) {
                items.remove(key)
            } else {
                items[key] = JSONObject()
                    .put("host", url.host)
                    .put("cookie", cookie.toString())
            }
        }
        val updated = JSONArray()
        items.values.forEach { updated.put(it) }
        prefs.edit().putString("items", updated.toString()).apply()
    }

    @Synchronized
    override fun loadForRequest(url: HttpUrl): List<Cookie> {
        val stored = JSONArray(prefs.getString("items", "[]"))
        val result = mutableListOf<Cookie>()
        val retained = JSONArray()
        for (index in 0 until stored.length()) {
            val item = stored.optJSONObject(index) ?: continue
            val host = item.optString("host")
            val raw = item.optString("cookie")
            val cookie = if (host == url.host) Cookie.parse(url, raw) else null
            if (cookie != null && cookie.expiresAt > System.currentTimeMillis()) {
                result.add(cookie)
                retained.put(item)
            }
        }
        prefs.edit().putString("items", retained.toString()).apply()
        return result
    }

    fun clear() { prefs.edit().clear().apply() }
}
