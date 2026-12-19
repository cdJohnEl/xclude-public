package app.xclude.core

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.app.usage.UsageStatsManager
import android.content.Context
import android.os.Build
import android.os.PowerManager
import androidx.annotation.RequiresApi
import androidx.core.app.NotificationManagerCompat
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * A short technical log on the phone, to find out why the guard stopped: when it
 * started and stopped, memory warnings, how long a check takes, errors. Never what
 * was on screen. The user can share it from "How Xclude works"; nothing is sent by itself.
 */
object Diag {
    private var file: File? = null
    private var appContext: Context? = null
    private const val MAX_LINES = 400
    private val fmt = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US)

    @Synchronized
    fun init(context: Context) {
        if (file == null) file = File(context.applicationContext.filesDir, "diagnostics.txt")
        if (appContext == null) appContext = context.applicationContext
    }

    /** Writes a crash into the log before the app goes down (then Android handles it as usual). */
    fun installCrashLog() {
        val prev = Thread.getDefaultUncaughtExceptionHandler()
        if (prev is CrashLogger) return
        Thread.setDefaultUncaughtExceptionHandler(CrashLogger(prev))
    }

    private class CrashLogger(val prev: Thread.UncaughtExceptionHandler?) : Thread.UncaughtExceptionHandler {
        override fun uncaughtException(t: Thread, e: Throwable) {
            try {
                log("CRASH on ${t.name}: $e\n" + e.stackTrace.take(14).joinToString("\n") { "      at $it" } +
                    (e.cause?.let { "\n      caused by $it" } ?: ""))
            } catch (_: Throwable) {}
            prev?.uncaughtException(t, e)
        }
    }

    /**
     * Android keeps a record of why the app's process ended (closed for memory, crashed,
     * stopped by the phone, and so on). New entries go into the log each time the app starts.
     */
    @Synchronized
    fun logNewExitReasons(context: Context) {
        if (Build.VERSION.SDK_INT < 30) return
        val prefs = context.getSharedPreferences("diag", Context.MODE_PRIVATE)
        val seen = prefs.getLong("lastExitSeen", 0L)
        val list = exitInfos(context, 16).filter { it.timestamp > seen }.sortedBy { it.timestamp }
        for (i in list) log("previous run ended: ${describeExit(i)}")
        list.lastOrNull()?.let { prefs.edit().putLong("lastExitSeen", it.timestamp).apply() }
    }

    @RequiresApi(30)
    private fun exitInfos(context: Context, max: Int): List<ApplicationExitInfo> = try {
        context.getSystemService(ActivityManager::class.java)
            .getHistoricalProcessExitReasons(context.packageName, 0, max)
    } catch (e: Exception) { emptyList() }

    @Synchronized
    fun exitReasons(context: Context, max: Int = 12): List<String> =
        if (Build.VERSION.SDK_INT < 30) emptyList()
        else exitInfos(context, max).map { describeExit(it) }

    @RequiresApi(30)
    private fun describeExit(i: ApplicationExitInfo): String {
        val reason = when (i.reason) {
            ApplicationExitInfo.REASON_ANR -> "not responding (ANR)"
            ApplicationExitInfo.REASON_CRASH -> "crashed"
            ApplicationExitInfo.REASON_CRASH_NATIVE -> "crashed (native)"
            ApplicationExitInfo.REASON_DEPENDENCY_DIED -> "something it depends on stopped"
            ApplicationExitInfo.REASON_EXCESSIVE_RESOURCE_USAGE -> "used too much (excessive resource usage)"
            ApplicationExitInfo.REASON_EXIT_SELF -> "exited itself"
            ApplicationExitInfo.REASON_INITIALIZATION_FAILURE -> "failed to start"
            ApplicationExitInfo.REASON_LOW_MEMORY -> "closed for memory (low memory)"
            ApplicationExitInfo.REASON_OTHER -> "closed by the system (other)"
            ApplicationExitInfo.REASON_PERMISSION_CHANGE -> "a permission changed"
            ApplicationExitInfo.REASON_SIGNALED -> "killed (signal ${i.status})"
            ApplicationExitInfo.REASON_USER_REQUESTED -> "stopped by request (force stop, swipe or cleaner)"
            ApplicationExitInfo.REASON_USER_STOPPED -> "user profile stopped"
            ApplicationExitInfo.REASON_UNKNOWN -> "unknown"
            else -> when (i.reason) {
                14 -> "frozen too long (freezer)"
                15 -> "package state changed"
                16 -> "app updated"
                else -> "reason ${i.reason}"
            }
        }
        val importance = when {
            i.importance <= 100 -> "on screen"
            i.importance <= 125 -> "foreground service"
            i.importance <= 230 -> "visible or perceptible"
            i.importance <= 300 -> "service"
            else -> "cached (background)"
        }
        val desc = i.description?.takeIf { it.isNotBlank() }?.let { ": ${it.take(160)}" } ?: ""
        return "${fmt.format(Date(i.timestamp))}  $reason, $importance, ${i.pss / 1024} MB$desc"
    }

    /** MIUI and HyperOS keep "Autostart" as a hidden app-op (10008). Null when it can't be read. */
    fun xiaomiAutostart(context: Context): Boolean? {
        if (!Build.MANUFACTURER.equals("Xiaomi", ignoreCase = true) &&
            !Build.BRAND.lowercase().let { it == "xiaomi" || it == "redmi" || it == "poco" }) return null
        return try {
            val ops = context.getSystemService(Context.APP_OPS_SERVICE) as android.app.AppOpsManager
            val m = android.app.AppOpsManager::class.java.getMethod("checkOpNoThrow",
                Int::class.javaPrimitiveType, Int::class.javaPrimitiveType, String::class.java)
            (m.invoke(ops, 10008, android.os.Process.myUid(), context.packageName) as Int) == android.app.AppOpsManager.MODE_ALLOWED
        } catch (e: Throwable) { null }
    }

    /** The settings that decide whether the phone leaves Xclude running. */
    fun keepRunningStatus(context: Context): String = buildString {
        val pm = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        append("Battery optimisation off: ${pm.isIgnoringBatteryOptimizations(context.packageName)}\n")
        if (Build.VERSION.SDK_INT >= 28) {
            val am = context.getSystemService(ActivityManager::class.java)
            append("Background restricted: ${am.isBackgroundRestricted}\n")
            val bucket = (context.getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager).appStandbyBucket
            append("Standby bucket: $bucket (10 active, 20 working set, 30 frequent, 40 rare, 45 restricted)\n")
        }
        append("Autostart (Xiaomi): ${xiaomiAutostart(context)?.toString() ?: "can't tell"}\n")
        append("Notifications allowed: ${NotificationManagerCompat.from(context).areNotificationsEnabled()}\n")
        val prefs = context.getSharedPreferences("diag", Context.MODE_PRIVATE)
        val wd = prefs.getLong("watchdogAt", 0L)
        append("Last background check: ${if (wd == 0L) "never" else synchronized(this@Diag) { fmt.format(Date(wd)) }}\n")
    }

    @Synchronized
    fun log(message: String) {
        val f = file ?: return
        try {
            val line = "${fmt.format(Date())}  $message\n"
            f.appendText(line)
            if (f.length() > 64_000) f.writeText(f.readLines().takeLast(MAX_LINES / 2).joinToString("\n", postfix = "\n"))
        } catch (e: Exception) { /* the log must never break the guard */ }
    }

    @Synchronized
    fun read(): String = try { file?.takeIf { it.exists() }?.readText().orEmpty() } catch (e: Exception) { "" }

    @Synchronized
    fun clear() { file?.delete() }

    fun header(context: Context): String = buildString {
        val pm = context.packageManager
        val version = try { pm.getPackageInfo(context.packageName, 0).versionName } catch (e: Exception) { "?" }
        append("Xclude $version\n")
        append("Phone: ${Build.MANUFACTURER} ${Build.MODEL} (${Build.DEVICE}), Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})\n")
        append("Build: ${Build.DISPLAY}\n")
        append(keepRunningStatus(context))
        val exits = exitReasons(context)
        if (exits.isNotEmpty()) append("Why the app last ended (newest first):\n").append(exits.joinToString("\n") { "  $it" }).append("\n")
    }
}
