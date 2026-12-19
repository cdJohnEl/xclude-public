package app.xclude.core

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId

/*
 * The "wait before you loosen" rules, planned pauses and wrong-close passes,
 * ported from the Windows app's commitment.py. Plain Kotlin, tested on the JVM.
 *
 * Pausing, switching Xclude off and loosening a setting are requests: they become
 * available after the user's wait (2, 8 or 24 hours) and then stay available for
 * READY_WINDOW_MS. Unused, they lapse. Tightening anything is instant.
 */

const val READY_WINDOW_MS = 60L * 60 * 1000          // a finished wait stays usable for 1 hour
val PAUSE_CHOICES_MIN = listOf(30, 60, 180)
const val WRONG_CLOSE_MIN = 30
const val WRONG_CLOSE_PER_DAY = 2
const val MAX_SCHEDULE_HOURS = 12
private const val HOUR_MS = 3_600_000L

object Kind {
    const val PAUSE = "pause"
    const val SETTINGS = "settings"
    const val OFF = "off"            // switch Xclude off or uninstall it
    val ALL = listOf(PAUSE, SETTINGS, OFF)
}

// ------------------------------- planned pauses -------------------------------

/** A weekly ([days], Monday = 1 .. Sunday = 7) or one-off ([date]) window, same day only. */
data class Schedule(
    val label: String,
    val start: String,          // "HH:MM"
    val end: String,            // "HH:MM"
    val days: List<Int> = emptyList(),
    val date: String? = null,   // "YYYY-MM-DD"
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("label", label); put("start", start); put("end", end)
        if (date != null) put("date", date) else put("days", JSONArray(days))
    }

    companion object {
        fun fromJson(o: JSONObject): Schedule? = try {
            Schedule(
                label = o.optString("label", "Planned pause"),
                start = o.optString("start"), end = o.optString("end"),
                days = o.optJSONArray("days")?.let { a -> (0 until a.length()).map { a.optInt(it) } } ?: emptyList(),
                date = if (o.has("date")) o.optString("date") else null,
            )
        } catch (e: Exception) { null }
    }
}

object Schedules {
    private val dayNames = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    fun parseHhMm(text: String?): Pair<Int, Int>? {
        val parts = text?.trim()?.split(":") ?: return null
        if (parts.size != 2) return null
        val h = parts[0].toIntOrNull() ?: return null
        val m = parts[1].toIntOrNull() ?: return null
        return if (h in 0..23 && m in 0..59) h to m else null
    }

    fun clean(items: List<Schedule>): List<Schedule> = items.mapNotNull { it ->
        val s = parseHhMm(it.start) ?: return@mapNotNull null
        val e = parseHhMm(it.end) ?: return@mapNotNull null
        val minutes = (e.first * 60 + e.second) - (s.first * 60 + s.second)
        if (minutes <= 0 || minutes > MAX_SCHEDULE_HOURS * 60) return@mapNotNull null
        val label = it.label.trim().ifEmpty { "Planned pause" }.take(40)
        val start = "%02d:%02d".format(s.first, s.second)
        val end = "%02d:%02d".format(e.first, e.second)
        if (!it.date.isNullOrEmpty()) {
            val d = try { LocalDate.parse(it.date) } catch (x: Exception) { return@mapNotNull null }
            Schedule(label, start, end, date = d.toString())
        } else {
            val days = it.days.filter { d -> d in 1..7 }.distinct().sorted()
            if (days.isEmpty()) null else Schedule(label, start, end, days = days)
        }
    }

    /** The planned pause running at [now] (local time) and its end, or null. */
    fun active(items: List<Schedule>, now: LocalDateTime): Pair<Schedule, LocalDateTime>? {
        for (it in clean(items)) {
            if (it.date != null && it.date != now.toLocalDate().toString()) continue
            if (it.date == null && now.dayOfWeek.value !in it.days) continue
            val (sh, sm) = parseHhMm(it.start)!!
            val (eh, em) = parseHhMm(it.end)!!
            val start = now.withHour(sh).withMinute(sm).withSecond(0).withNano(0)
            val end = now.withHour(eh).withMinute(em).withSecond(0).withNano(0)
            if (!now.isBefore(start) && now.isBefore(end)) return it to end
        }
        return null
    }

    fun describe(it: Schedule): String {
        val whenText = when {
            it.date != null -> it.date
            it.days == listOf(1, 2, 3, 4, 5) -> "Weekdays"
            it.days == listOf(6, 7) -> "Weekends"
            it.days == (1..7).toList() -> "Every day"
            else -> it.days.joinToString(", ") { d -> dayNames[d - 1] }
        }
        return "${it.label}: $whenText, ${it.start} to ${it.end}"
    }
}

// ------------------------------- settings changes -------------------------------

