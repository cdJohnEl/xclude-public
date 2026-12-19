package app.xclude.guard

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.os.Handler
import android.os.Looper
import app.xclude.core.Diag
import app.xclude.ui.Notify

/**
 * A check every 15 minutes or so. If the guard is switched on but Android isn't running it
 * (a phone closed it in the background and didn't let it restart), it says so in a
 * notification instead of leaving the user unprotected without knowing.
 */
object Watchdog {
    private const val JOB_ID = 7201

    fun schedule(context: Context) {
        try {
            val js = context.getSystemService(JobScheduler::class.java)
            if (js.getPendingJob(JOB_ID) != null) return
            js.schedule(JobInfo.Builder(JOB_ID, ComponentName(context, GuardCheckJob::class.java))
                .setPeriodic(15 * 60 * 1000L)
                .setPersisted(true)
                .build())
        } catch (e: Throwable) { Diag.log("couldn't schedule the background check: ${e.javaClass.simpleName}") }
    }

    fun check(context: Context) {
        context.getSharedPreferences("diag", Context.MODE_PRIVATE).edit()
            .putLong("watchdogAt", System.currentTimeMillis()).apply()
        if (GuardService.isStuck(context)) {
            Diag.log("background check: switched on, but Android isn't running it")
            Notify.guardStopped(context)
        }
    }
}

class GuardCheckJob : JobService() {
    private val main = Handler(Looper.getMainLooper())

    override fun onStartJob(params: JobParameters): Boolean {
        // If this job just started the app, give Android a moment to bring the guard up too.
        main.postDelayed({
            try { Watchdog.check(this) } catch (e: Throwable) {}
            jobFinished(params, false)
        }, 20_000)
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        main.removeCallbacksAndMessages(null)
        return true
    }
}
