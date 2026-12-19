package app.xclude

import app.xclude.core.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDateTime
import java.time.ZoneId

class KeywordsTest {
    @Test fun findsVariants() {
        assertEquals(listOf("pornhub"), Keywords.find("Welcome to PornHub"))
        assertEquals(listOf("nudes"), Keywords.find("send nudes"))
        assertTrue(Keywords.find("free  sex\nvideos").isNotEmpty())
    }

    @Test fun leavesInnocentWordsAlone() {
        assertTrue(Keywords.find("Sex: male / female").isEmpty())
        assertTrue(Keywords.find("Ford Escort for sale").isEmpty())
        assertTrue(Keywords.find("Essex county council").isEmpty())
        assertTrue(Keywords.find("").isEmpty())
    }

    @Test fun redacts() = assertEquals("p***", Keywords.redact("porn"))
}

class SettingsTest {
    @Test fun clampsWaitToOfferedChoices() {
        assertEquals(2, Settings(unlockWaitHours = 0).clamp().unlockWaitHours)
        assertEquals(8, Settings(unlockWaitHours = 5).clamp().unlockWaitHours)
        assertEquals(24, Settings(unlockWaitHours = 99).clamp().unlockWaitHours)
    }

    @Test fun jsonRoundTrip() {
        val s = Settings(noteToSelf = "For my family", neverScanned = listOf("com.x"),
            schedules = listOf(Schedule("Film", "19:00", "21:00", days = listOf(5)))).clamp()
        assertEquals(s, Settings.fromJson(JSONObject(s.toJson().toString())))
    }

    @Test fun badJsonGivesDefaults() = assertEquals(Settings(), Settings.fromJson(null))
}

class ChangesTest {
    private val base = Settings().clamp()

    @Test fun tighteningIsInstantLooseningWaits() {
        val (now, wait) = Changes.split(base, base.copy(visualThreshold = 0.75, checkText = false))
        assertTrue(now.has("visualThreshold"))
        assertTrue(wait.has("checkText"))
        assertFalse(now.has("checkText"))
    }

    @Test fun longerWaitIsInstantShorterWaits() {
        assertTrue(Changes.split(base, base.copy(unlockWaitHours = 8)).first.has("unlockWaitHours"))
        val eight = base.copy(unlockWaitHours = 8)
        assertTrue(Changes.split(eight, base).second.has("unlockWaitHours"))
    }

    @Test fun listAddWaitsRemoveIsInstant() {
        val withA = base.copy(neverScanned = listOf("a"))
        val (now, wait) = Changes.split(withA, base.copy(neverScanned = listOf("b")))
        assertEquals(0, now.getJSONArray("neverScanned").length())
        assertEquals("b", wait.getJSONArray("neverScanned").getString(0))
    }

    @Test fun noteIsNeutral() {
        val (now, wait) = Changes.split(base, base.copy(noteToSelf = "hi"))
        assertTrue(now.has("noteToSelf")); assertEquals(0, wait.length())
    }
}

class ControllerTest {
    private var t = 1_800_000_000_000L
    private val hour = 3_600_000L
    private fun controller() = Controller(Settings().clamp(), State(), save = { _, _ -> }, clock = { t })

    @Test fun pauseWaitsThenRuns() {
        val c = controller()
        c.request(Kind.PAUSE, JSONObject().put("minutes", 30))
        assertNull(c.pauseNow())
        assertEquals("waiting", c.status(Kind.PAUSE))
        t += 2 * hour
        assertEquals("ready", c.status(Kind.PAUSE))
        assertNotNull(c.pauseNow())
        assertNotNull(c.pausedReason())
        t += 31 * 60_000L
        c.tick()
        assertNull(c.pausedReason())
    }

    @Test fun readyRequestLapsesAfterAnHour() {
        val c = controller()
        c.request(Kind.OFF)
        t += 2 * hour + 61 * 60_000L
        assertEquals("none", c.status(Kind.OFF))
        assertFalse(c.offWindowOpen())
    }

    @Test fun looserSettingsApplyAfterWait() {
        val c = controller()
        val r = c.changeSettings(c.settings.copy(checkImages = false))
        assertEquals(listOf("checkImages"), r.waiting)
        assertTrue(c.settings.checkImages)
        assertFalse(c.applyWaitingSettings())
        t += 2 * hour
        assertTrue(c.applyWaitingSettings())
        assertFalse(c.settings.checkImages)
    }

    @Test fun newlyReadyOnlyOnce() {
        val c = controller()
        c.request(Kind.SETTINGS)
        t += 2 * hour
        assertEquals(listOf(Kind.SETTINGS), c.tick().newlyReady)
        assertTrue(c.tick().newlyReady.isEmpty())
    }

    @Test fun wrongClosePassesTwoADayNotBrowsers() {
        val c = controller()
        assertFalse(c.wrongClose("com.android.chrome", "Chrome", isBrowser = true).first)
        assertTrue(c.wrongClose("com.a", "A", false).first)
        assertTrue(c.isExempt("com.a"))
        assertTrue(c.wrongClose("com.b", "B", false).first)
        assertFalse(c.wrongClose("com.c", "C", false).first)
        t += 31 * 60_000L
        assertFalse(c.isExempt("com.a"))
    }

    @Test fun removingAWaitingScheduleDropsItFromThePendingChange() {
        val c = controller()
        val s = Schedule("Film", "19:00", "21:00", days = listOf(5))
        c.changeSettings(c.settings.copy(schedules = listOf(s)))
        assertTrue(c.pendingSettings().schedules.isNotEmpty())
        c.removeListItem("schedules", s.toJson().toString())
        assertTrue(c.pendingSettings().schedules.isEmpty())
    }
}

class SchedulesTest {
    private val zone = ZoneId.of("UTC")

    @Test fun weeklyWindow() {
        val s = listOf(Schedule("Film", "19:00", "21:00", days = listOf(5))) // Friday
        val fri = LocalDateTime.of(2026, 12, 18, 20, 0)
        assertNotNull(Schedules.active(s, fri))
        assertNull(Schedules.active(s, fri.plusDays(1)))
        assertNull(Schedules.active(s, fri.withHour(21)))
    }

    @Test fun rejectsTooLongOrBackwards() {
        assertTrue(Schedules.clean(listOf(Schedule("x", "08:00", "21:00", days = listOf(1)))).isEmpty())
        assertTrue(Schedules.clean(listOf(Schedule("x", "21:00", "20:00", days = listOf(1)))).isEmpty())
        assertTrue(Schedules.clean(listOf(Schedule("x", "20:00", "21:00"))).isEmpty()) // no days, no date
    }

    @Test fun resumeSkipsTheRestOfAPlannedPause() {
        val st = State()
        val s = listOf(Schedule("Once", "10:00", "12:00", date = "2026-12-19"))
        val now = LocalDateTime.of(2026, 12, 19, 11, 0).atZone(zone).toInstant().toEpochMilli()
        assertNotNull(st.pausedReason(s, now, zone))
        st.resumeNow(s, now, zone)
        assertNull(st.pausedReason(s, now + 60_000, zone))
    }

    @Test fun stateRoundTrip() {
        val st = State()
        st.request(Kind.PAUSE, 2, JSONObject().put("minutes", 60), now = 1000)
        st.exemptions["a"] = 5000
        val back = State.fromJson(JSONObject(st.toJson().toString()))
        assertEquals(st.toJson().toString(), back.toJson().toString())
    }
}