object Changes {
    /** Fields where a change in this direction makes Xclude stricter (applied at once). */
    private val lowerIsStricter = setOf("visualThreshold", "instantThreshold", "requiredStrikes", "scanIntervalMs")
    private val higherIsStricter = setOf("unlockWaitHours")
    private val trueIsStricter = setOf("checkImages", "checkText", "guardSettings")
    /** Lists where removing items is stricter and adding is looser. */
    private val listFields = setOf("neverScanned", "schedules")
    /** Don't affect protection: always instant. */
    val NEUTRAL = setOf("noteToSelf", "nextSteps", "showAfterClose", "firstRunDone")

    val LABELS = mapOf(
        "visualThreshold" to "how sure Xclude must be",
        "instantThreshold" to "the score that closes at once",
        "requiredStrikes" to "checks in a row",
        "scanIntervalMs" to "time between checks",
        "unlockWaitHours" to "the wait",
        "checkImages" to "checking images",
        "checkText" to "checking words",
        "guardSettings" to "guarding Xclude's own settings",
        "neverScanned" to "apps never checked",
        "schedules" to "planned pauses",
    )

    fun describe(keys: Collection<String>): String {
        val names = keys.map { LABELS[it] ?: it }
        return when (names.size) {
            0 -> ""
            1 -> names[0]
            else -> names.dropLast(1).joinToString(", ") + " and " + names.last()
        }
    }

    private fun same(a: Any?, b: Any?): Boolean = when {
        a is Number && b is Number -> a.toDouble() == b.toDouble()
        a is JSONArray && b is JSONArray -> a.toString() == b.toString()
        else -> a == b
    }

    private fun items(a: Any?): List<String> {
        val arr = a as? JSONArray ?: return emptyList()
        return (0 until arr.length()).map { arr.get(it).toString() }
    }

    private fun stricter(key: String, old: Any?, new: Any?): Boolean = when (key) {
        in lowerIsStricter -> (new as Number).toDouble() < (old as Number).toDouble()
        in higherIsStricter -> (new as Number).toDouble() > (old as Number).toDouble()
        in trueIsStricter -> new == true
        else -> false
    }

    /**
     * Splits a settings change into (applyNow, needsWait), both {field: new value}.
     * For list fields, removals apply now and additions wait: applyNow holds the old
     * list minus removed items, needsWait the full new list.
     */
    fun split(old: Settings, new: Settings): Pair<JSONObject, JSONObject> {
        val o = old.toJson()
        val n = new.clamp().toJson()
        val now = JSONObject()
        val wait = JSONObject()
        for (key in n.keys()) {
            val ov = o.opt(key)
            val nv = n.opt(key)
            if (same(ov, nv)) continue
            when (key) {
                in NEUTRAL -> now.put(key, nv)
                in listFields -> {
                    val newItems = items(nv).toSet()
                    val oldItems = items(ov)
                    val oldArr = ov as JSONArray
                    val kept = JSONArray()
                    for (i in 0 until oldArr.length()) if (oldItems[i] in newItems) kept.put(oldArr.get(i))
                    if (kept.length() != oldArr.length()) now.put(key, kept)
                    if ((newItems - oldItems.toSet()).isNotEmpty()) wait.put(key, nv)
                }
                else -> if (stricter(key, ov, nv)) now.put(key, nv) else wait.put(key, nv)
            }
        }
        return now to wait
    }

    fun apply(settings: Settings, part: JSONObject): Settings {
        val j = settings.toJson()
        for (k in part.keys()) j.put(k, part.get(k))
        return Settings.fromJson(j)
    }
}

// ------------------------------- state -------------------------------

data class Request(val kind: String, val created: Long, val readyAt: Long, val payload: JSONObject = JSONObject()) {
    fun status(now: Long): String = when {
        now < readyAt -> "waiting"
        now < readyAt + READY_WINDOW_MS -> "ready"
        else -> "expired"
    }
}

/** Pending requests, pauses and wrong-close passes. */
class State {
    val requests = linkedMapOf<String, Request>()
    var pauseUntil = 0L
    var skipScheduleUntil = 0L        // "resume now" during a planned pause
    val exemptions = linkedMapOf<String, Long>()   // package -> until
    val wrongCloseUsed = mutableListOf<Long>()
    val notifiedReady = mutableListOf<String>()

    fun request(kind: String, waitHours: Int, payload: JSONObject = JSONObject(), now: Long): Request {
        require(kind in Kind.ALL)
        val r = Request(kind, now, now + waitHours * HOUR_MS, payload)
        requests[kind] = r
        notifiedReady.remove(kind)
        return r
    }

    /** none, waiting or ready (an expired request is dropped). */
    fun status(kind: String, now: Long): String {
        val r = requests[kind] ?: return "none"
        val st = r.status(now)
        if (st == "expired") { cancel(kind); return "none" }
        return st
    }

    /** Uses a ready request: returns its payload and removes it. Null if not ready. */
    fun take(kind: String, now: Long): JSONObject? {
        if (status(kind, now) != "ready") return null
        notifiedReady.remove(kind)
        return requests.remove(kind)!!.payload
    }

