package zw.co.bclabs.academialink.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import java.util.concurrent.TimeUnit

object MobileSyncScheduler {
    private const val INITIAL_SYNC = "academialink-initial-sync"
    private const val PERIODIC_SYNC = "academialink-periodic-sync"

    fun schedule(context: Context) {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val manager = WorkManager.getInstance(context)
        manager.enqueueUniqueWork(
            INITIAL_SYNC,
            ExistingWorkPolicy.KEEP,
            OneTimeWorkRequestBuilder<InitialSyncWorker>()
                .setConstraints(constraints)
                .build()
        )
        manager.enqueueUniquePeriodicWork(
            PERIODIC_SYNC,
            ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<InitialSyncWorker>(15, TimeUnit.MINUTES)
                .setConstraints(constraints)
                .build()
        )
    }

    fun cancel(context: Context) {
        WorkManager.getInstance(context).cancelUniqueWork(INITIAL_SYNC)
        WorkManager.getInstance(context).cancelUniqueWork(PERIODIC_SYNC)
    }
}
