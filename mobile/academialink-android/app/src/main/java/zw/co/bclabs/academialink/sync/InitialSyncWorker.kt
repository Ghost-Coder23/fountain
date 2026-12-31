package zw.co.bclabs.academialink.sync

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import zw.co.bclabs.academialink.data.AcademiaLinkDatabase
import zw.co.bclabs.academialink.data.CachedRecord
import zw.co.bclabs.academialink.data.MobileApi
import zw.co.bclabs.academialink.data.SessionStore
import org.json.JSONObject
import java.io.IOException

class InitialSyncWorker(
    appContext: Context,
    params: WorkerParameters
) : CoroutineWorker(appContext, params) {
    override suspend fun doWork(): Result {
        val session = SessionStore(applicationContext)
        val userId = session.userId()
        val schoolId = session.schoolId()
        if (userId.isBlank() || schoolId.isBlank() || session.serverUrl().isBlank()) {
            return Result.failure()
        }

        return try {
            val payload = MobileApi(applicationContext).fetchInitialSync()
            val records = mutableListOf<CachedRecord>()
            val keys = payload.keys()
            val syncedAt = System.currentTimeMillis()
            while (keys.hasNext()) {
                val key = keys.next()
                val value = payload.opt(key) ?: JSONObject.NULL
                records.add(
                    CachedRecord(
                        cacheKey = "$schoolId:$userId:$key",
                        schoolId = schoolId,
                        userId = userId,
                        recordType = key,
                        payload = value.toString(),
                        updatedAt = syncedAt
                    )
                )
            }
            AcademiaLinkDatabase.get(applicationContext).mobileDao().putCachedRecords(records)
            Result.success()
        } catch (error: IOException) {
            Result.retry()
        } catch (error: SecurityException) {
            Result.failure()
        } catch (error: Exception) {
            Result.retry()
        }
    }
}
