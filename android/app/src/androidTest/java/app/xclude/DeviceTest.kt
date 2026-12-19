package app.xclude

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.os.SystemClock
import android.widget.TextView
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import app.xclude.core.Store
import app.xclude.guard.GuardService
import app.xclude.guard.NsfwModel
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/** A screen in another app (this test app) that shows an explicit word. */
class WordsActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(TextView(this).apply { text = intent.getStringExtra("text") ?: "free porn videos"; textSize = 32f })
    }
}

@RunWith(AndroidJUnit4::class)
class DeviceTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val app = inst.targetContext

    // The default UiAutomation switches other accessibility services off while it runs.
    private val automation by lazy { inst.getUiAutomation(android.app.UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES) }
    private fun shell(cmd: String) = automation.executeShellCommand(cmd).close()

    @Test fun modelLoadsAndScoresQuickly() {
        val model = NsfwModel(app)
        val plain = Bitmap.createBitmap(720, 1280, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.rgb(40, 80, 160)) }
        model.score(plain) // warm up
        val t = SystemClock.elapsedRealtime()
        val score = model.score(plain)
        val ms = SystemClock.elapsedRealtime() - t
        android.util.Log.i("XcludeTest", "plain image score $score in $ms ms")
        assertTrue("a plain blue screen scored $score", score < 0.3f)
        assertTrue("one score took $ms ms", ms < 3000)
        model.close()
    }

    private fun enableGuard() {
        Store.init(app)
        Store.controller.changeSettings(Store.controller.settings.copy(firstRunDone = true, showAfterClose = false))
        val component = "${app.packageName}/${GuardService::class.java.name}"
        shell("settings put secure enabled_accessibility_services $component")
        shell("settings put secure accessibility_enabled 1")
        val deadline = SystemClock.elapsedRealtime() + 15_000
        while (GuardService.instance == null && SystemClock.elapsedRealtime() < deadline) SystemClock.sleep(200)
        assertTrue("the accessibility service didn't start", GuardService.instance != null)
    }

    /** Opens WordsActivity, which runs in the test app's own process (another app to the guard). */
    private fun showWords(text: String) {
        inst.context.startActivity(android.content.Intent().setClassName(inst.context.packageName, WordsActivity::class.java.name)
            .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK or android.content.Intent.FLAG_ACTIVITY_CLEAR_TASK)
            .putExtra("text", text))
    }

    /** Waits (up to 10 s) until the test screen is on top, so a slow cold start isn't counted. */
    private fun waitUntilShown() {
        val until = SystemClock.elapsedRealtime() + 10_000
        while (SystemClock.elapsedRealtime() < until) {
            val pkg = try { GuardService.instance?.rootInActiveWindow?.packageName?.toString() } catch (e: Exception) { null }
            if (pkg == inst.context.packageName) return
            SystemClock.sleep(50)
        }
    }

    private fun closesWithin(ms: Long, before: Int): Long? {
        waitUntilShown()
        val started = SystemClock.elapsedRealtime()
        while (SystemClock.elapsedRealtime() - started < ms) {
            if (Store.history().size > before) return SystemClock.elapsedRealtime() - started
            SystemClock.sleep(100)
        }
        return null
    }

    @Test fun guardBacksOutOfExplicitWords() {
        enableGuard()
        SystemClock.sleep(1500)
        val before = Store.history().size
        showWords("free porn videos")
        val took = closesWithin(3000, before)
        android.util.Log.i("XcludeTest", "explicit words closed after $took ms")
        assertTrue("the page was still open after 3 s", took != null)
        val e = Store.history().drop(before).first()
        assertTrue("closed ${e.pkg}", e.pkg == inst.context.packageName && e.byText)
    }

    @Test fun guardLeavesOrdinaryWordsAlone() {
        enableGuard()
        SystemClock.sleep(1500)
        val before = Store.history().size
        showWords("Sex: male / female. Ford Escort for sale.")
        assertTrue("an ordinary page was closed", closesWithin(3000, before) == null)
    }
}
