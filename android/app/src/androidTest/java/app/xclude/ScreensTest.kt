package app.xclude

import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Color
import android.os.SystemClock
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import app.xclude.core.Store
import app.xclude.ui.MainActivity
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * Opens the main screens and saves a screenshot of each (CI attaches them to a
 * pre-release). Also checks that text is drawn light on the dark background.
 */
@RunWith(AndroidJUnit4::class)
class ScreensTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val app = inst.targetContext
    private val device = UiDevice.getInstance(inst)
    private val dir = File(app.getExternalFilesDir(null), "screens").apply { mkdirs() }

    /** The slow CI emulator sometimes shows "System UI isn't responding"; wait it out. */
    private fun dismissSystemDialogs() {
        repeat(3) { device.findObject(By.text("Wait"))?.click() ?: return; SystemClock.sleep(500) }
    }

    private fun shot(name: String): Bitmap {
        SystemClock.sleep(1200)
        dismissSystemDialogs()
        val b = inst.uiAutomation.takeScreenshot()
        File(dir, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
        return b
    }

    /** Cream text (every channel above 165). Amber, muted grey and the ink background don't count. */
    private fun creamPixels(b: Bitmap, fromY: Float, toY: Float): Int {
        var n = 0
        for (y in (b.height * fromY).toInt() until (b.height * toY).toInt())
            for (x in 0 until b.width) {
                val p = b.getPixel(x, y)
                if (minOf(Color.red(p), Color.green(p), Color.blue(p)) > 165) n++
            }
        return n
    }

    private fun open() {
        dismissSystemDialogs()
        app.startActivity(Intent(app, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        device.wait(Until.hasObject(By.pkg(app.packageName).depth(0)), 8000)
    }

    private fun tap(text: String) {
        dismissSystemDialogs()
        device.wait(Until.findObject(By.text(text)), 5000)?.click()
    }

    @Test fun screens() {
        Store.init(app)
        val c = Store.controller
        c.settings = c.settings.copy(firstRunDone = false)
        c.changeSettings(c.settings)
        open()

        val welcome = shot("1-welcome")
        val light = creamPixels(welcome, 0.22f, 0.5f)
        assertTrue("the welcome headline isn't drawn in light text ($light light pixels)", light > 400)

        tap("Set it up, about a minute")
        val choices = shot("2-choices")
        device.swipe(device.displayWidth / 2, device.displayHeight * 3 / 4, device.displayWidth / 2, device.displayHeight / 4, 20)
        val steps = shot("3-next-steps")
        assertTrue("the next-step labels aren't light", creamPixels(steps, 0.2f, 0.8f) > 400)
        // Open Home directly: tapping Continue on the slow emulator isn't reliable.
        c.settings = c.settings.copy(firstRunDone = true)
        c.changeSettings(c.settings)
        open()
        device.wait(Until.hasObject(By.text("Settings")), 5000)
        shot("4-home")
        device.swipe(device.displayWidth / 2, device.displayHeight * 3 / 4, device.displayWidth / 2, device.displayHeight / 4, 20)
        val menu = shot("5-home-menu")
        assertTrue("the menu titles aren't light", creamPixels(menu, 0.1f, 0.9f) > 400)
        tap("Settings")
        shot("6-settings")
        device.pressBack()
        tap("Planned pauses")
        shot("7-planned-pauses")
        assertTrue(choices.width > 0)
    }
}
