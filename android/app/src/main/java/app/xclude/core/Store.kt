package app.xclude.core

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Everything Xclude keeps, in the app's private folder. Nothing leaves the phone:
 * the app has no internet permission at all.
 *
 * settings.json  what the user chose
 * state.json     waiting requests, pauses, passes
 * history.json   when Xclude stepped in and in which app (never the words or a picture)
 */
object Store {
    private lateinit var dir: File
    lateinit var controller: Controller
        private set
    private val listeners = mutableSetOf<() -> Unit>()

    @Synchronized
    fun init(context: Context) {
        if (::controller.isInitialized) return
        dir = context.applicationContext.filesDir
        val settings = Settings.fromJson(readJson("settings.json"))
        val state = State.fromJson(readJson("state.json"))
        controller = Controller(settings, state, save = { s, st ->
            writeJson("settings.json", s.toJson())
            writeJson("state.json", st.toJson())
            notifyChanged()
        })
    }

    fun addListener(l: () -> Unit) = synchronized(listeners) { listeners.add(l) }
    fun removeListener(l: () -> Unit) = synchronized(listeners) { listeners.remove(l) }
    fun notifyChanged() = synchronized(listeners) { listeners.toList() }.forEach { it() }

    // ---------------- history ----------------

    data class Event(val time: Long, val pkg: String, val app: String, val byText: Boolean)

    @Synchronized
    fun history(): List<Event> {
        val a = readArray("history.json")
        return (0 until a.length()).mapNotNull { i ->
            a.optJSONObject(i)?.let {
                Event(it.optLong("t"), it.optString("pkg"), it.optString("app"), it.optBoolean("text"))
            }
        }
    }

    @Synchronized
    fun addEvent(e: Event) {
        val list = (history() + e).takeLast(500)
        val a = JSONArray()
        list.forEach { a.put(JSONObject().put("t", it.time).put("pkg", it.pkg).put("app", it.app).put("text", it.byText)) }
        writeText("history.json", a.toString())
        notifyChanged()
    }

    /** Deletes the history of closes. Settings and waits stay. */
    @Synchronized
    fun wipeHistory() {
        File(dir, "history.json").delete()
        notifyChanged()
    }

    // ---------------- files ----------------

    private fun readJson(name: String): JSONObject? = try {
        File(dir, name).takeIf { it.exists() }?.readText()?.let { JSONObject(it) }
    } catch (e: Exception) { null }

    private fun readArray(name: String): JSONArray = try {
        File(dir, name).takeIf { it.exists() }?.readText()?.let { JSONArray(it) } ?: JSONArray()
    } catch (e: Exception) { JSONArray() }

    private fun writeJson(name: String, o: JSONObject) = writeText(name, o.toString(1))

    @Synchronized
    private fun writeText(name: String, text: String) {
        val tmp = File(dir, "$name.tmp")
        tmp.writeText(text)
        tmp.renameTo(File(dir, name))
    }
}
