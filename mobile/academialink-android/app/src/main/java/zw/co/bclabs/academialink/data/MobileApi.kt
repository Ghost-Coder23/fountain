package zw.co.bclabs.academialink.data

import android.content.Context
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.FormBody
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

data class MobileModule(val key: String, val label: String)
data class AttendanceSubmission(val studentId: String, val status: String, val notes: String = "")

class MobileApiException(val statusCode: Int, message: String) : IOException(message)

data class MobileIdentity(
    val userId: String,
    val displayName: String,
    val username: String,
    val role: String,
    val schoolId: String,
    val schoolName: String,
    val csrfToken: String,
    val driverAccess: Boolean,
    val modules: List<MobileModule>,
    val primaryColor: String = "#356AE6",
    val secondaryColor: String = "#172B4D",
    val accentColor: String = "#3978C5",
    val logoUrl: String? = null,
    val isOffline: Boolean = false
)

class MobileApi(context: Context) {
    private val cookieJar = EncryptedCookieJar(context)
    private val client = OkHttpClient.Builder()
        .cookieJar(cookieJar)
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .callTimeout(40, TimeUnit.SECONDS)
        .build()
    private val jsonType = "application/json; charset=utf-8".toMediaType()
    private val sessionStore = SessionStore(context)

    fun signIn(serverAddress: String, username: String, password: String): MobileIdentity {
        val base = normaliseServer(serverAddress)
        val csrfResponse = execute(
            Request.Builder().url("$base/api/mobile/csrf/").get().build()
        )
        val csrf = csrfResponse.optString("csrf_token")
        if (csrf.isBlank()) throw IOException("The school server did not provide a security token.")

        val payload = JSONObject()
            .put("username", username.trim())
            .put("password", password)
            .toString()
            .toRequestBody(jsonType)
        val loginResponse = execute(
            Request.Builder()
                .url("$base/api/mobile/session/")
                // Native HTTP clients do not send a browser Referer automatically.
                // Django requires Origin or Referer for HTTPS CSRF validation.
                // This same-origin Origin keeps the normal CSRF protection enabled.
                .header("Origin", base)
                .header("X-CSRFToken", csrf)
                .post(payload)
                .build()
        )
        val user = loginResponse.getJSONObject("user")
        val school = loginResponse.getJSONObject("school")
        val membership = loginResponse.getJSONObject("membership")
        val modulesJson = loginResponse.optJSONArray("modules")
        val modules = buildList {
            if (modulesJson != null) {
                for (index in 0 until modulesJson.length()) {
                    val item = modulesJson.optJSONObject(index) ?: continue
                    add(MobileModule(item.optString("key"), item.optString("label")))
                }
            }
        }
        val identity = MobileIdentity(
            userId = user.getString("id"),
            displayName = user.optString("display_name", user.optString("username")),
            username = user.optString("username"),
            role = membership.optString("role"),
            schoolId = school.getString("id"),
            schoolName = school.optString("name"),
            csrfToken = loginResponse.optString("csrf_token"),
            driverAccess = loginResponse.optBoolean("driver_access", false),
            modules = modules,
            primaryColor = school.optString("theme_color", "#356AE6"),
            secondaryColor = school.optString("secondary_color", "#172B4D"),
            accentColor = school.optString("accent_color", "#3978C5"),
            logoUrl = school.optString("logo_url").takeIf { it.isNotBlank() }?.let { resolveLogoUrl(base, it) }
        )
        sessionStore.save(base, identity.csrfToken, identity.userId, identity.schoolId)
        sessionStore.saveIdentity(identity)
        return identity
    }

