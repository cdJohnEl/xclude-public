package app.xclude.core

import org.json.JSONObject

/**
 * Holds settings and commitment state and applies the rules: tightening is
 * instant, loosening / pausing / switching off wait. No Android here, so it can be
 * tested on the JVM; [save] is called after every change.
 */
class Controller(
    var settings: Settings,
    val state: State,
    private val save: (Settings, State) -> Unit,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    data class ChangeResult(val applied: List<String>, val waiting: List<String>, val readyAt: Long?)

    val waitHours get() = settings.unlockWaitHours
    fun now() = clock()
    private fun persist() = save(settings, state)

    fun changeSettings(new: Settings): ChangeResult {
        val (nowPart, waitPart) = Changes.split(settings, new)
        settings = Changes.apply(settings, nowPart)
        var readyAt: Long? = null
        val waiting = mutableListOf<String>()
        if (waitPart.length() > 0) {
            // Keeps looser changes already waiting; the wait starts again for the combined set.
            val merged = payload(Kind.SETTINGS)
            for (k in waitPart.keys()) merged.put(k, waitPart.get(k))
            readyAt = state.request(Kind.SETTINGS, waitHours, merged, now = clock()).readyAt
            waiting.addAll(merged.keys().asSequence())
        }
        persist()
        return ChangeResult(nowPart.keys().asSequence().toList().sorted(), waiting.sorted(), readyAt)
    }

    /** Takes an item out of a list both now and in the waiting change (removing is instant). */
    fun removeListItem(key: String, item: String) {
        val cur = settings.toJson()
        val arr = cur.optJSONArray(key) ?: return
        val kept = org.json.JSONArray()
        for (i in 0 until arr.length()) if (arr.get(i).toString() != item) kept.put(arr.get(i))
        settings = Changes.apply(settings, JSONObject().put(key, kept))
        state.requests[Kind.SETTINGS]?.let { r ->
            r.payload.optJSONArray(key)?.let { p ->
                val pk = org.json.JSONArray()
                for (i in 0 until p.length()) if (p.get(i).toString() != item) pk.put(p.get(i))
                r.payload.put(key, pk)
            }
        }
        persist()
    }

    fun applyWaitingSettings(): Boolean {
        val payload = state.take(Kind.SETTINGS, clock()) ?: return false
        settings = Changes.apply(settings, payload)
        persist()
        return true
    }

    /** The settings that would be in force once the waiting part is applied (for the UI). */
    fun pendingSettings(): Settings = Changes.apply(settings, payload(Kind.SETTINGS))

    fun request(kind: String, payload: JSONObject = JSONObject()): Long {
        val r = state.request(kind, waitHours, payload, now = clock())
        persist()
        return r.readyAt
    }

    fun status(kind: String) = state.status(kind, clock())
    fun readyAt(kind: String) = state.requests[kind]?.readyAt
    fun payload(kind: String): JSONObject = state.requests[kind]?.payload?.let { JSONObject(it.toString()) } ?: JSONObject()

    fun cancel(kind: String) { state.cancel(kind); persist() }

    /** Uses a ready "switch off" request: the guard stands down until it lapses. */
    fun offWindowOpen(): Boolean = status(Kind.OFF) == "ready"

    fun pauseNow(): Long? {
        val payload = state.take(Kind.PAUSE, clock()) ?: return null
        state.pauseUntil = clock() + payload.optInt("minutes", 60) * 60_000L
        persist()
        return state.pauseUntil
    }

    fun resumeNow() { state.resumeNow(settings.schedules, clock()); persist() }
    fun pausedReason() = state.pausedReason(settings.schedules, clock())

    fun wrongClose(pkg: String, appName: String, isBrowser: Boolean): Pair<Boolean, String> {
        val r = state.grantWrongClose(pkg, appName, isBrowser, clock())
        persist()
        return r
    }

    fun wrongCloseLeft() = state.wrongCloseLeft(clock())

    fun isExempt(pkg: String): Boolean = (state.exemptions[pkg] ?: 0L) > clock()

    data class Tick(val newlyReady: List<String>, val paused: Pair<String, Long>?)

    /** Regular check: drops lapsed requests, ends finished pauses, reports newly ready requests. */
    fun tick(): Tick {
        val now = clock()
        val before = state.toJson().toString()
        val newly = state.newlyReady(now)
        for (kind in state.requests.keys.toList()) state.status(kind, now)
        if (state.pauseUntil != 0L && state.pauseUntil <= now) state.pauseUntil = 0
        state.activeExemptions(now)
        if (state.toJson().toString() != before) persist()
        return Tick(newly, pausedReason())
    }
}
