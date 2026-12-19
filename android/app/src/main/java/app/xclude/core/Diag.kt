package app.xclude.core

import android.content.Context
import android.os.Build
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
    private const val MAX_LINES = 400
    private val fmt = SimpleDateFormat("MM-dd HH:mm:ss", Locale.US)

    @Synchronized
    fun init(context: Context) {
        if (file == null) file = File(context.applicationContext.filesDir, "diagnostics.txt")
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
    }
}