    fun restoreSession(): MobileIdentity? {
        val base = sessionStore.serverUrl()
        if (base.isBlank()) return null
        return try {
            val payload = execute(Request.Builder().url("$base/api/mobile/bootstrap/").get().build())
            val user = payload.getJSONObject("user")
            val school = payload.getJSONObject("school")
            val membership = payload.getJSONObject("membership")
            val modulesJson = payload.optJSONArray("modules")
            val modules = buildList {
                if (modulesJson != null) {
                    for (index in 0 until modulesJson.length()) {
                        val item = modulesJson.optJSONObject(index) ?: continue
                        add(MobileModule(item.optString("key"), item.optString("label")))
                    }
                }
            }
            val identity = MobileIdentity(
                userId = user.getString("id"),
                displayName = user.optString("display_name", user.optString("username")),
                username = user.optString("username"),
                role = membership.optString("role"),
                schoolId = school.getString("id"),
                schoolName = school.optString("name"),
                csrfToken = sessionStore.csrfToken(),
                driverAccess = payload.optBoolean("driver_access", false),
                modules = modules,
                primaryColor = school.optString("theme_color", "#356AE6"),
                secondaryColor = school.optString("secondary_color", "#172B4D"),
                accentColor = school.optString("accent_color", "#3978C5"),
                logoUrl = school.optString("logo_url").takeIf { it.isNotBlank() }?.let { resolveLogoUrl(base, it) }
            )
            sessionStore.saveIdentity(identity)
            identity
        } catch (error: MobileApiException) {
            if (error.statusCode == 401 || error.statusCode == 403) {
                sessionStore.clear()
                cookieJar.clear()
            }
            throw error
        } catch (error: IOException) {
            sessionStore.cachedIdentity() ?: throw error
        }
    }

    fun submitAttendance(
        classId: String,
        date: String,
        records: List<AttendanceSubmission>
    ): JSONObject {
        val base = sessionStore.serverUrl()
        val csrf = sessionStore.csrfToken()
        if (base.isBlank() || csrf.isBlank()) throw IOException("Your school session is not ready. Sign in again.")
        val form = FormBody.Builder()
            .add("reason", "")
            .apply {
                records.forEach { record ->
                    add("status_${record.studentId}", record.status)
                    if (record.notes.isNotBlank()) add("notes_${record.studentId}", record.notes.take(200))
                }
            }
            .build()
        return execute(
            Request.Builder()
                .url("$base/attendance/mark/$classId/?date=$date")
                .header("X-CSRFToken", csrf)
                .header("X-Requested-With", "XMLHttpRequest")
                .post(form)
                .build()
        )
    }

    fun activeDriverTrips(): List<JSONObject> {
        val base = sessionStore.serverUrl()
        if (base.isBlank()) throw IOException("No school server is saved for this account.")
        val response = execute(Request.Builder().url("$base/api/mobile/driver/active-trips/").get().build())
        val trips = response.optJSONArray("trips") ?: return emptyList()
        return buildList {
            for (index in 0 until trips.length()) {
                trips.optJSONObject(index)?.let { add(it) }
            }
        }
    }

    fun fetchInitialSync(): JSONObject {
        val base = sessionStore.serverUrl()
        if (base.isBlank()) throw IOException("No school server is saved for this account.")
        return execute(Request.Builder().url("$base/api/mobile/initial-sync/").get().build())
    }

    fun signOut(serverAddress: String) {
        val base = normaliseServer(serverAddress)
        try {
            val csrf = execute(Request.Builder().url("$base/api/mobile/csrf/").get().build())
                .optString("csrf_token")
            execute(
                Request.Builder().url("$base/api/mobile/session/logout/")
                    .header("X-CSRFToken", csrf)
                    .post("{}".toRequestBody(jsonType)).build()
            )
        } catch (_: Exception) {
            // Local sign-out must still complete when the device is offline.
            // The unreachable server session expires according to Django policy.
        } finally {
            sessionStore.clear()
            cookieJar.clear()
        }
    }

    private fun resolveLogoUrl(base: String, path: String): String =
        if (path.startsWith("https://") || path.startsWith("http://")) path
        else base.trimEnd('/') + "/" + path.trimStart('/')

    private fun execute(request: Request): JSONObject {
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            val payload = try { JSONObject(body) } catch (_: Exception) { JSONObject() }
            if (!response.isSuccessful) {
                val serverMessage = payload.optString(
                    "error",
                    payload.optString("message", payload.optString("detail", ""))
                )
                val message = when {
                    response.code == 404 && serverMessage.isBlank() ->
                        "This address did not return the AcademiaLink mobile sign-in service (HTTP 404). Check the school link, or tap Change school."
                    serverMessage.isNotBlank() -> serverMessage
                    else -> "The school server returned HTTP ${response.code}. Check the school link and try again."
                }
                throw MobileApiException(response.code, message)
            }
            return payload
        }
    }

    private fun normaliseServer(address: String): String {
        val value = address.trim().trimEnd('/')
        if (!value.startsWith("https://")) {
            throw IOException("Use your school's secure HTTPS server address.")
        }
        return value
    }
}
