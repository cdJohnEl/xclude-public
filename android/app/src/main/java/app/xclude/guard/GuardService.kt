package app.xclude.guard

import android.accessibilityservice.AccessibilityService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.app.KeyguardManager
import android.provider.Settings as AndroidSettings
import android.util.Log
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Toast
import androidx.annotation.RequiresApi
import app.xclude.R
import app.xclude.core.Diag
import app.xclude.core.Keywords
import app.xclude.core.Kind
import app.xclude.core.Store
import app.xclude.ui.AfterCloseActivity
import app.xclude.ui.Notify
import java.util.concurrent.Executor
import kotlin.math.abs

/**
 * The guard. Android tells it when the screen changes; it reads the words on screen,
 * looks at a screenshot about once a second, and backs out of anything explicit.
 *
 * Words: the text Android exposes for every app (page text, titles, the address bar).
 * Images: AccessibilityService.takeScreenshot (Android 11 and later), scored on the phone.
 * Acting: the Back action first; if the same app shows it again within a few seconds, Home.
 *
 * Kept light on purpose: phones like Xiaomi's stop apps that use a lot of processor time
 * in the background, and Android then quietly switches the guard off. Words are read on
 * their own thread, and image checks space themselves out on slow phones.
 */
class GuardService : AccessibilityService() {
    private val main = Handler(Looper.getMainLooper())
    private lateinit var worker: HandlerThread
    private lateinit var workerHandler: Handler
    private lateinit var workerExecutor: Executor
    private lateinit var wordsThread: HandlerThread
    private lateinit var wordsHandler: Handler
    private var scans = 0
    private var scanMsTotal = 0L
    private var halfToggle = false
    private val screenshotFailures = mutableMapOf<Int, Int>()
    private var model: NsfwModel? = null
    private var modelFailed = false

    private var textCheckPending = false
    private var strikes = 0
    private var lastActionAt = 0L
    private var lastActionPkg = ""
    private var lastCardAt = 0L
    private var lastTamperAt = 0L
    private var lastThumb: IntArray? = null
    private var lastScore = 0f
    private var lastModelUseAt = 0L
    private var modelLoads = 0
    @Volatile private var running = false

    private val c get() = Store.controller

    override fun onServiceConnected() {
        super.onServiceConnected()
        Store.init(this)
        Diag.init(this)
        val upSec = (SystemClock.elapsedRealtime() - android.os.Process.getStartElapsedRealtime()) / 1000
        Diag.log("guard started (app process up ${upSec}s)")
        keepInForeground()
        Notify.cancelStopped(this)
        instance = this
        startedAt = System.currentTimeMillis()
        running = true
        worker = HandlerThread("xclude-scan", android.os.Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
        workerHandler = Handler(worker.looper)
        workerExecutor = Executor { workerHandler.post(it) }
        wordsThread = HandlerThread("xclude-words", android.os.Process.THREAD_PRIORITY_BACKGROUND).apply { start() }
        wordsHandler = Handler(wordsThread.looper)
        main.post(tick)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) workerHandler.postDelayed(imageScan, 1500)
        Store.notifyChanged()
    }

    /** A quiet ongoing notification: phones that close background apps mostly spare foreground ones. */
    private fun keepInForeground() {
        try {
            val n = Notify.guardOn(this)
            if (Build.VERSION.SDK_INT >= 34) startForeground(Notify.ON_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            else startForeground(Notify.ON_ID, n)
            Diag.log("kept in the foreground")
        } catch (e: Throwable) {
            Diag.log("couldn't keep in the foreground: ${e.javaClass.simpleName}: ${e.message}")
        }
    }

    override fun onUnbind(intent: Intent?): Boolean {
        Diag.log("Android unbound the guard")
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        Diag.log("guard stopped (switched off, or Android closed it)")
        try { stopForeground(STOP_FOREGROUND_REMOVE) } catch (e: Throwable) {}
        running = false
        instance = null
        main.removeCallbacksAndMessages(null)
        if (::worker.isInitialized) {
            workerHandler.post { model?.close(); model = null }
            worker.quitSafely()
        }
        if (::wordsThread.isInitialized) wordsThread.quitSafely()
        Store.notifyChanged()
        super.onDestroy()
    }

    override fun onInterrupt() { Diag.log("interrupted by Android") }

    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (level >= TRIM_MEMORY_RUNNING_LOW) Diag.log("Android is low on memory (level $level)")
    }

