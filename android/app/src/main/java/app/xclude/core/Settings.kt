package app.xclude.core

import org.json.JSONArray
import org.json.JSONObject

val WAIT_CHOICES_HOURS = listOf(2, 8, 24) // 2 hours is the shortest wait offered

val DEFAULT_NEXT_STEPS = listOf(
    "Go for a short walk",
    "Drink a glass of water",
    "Text or call a friend",
    "Step outside for five minutes",
    "Do ten push-ups or squats",
    "Take five slow breaths",
)

const val DEFAULT_NOTE = "You decided to do this for a reason. This feeling will pass."

/** Everything the user can set. Stored as JSON in the app's private folder. */
data class Settings(
    val visualThreshold: Double = 0.85,   // block after [requiredStrikes] scans at or above this
    val instantThreshold: Double = 0.93,  // block at once at or above this
    val requiredStrikes: Int = 2,
    val scanIntervalMs: Int = 1000,       // time between screen checks
    val checkImages: Boolean = true,
    val checkText: Boolean = true,
    val guardSettings: Boolean = true,    // back out of Xclude's own uninstall / switch-off pages
    val neverScanned: List<String> = emptyList(),   // package names
    val unlockWaitHours: Int = 2,
    val noteToSelf: String = "",
    val nextSteps: List<String> = DEFAULT_NEXT_STEPS,
    val showAfterClose: Boolean = true,
    val schedules: List<Schedule> = emptyList(),
    val firstRunDone: Boolean = false,
) {
    /** Keeps out-of-range values usable. */
    fun clamp(): Settings {
        val vt = visualThreshold.coerceIn(0.50, 0.99)
        return copy(
            visualThreshold = vt,
            instantThreshold = instantThreshold.coerceIn(vt, 0.999),
            requiredStrikes = requiredStrikes.coerceIn(1, 10),
            scanIntervalMs = scanIntervalMs.coerceIn(400, 5000),
            neverScanned = neverScanned.map { it.trim() }.filter { it.isNotEmpty() }.distinct().sorted(),
            // Never shorter than the minimum; otherwise the nearest offered choice at or above.
            unlockWaitHours = WAIT_CHOICES_HOURS.firstOrNull { it >= unlockWaitHours } ?: WAIT_CHOICES_HOURS.last(),
            noteToSelf = noteToSelf.take(500),
            nextSteps = nextSteps.map { it.trim().take(80) }.filter { it.isNotEmpty() }.take(12),
            schedules = Schedules.clean(schedules),
        )
    }

    fun toJson(): JSONObject = JSONObject().apply {
        put("visualThreshold", visualThreshold)
        put("instantThreshold", instantThreshold)
        put("requiredStrikes", requiredStrikes)
        put("scanIntervalMs", scanIntervalMs)
        put("checkImages", checkImages)
        put("checkText", checkText)
        put("guardSettings", guardSettings)
        put("neverScanned", JSONArray(neverScanned))
        put("unlockWaitHours", unlockWaitHours)
        put("noteToSelf", noteToSelf)
        put("nextSteps", JSONArray(nextSteps))
        put("showAfterClose", showAfterClose)
        put("schedules", JSONArray(schedules.map { it.toJson() }))
        put("firstRunDone", firstRunDone)
    }

    companion object {
        fun fromJson(o: JSONObject?): Settings {
            if (o == null) return Settings()
            val d = Settings()
            return try {
                Settings(
                    visualThreshold = o.optDouble("visualThreshold", d.visualThreshold),
                    instantThreshold = o.optDouble("instantThreshold", d.instantThreshold),
                    requiredStrikes = o.optInt("requiredStrikes", d.requiredStrikes),
                    scanIntervalMs = o.optInt("scanIntervalMs", d.scanIntervalMs),
                    checkImages = o.optBoolean("checkImages", d.checkImages),
                    checkText = o.optBoolean("checkText", d.checkText),
                    guardSettings = o.optBoolean("guardSettings", d.guardSettings),
                    neverScanned = o.optJSONArray("neverScanned").strings(),
                    unlockWaitHours = o.optInt("unlockWaitHours", d.unlockWaitHours),
                    noteToSelf = o.optString("noteToSelf", ""),
                    nextSteps = if (o.has("nextSteps")) o.optJSONArray("nextSteps").strings() else d.nextSteps,
                    showAfterClose = o.optBoolean("showAfterClose", d.showAfterClose),
                    schedules = o.optJSONArray("schedules").objects().mapNotNull { Schedule.fromJson(it) },
                    firstRunDone = o.optBoolean("firstRunDone", false),
                ).clamp()
            } catch (e: Exception) {
                Settings()
            }
        }
    }
}

internal fun JSONArray?.strings(): List<String> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optString(it, null) }

internal fun JSONArray?.objects(): List<JSONObject> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it) }
