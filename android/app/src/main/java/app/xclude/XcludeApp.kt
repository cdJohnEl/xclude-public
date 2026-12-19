package app.xclude

import android.app.Application
import app.xclude.core.Diag
import app.xclude.guard.Watchdog

class XcludeApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Diag.init(this)
        Diag.installCrashLog()
        try { Diag.logNewExitReasons(this) } catch (e: Throwable) {}
        Watchdog.schedule(this)
    }
}