    override fun onLowMemory() {
        super.onLowMemory()
        Diag.log("Android is very low on memory")
    }

    // ------------------------------------------------------------------ events

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null || !running) return
        // Throttle, not debounce: a page that keeps changing is still checked every ~0.4 s.
        if (!textCheckPending) {
            textCheckPending = true
            wordsHandler.postDelayed({
                textCheckPending = false
                try { checkWords() } catch (e: Throwable) { Diag.log("word check failed: ${e.javaClass.simpleName}") }
            }, TEXT_CHECK_DELAY_MS)
        }
    }

    private val tick = object : Runnable {
        override fun run() {
            if (!running) return
            try {
                val t = c.tick()
                for (kind in t.newlyReady) Notify.requestReady(this@GuardService, kind)
            } catch (e: Throwable) {
                Log.w(TAG, "tick failed", e)
            }
            main.postDelayed(this, 20_000)
        }
    }

    // ------------------------------------------------------------------ words

    /** Runs on the words thread, never the main thread. */
    private fun checkWords() {
        lastWordsCheckAt = System.currentTimeMillis()
        val root = try { rootInActiveWindow } catch (e: Exception) { null } ?: return
        val pkg = root.packageName?.toString() ?: return
        if (pkg == packageName) return
        val s = c.settings
        val needTamper = s.guardSettings && isSettingsLike(pkg) && !c.offWindowOpen()
        val needWords = s.checkText && c.pausedReason() == null && !isProtected(pkg)
        if (!needTamper && !needWords) return

        val text = collectText(root)
        if (needTamper && isTamperScreen(pkg, text)) {
            main.post { try { stepAwayFromSettings() } catch (e: Throwable) { Diag.log("step-away failed: ${e.javaClass.simpleName}") } }
            return
        }
        if (needWords && Keywords.find(text).isNotEmpty()) {
            main.post { try { act(pkg, byText = true) } catch (e: Throwable) { Diag.log("step-in failed: ${e.javaClass.simpleName}: ${e.message}") } }
            // Back may only have closed the keyboard or a menu: look again, then go Home.
            wordsHandler.postDelayed({
                try {
                    val again = rootInActiveWindow
                    if (again?.packageName?.toString() == pkg && Keywords.find(collectText(again)).isNotEmpty()) {
                        performGlobalAction(GLOBAL_ACTION_HOME)
                    }
                } catch (e: Throwable) { Diag.log("second look failed: ${e.javaClass.simpleName}") }
            }, 700)
        }
    }

    private fun collectText(root: AccessibilityNodeInfo): String {
        val sb = StringBuilder()
        val stack = ArrayDeque<AccessibilityNodeInfo>()
        stack.add(root)
        var seen = 0
        while (stack.isNotEmpty() && seen < MAX_NODES && sb.length < MAX_CHARS) {
            val n = stack.removeLast()
            seen++
            if (!n.isPassword) {
                n.text?.let { sb.append(it).append(' ') }
                n.contentDescription?.let { sb.append(it).append(' ') }
            }
            for (i in n.childCount - 1 downTo 0) {
                val child = try { n.getChild(i) } catch (e: Exception) { null }
                if (child != null) stack.add(child)
            }
        }
        return sb.toString()
    }

    // ------------------------------------------------------------------ guarding Xclude itself

    private fun isSettingsLike(pkg: String) =
        "settings" in pkg || "packageinstaller" in pkg || "securitycenter" in pkg ||
            pkg == "com.android.permissioncontroller"

    /** Xclude's App info, uninstall dialog, or accessibility switch, while the wait isn't over. */
    private fun isTamperScreen(pkg: String, text: String): Boolean {
        val t = text.lowercase()
        val name = getString(R.string.app_name).lowercase()
        if (name !in t) return false
        if ("packageinstaller" in pkg) return true
        if (TAMPER_MARKER in t) return true // our own accessibility description, shown on its switch page
        if (SystemClock.elapsedRealtime() < setupGraceUntil) {
            // Opened from Xclude's "keep running" card: battery and Autostart pages are fine,
            // but switching off, force-stopping or wiping Xclude still waits.
            return GRACE_STILL_BLOCKED.any { it.replace("{app}", name) in t }
        }
        return TAMPER_WORDS.any { it.replace("{app}", name) in t }
    }

    private fun stepAwayFromSettings() {
        val now = SystemClock.elapsedRealtime()
        performGlobalAction(GLOBAL_ACTION_BACK)
        if (now - lastTamperAt < 4000) performGlobalAction(GLOBAL_ACTION_HOME)
        if (now - lastTamperAt > 15_000) {
            Toast.makeText(this, getString(R.string.tamper_toast, c.waitHours), Toast.LENGTH_LONG).show()
        }
        lastTamperAt = now
    }

    // ------------------------------------------------------------------ images

    private val imageScan = object : Runnable {
        @RequiresApi(Build.VERSION_CODES.R)
        override fun run() {
            if (!running) return
            val interval = c.settings.scanIntervalMs.toLong()
            if (!shouldScanImages()) {
                strikes = 0
                // Screen off or paused: let the model go, so the app is small while the phone sleeps.
                if (model != null && SystemClock.elapsedRealtime() - lastModelUseAt > 60_000) {
                    model?.close(); model = null
                }
                workerHandler.postDelayed(this, maxOf(interval, 1500))
                return
            }
            val started = SystemClock.elapsedRealtime()
            // On slow phones, rest at least 1.5x as long as the last check took, so the guard
            // never keeps the processor busy (that is what gets apps stopped in the background).
            val next = {
                val took = SystemClock.elapsedRealtime() - started
                workerHandler.postDelayed(this, maxOf(interval - took, (lastScanMs * 3) / 2, 80))
            }
            try {
                takeScreenshot(Display.DEFAULT_DISPLAY, workerExecutor, object : TakeScreenshotCallback {
                    override fun onSuccess(result: ScreenshotResult) {
                        try { handleScreenshot(result) } catch (e: Throwable) {
                            Log.w(TAG, "scan failed", e); Diag.log("image check failed: ${e.javaClass.simpleName}: ${e.message}")
                        }
                        next()
                    }

                    override fun onFailure(errorCode: Int) { // secure window, too soon, screen off
                        val n = (screenshotFailures[errorCode] ?: 0) + 1
                        screenshotFailures[errorCode] = n
                        if (n == 1 || n % 200 == 0) Diag.log("screenshot refused, code $errorCode (x$n)")
                        next()
                    }
                })
            } catch (e: Throwable) {
                Log.w(TAG, "screenshot failed", e)
                next()
            }
        }
    }

    private fun shouldScanImages(): Boolean {
        val s = c.settings
        if (!s.checkImages || modelFailed || c.pausedReason() != null) return false
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        if (!pm.isInteractive) return false
        val km = getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        if (km.isKeyguardLocked) return false
        val pkg = try { rootInActiveWindow?.packageName?.toString() } catch (e: Exception) { null } ?: return true
        return !isProtected(pkg)
    }

    @RequiresApi(Build.VERSION_CODES.R)
    private fun handleScreenshot(result: ScreenshotResult) {
        val hw = result.hardwareBuffer
        var wrapped: Bitmap? = null
        val full = try {
            wrapped = Bitmap.wrapHardwareBuffer(hw, result.colorSpace)
            wrapped?.copy(Bitmap.Config.ARGB_8888, false)
        } finally {
            // Free the screen buffer now rather than whenever Java gets round to it: a few of
            // these a second add up to a lot of graphics memory on a small phone.
            wrapped?.recycle()
            hw.close()
        }
        full ?: return
        lastImageCheckAt = System.currentTimeMillis()
        val small = scaleToWidth(full, 540)
        if (small !== full) full.recycle()

        // Skip the model when the screen hasn't changed and the last look was clearly fine.
        val thumb = thumbnail(small)
        val unchanged = lastThumb?.let { meanDiff(it, thumb) < 2.0 } ?: false
        lastThumb = thumb
        if (unchanged && lastScore < 0.45f) { small.recycle(); return }

        val m = model ?: try {
            NsfwModel(this).also {
                model = it
                modelLoads++
                if (modelLoads == 1 || modelLoads % 50 == 0) Diag.log("image model loaded (x$modelLoads)")
            }
        } catch (e: Throwable) {
            Log.e(TAG, "model failed to load", e); Diag.log("image model failed to load: ${e.message}")
            modelFailed = true; small.recycle(); return
        }
        // The whole screen and one half each time (the halves take turns), so a small
        // picture on a busy page is still seen. Anything a little suspicious gets all three.
        val t0 = SystemClock.elapsedRealtime()
        lastModelUseAt = t0
        val (top, bottom) = halves(small)
        halfToggle = !halfToggle
        val fullScore = m.score(small)
        val firstHalf = m.score(if (halfToggle) top else bottom)
        var score = maxOf(fullScore, firstHalf)
        if (score >= 0.30f) score = maxOf(score, m.score(if (halfToggle) bottom else top))
        top.recycle(); bottom.recycle(); small.recycle()
        lastScore = score
        lastScanMs = SystemClock.elapsedRealtime() - t0
        scans++; scanMsTotal += lastScanMs
        if (scans == 3 || scans % 500 == 0) Diag.log("image checks take about ${scanMsTotal / scans} ms ($scans so far)")

        val s = c.settings
        val hit = when {
            score >= s.instantThreshold -> true
            score >= s.visualThreshold -> { strikes++; strikes >= s.requiredStrikes }
            else -> { strikes = 0; false }
        }
        if (hit) {
            strikes = 0
            lastThumb = null
            main.post {
                try {
                    val pkg = try { rootInActiveWindow?.packageName?.toString() } catch (e: Exception) { null } ?: ""
                    if (!isProtected(pkg)) act(pkg, byText = false)
                } catch (e: Throwable) { Diag.log("step-in failed: ${e.javaClass.simpleName}: ${e.message}") }
            }
        }
    }

    /** Top and bottom halves (left and right in landscape). */
    private fun halves(b: Bitmap): Pair<Bitmap, Bitmap> {
        val w = b.width; val h = b.height
        return if (h >= w) Bitmap.createBitmap(b, 0, 0, w, h / 2) to Bitmap.createBitmap(b, 0, h / 2, w, h - h / 2)
        else Bitmap.createBitmap(b, 0, 0, w / 2, h) to Bitmap.createBitmap(b, w / 2, 0, w - w / 2, h)
    }

    private fun scaleToWidth(b: Bitmap, width: Int): Bitmap =
        if (b.width <= width) b else Bitmap.createScaledBitmap(b, width, (b.height.toLong() * width / b.width).toInt(), true)

    private fun thumbnail(b: Bitmap): IntArray {
        val t = Bitmap.createScaledBitmap(b, 16, 16, true)
        val px = IntArray(256)
        t.getPixels(px, 0, 16, 0, 0, 16, 16)
        t.recycle()
        return IntArray(256) { (Color.red(px[it]) * 3 + Color.green(px[it]) * 6 + Color.blue(px[it])) / 10 }
    }

    private fun meanDiff(a: IntArray, b: IntArray): Double = a.indices.sumOf { abs(a[it] - b[it]) }.toDouble() / a.size

    // ------------------------------------------------------------------ acting

    private fun isProtected(pkg: String): Boolean =
        pkg.isEmpty() || pkg == packageName || pkg in ALWAYS_SKIPPED || pkg in c.settings.neverScanned || c.isExempt(pkg)

    private fun act(pkg: String, byText: Boolean) {
        val now = SystemClock.elapsedRealtime()
        if (now - lastActionAt < 1200) return
        Diag.log("stepped in (${if (byText) "words" else "image"})")
        val escalate = pkg == lastActionPkg && now - lastActionAt < 6000
        performGlobalAction(if (escalate) GLOBAL_ACTION_HOME else GLOBAL_ACTION_BACK)
        lastActionAt = now
        lastActionPkg = pkg
        val app = appLabel(pkg)
        Store.addEvent(Store.Event(System.currentTimeMillis(), pkg, app, byText))
        if (c.settings.showAfterClose && now - lastCardAt > 8000) {
            lastCardAt = now
            main.postDelayed({
                startActivity(Intent(this, AfterCloseActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                    .putExtra(AfterCloseActivity.EXTRA_PKG, pkg)
                    .putExtra(AfterCloseActivity.EXTRA_APP, app)
                    .putExtra(AfterCloseActivity.EXTRA_BROWSER, isBrowser(this, pkg)))
            }, 450)
        }
    }

    private fun appLabel(pkg: String): String = try {
        packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
    } catch (e: PackageManager.NameNotFoundException) { pkg }

    companion object {
        private const val TAG = "Xclude"
        private const val TEXT_CHECK_DELAY_MS = 400L
        private const val MAX_NODES = 2500
        private const val MAX_CHARS = 40_000

        /** A phrase only found in Xclude's own accessibility description (see strings.xml). */
        const val TAMPER_MARKER = "xclude reads what's on your screen"
        /** Still blocked while the "keep running" card has opened App info or battery pages. */
        private val GRACE_STILL_BLOCKED = listOf(
            "force stop?", "stop {app}?", "delete app data", "clear data?", "clear storage?",
            "use {app}", "turn off {app}", "{app} shortcut", "deactivate",
        )
        private val TAMPER_WORDS = listOf(
            "uninstall", "force stop", "use {app}", "stop {app}", "turn off {app}", "{app} shortcut",
            "clear storage", "clear data", "deactivate",
        )

        /** Never checked: the phone's own system screens, calls and emergency screens. */
        val ALWAYS_SKIPPED = setOf(
            "com.android.systemui", "android",
            "com.google.android.dialer", "com.android.dialer", "com.samsung.android.dialer",
            "com.android.incallui", "com.samsung.android.incallui", "com.android.phone",
            "com.android.emergency", "com.google.android.apps.safetyhub",
        )

        @Volatile var instance: GuardService? = null
            private set
        @Volatile var startedAt = 0L
            private set
        @Volatile var lastWordsCheckAt = 0L
            private set
        @Volatile var lastImageCheckAt = 0L
            private set
        @Volatile private var lastScanMs = 0L
        @Volatile private var setupGraceUntil = 0L

        /** Lets the user reach Xclude's battery and Autostart pages for a few minutes. */
        fun allowSetupScreens(ms: Long = 180_000) { setupGraceUntil = SystemClock.elapsedRealtime() + ms }

        /** Switched on in Accessibility settings, but Android isn't running it. */
        fun isStuck(context: Context) = isEnabled(context) && instance == null

        fun isEnabled(context: Context): Boolean {
            val want = ComponentName(context, GuardService::class.java).flattenToString()
            val list = AndroidSettings.Secure.getString(context.contentResolver,
                AndroidSettings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
            return list.split(':').any { it.equals(want, ignoreCase = true) }
        }

        fun canSeeImages() = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R

        private val KNOWN_BROWSERS = setOf(
            "com.android.chrome", "com.chrome.beta", "com.chrome.dev", "org.mozilla.firefox",
            "org.mozilla.focus", "com.brave.browser", "com.microsoft.emmx", "com.opera.browser",
            "com.opera.mini.native", "com.sec.android.app.sbrowser", "com.duckduckgo.mobile.android",
            "com.vivaldi.browser", "com.kiwibrowser.browser", "com.UCMobile.intl", "com.mi.globalbrowser",
        )

        /** Browsers can't get a wrong-close pass or be "never checked": one tab can show anything. */
        fun isBrowser(context: Context, pkg: String): Boolean {
            if (pkg in KNOWN_BROWSERS) return true
            val intent = Intent(Intent.ACTION_VIEW, android.net.Uri.parse("https://example.com"))
            return context.packageManager.queryIntentActivities(intent, PackageManager.MATCH_ALL)
                .any { it.activityInfo.packageName == pkg }
        }
    }
}