    fun cancel(kind: String) {
        requests.remove(kind)
        notifiedReady.remove(kind)
    }

    /** Kinds that became ready since the last call (for a one-time notification). */
    fun newlyReady(now: Long): List<String> {
        val out = mutableListOf<String>()
        for (kind in requests.keys.toList()) {
            if (status(kind, now) == "ready" && kind !in notifiedReady) {
                notifiedReady.add(kind); out.add(kind)
            }
        }
        return out
    }

    /** (label, until) if Xclude should be paused right now, else null. */
    fun pausedReason(schedules: List<Schedule>, now: Long, zone: ZoneId = ZoneId.systemDefault()): Pair<String, Long>? {
        if (pauseUntil > now) return "Paused" to pauseUntil
        val found = Schedules.active(schedules, LocalDateTime.ofInstant(Instant.ofEpochMilli(now), zone))
        if (found != null) {
            val endMs = found.second.atZone(zone).toInstant().toEpochMilli()
            if (skipScheduleUntil < endMs) return found.first.label to endMs
        }
        return null
    }

    /** Resuming is stricter, so it is always instant. */
    fun resumeNow(schedules: List<Schedule>, now: Long, zone: ZoneId = ZoneId.systemDefault()) {
        pauseUntil = 0
        val found = Schedules.active(schedules, LocalDateTime.ofInstant(Instant.ofEpochMilli(now), zone))
        if (found != null) skipScheduleUntil = found.second.atZone(zone).toInstant().toEpochMilli()
    }

    private fun usedToday(now: Long, zone: ZoneId): List<Long> {
        val today = Instant.ofEpochMilli(now).atZone(zone).toLocalDate()
        return wrongCloseUsed.filter { Instant.ofEpochMilli(it).atZone(zone).toLocalDate() == today }
    }

    fun wrongCloseLeft(now: Long, zone: ZoneId = ZoneId.systemDefault()): Int =
        maxOf(0, WRONG_CLOSE_PER_DAY - usedToday(now, zone).size)

    /** (granted, message). Browsers never get a pass: one tab can show anything. */
    fun grantWrongClose(pkg: String, appName: String, isBrowser: Boolean, now: Long,
                        zone: ZoneId = ZoneId.systemDefault()): Pair<Boolean, String> {
        if (pkg.isEmpty()) return false to "Xclude couldn't tell which app it closed."
        if (isBrowser) return false to "Browsers can't be let through, because one tab can show anything."
        if (wrongCloseLeft(now, zone) <= 0) return false to "You've used both passes for today. They come back at midnight."
        val keep = usedToday(now, zone)
        wrongCloseUsed.clear(); wrongCloseUsed.addAll(keep); wrongCloseUsed.add(now)
        exemptions[pkg] = now + WRONG_CLOSE_MIN * 60_000L
        return true to "$appName won't be checked for $WRONG_CLOSE_MIN minutes."
    }

    fun activeExemptions(now: Long): Map<String, Long> {
        exemptions.entries.removeIf { it.value <= now }
        return exemptions.toMap()
    }

    fun toJson(): JSONObject = JSONObject().apply {
        put("requests", JSONObject().also { o ->
            requests.forEach { (k, r) ->
                o.put(k, JSONObject().put("kind", r.kind).put("created", r.created)
                    .put("readyAt", r.readyAt).put("payload", r.payload))
            }
        })
        put("pauseUntil", pauseUntil)
        put("skipScheduleUntil", skipScheduleUntil)
        put("exemptions", JSONObject(exemptions as Map<*, *>))
        put("wrongCloseUsed", JSONArray(wrongCloseUsed))
        put("notifiedReady", JSONArray(notifiedReady))
    }

    companion object {
        fun fromJson(o: JSONObject?): State {
            val st = State()
            if (o == null) return st
            try {
                o.optJSONObject("requests")?.let { rs ->
                    for (k in rs.keys()) {
                        if (k !in Kind.ALL) continue
                        val r = rs.getJSONObject(k)
                        st.requests[k] = Request(k, r.getLong("created"), r.getLong("readyAt"),
                            r.optJSONObject("payload") ?: JSONObject())
                    }
                }
                st.pauseUntil = o.optLong("pauseUntil", 0)
                st.skipScheduleUntil = o.optLong("skipScheduleUntil", 0)
                o.optJSONObject("exemptions")?.let { e -> for (k in e.keys()) st.exemptions[k] = e.getLong(k) }
                o.optJSONArray("wrongCloseUsed")?.let { a -> for (i in 0 until a.length()) st.wrongCloseUsed.add(a.getLong(i)) }
                st.notifiedReady.addAll(o.optJSONArray("notifiedReady").strings())
            } catch (e: Exception) {
                return State()
            }
            return st
        }
    }
}
