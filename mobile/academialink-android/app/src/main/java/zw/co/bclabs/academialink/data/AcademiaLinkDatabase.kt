package zw.co.bclabs.academialink.data

import android.content.Context
import androidx.room.Database
import androidx.room.Entity
import androidx.room.PrimaryKey
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query

@Entity(tableName = "mobile_cache")
data class CachedRecord(
    @PrimaryKey val cacheKey: String,
    val schoolId: String,
    val userId: String,
    val recordType: String,
    val payload: String,
    val updatedAt: Long
)

@Entity(tableName = "sync_outbox")
data class OutboxRecord(
    @PrimaryKey val operationId: String,
    val schoolId: String,
    val userId: String,
    val operationType: String,
    val payload: String,
    val createdAt: Long,
    val state: String = "pending"
)

@Dao
interface MobileDao {
    @Query("SELECT * FROM mobile_cache WHERE schoolId = :schoolId AND userId = :userId ORDER BY updatedAt DESC")
    suspend fun cachedRecords(schoolId: String, userId: String): List<CachedRecord>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun putCachedRecords(records: List<CachedRecord>)

    @Insert(onConflict = OnConflictStrategy.ABORT)
    suspend fun enqueue(operation: OutboxRecord)

    @Query("SELECT * FROM sync_outbox WHERE schoolId = :schoolId AND userId = :userId AND state = 'pending' ORDER BY createdAt")
    suspend fun pendingOperations(schoolId: String, userId: String): List<OutboxRecord>

    @Query("DELETE FROM mobile_cache WHERE userId = :userId")
    suspend fun clearUserCache(userId: String)

    @Query("DELETE FROM sync_outbox WHERE userId = :userId")
    suspend fun clearUserOutbox(userId: String)
}

@Database(entities = [CachedRecord::class, OutboxRecord::class], version = 1, exportSchema = false)
abstract class AcademiaLinkDatabase : RoomDatabase() {
    abstract fun mobileDao(): MobileDao

    companion object {
        @Volatile private var instance: AcademiaLinkDatabase? = null
        fun get(context: Context): AcademiaLinkDatabase =
            instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    AcademiaLinkDatabase::class.java,
                    "academialink-mobile.db"
                ).build().also { instance = it }
            }
    }
}
