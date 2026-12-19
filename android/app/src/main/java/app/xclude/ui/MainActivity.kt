package app.xclude.ui

import android.Manifest
import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings as AndroidSettings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import app.xclude.core.*
import app.xclude.guard.GuardService
import kotlinx.coroutines.delay
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private enum class Screen { WELCOME, HOME, SETTINGS, SCHEDULES, APPS, NOTE, HISTORY, ABOUT }

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Store.init(this)
        Diag.init(this)
        if (GuardService.isStuck(this)) Diag.log("app opened: switched on in Accessibility, but not running")
        setContent { XcludeTheme { App() } }
    }
}

// ---------------------------------------------------------------- shared bits

/** Re-reads the store when it changes, when the app comes back, and every 20 s (for times). */
@Composable
private fun rememberVersion(): Int {
    var v by remember { mutableIntStateOf(0) }
    DisposableEffect(Unit) {
        val l: () -> Unit = { v++ }
        Store.addListener(l)
        onDispose { Store.removeListener(l) }
    }
    val owner = LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) v++ }
        owner.lifecycle.addObserver(obs)
        onDispose { owner.lifecycle.removeObserver(obs) }
    }
    LaunchedEffect(Unit) { while (true) { delay(20_000); Store.controller.tick(); v++ } }
    return v
}

fun fmtTime(ms: Long): String {
    val zone = ZoneId.systemDefault()
    val dt = Instant.ofEpochMilli(ms).atZone(zone)
    val today = LocalDate.now(zone)
    val time = dt.format(DateTimeFormatter.ofPattern("HH:mm"))
    return when (dt.toLocalDate()) {
        today -> time
        today.plusDays(1) -> "tomorrow $time"
        else -> dt.format(DateTimeFormatter.ofPattern("EEE d MMM")) + " " + time
    }
}

@Composable
private fun Page(title: String, onBack: (() -> Unit)?, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxSize().background(Ink).systemBarsPadding().imePadding()
            .verticalScroll(rememberScrollState()).padding(horizontal = 22.dp, vertical = 16.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (onBack != null) {
                TextButton(onClick = onBack, contentPadding = PaddingValues(0.dp)) { Text("‹  Back", color = Muted) }
            }
        }
        Text(title, style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(16.dp))
        content()
        Spacer(Modifier.height(32.dp))
    }
}

@Composable
private fun Card(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(color = SurfaceDawn, shape = MaterialTheme.shapes.large, modifier = modifier.fillMaxWidth()) {
        Column(Modifier.padding(18.dp), content = content)
    }
}

@Composable private fun MutedText(text: String, modifier: Modifier = Modifier) =
    Text(text, color = Muted, style = MaterialTheme.typography.bodyMedium, modifier = modifier)

@Composable private fun Heading(text: String) =
    Text(text, color = Amber, style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(top = 18.dp, bottom = 6.dp))

@Composable
private fun Choice(label: String, selected: Boolean, onClick: () -> Unit) =
    FilterChip(selected = selected, onClick = onClick, label = { Text(label) },
        colors = FilterChipDefaults.filterChipColors(selectedContainerColor = Amber, selectedLabelColor = OnAmber,
            labelColor = Cream), modifier = Modifier.padding(end = 8.dp))

@Composable
private fun SwitchRow(title: String, detail: String, checked: Boolean, enabled: Boolean = true, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(enabled) { onChange(!checked) }.padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = if (enabled) Cream else Muted)
            MutedText(detail)
        }
        Spacer(Modifier.width(12.dp))
        Switch(checked = checked, onCheckedChange = onChange, enabled = enabled,
            colors = SwitchDefaults.colors(checkedTrackColor = Amber, checkedThumbColor = OnAmber))
    }
}

@Composable
private fun NavRow(title: String, detail: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 14.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            MutedText(detail)
        }
        Text("›", color = Muted, fontSize = 24.sp)
    }
    HorizontalDivider(color = Ink2)
}

private fun waitText(c: Controller, kind: String) = "Ready at ${fmtTime(c.readyAt(kind) ?: 0)}"

// ---------------------------------------------------------------- app

@Composable
private fun App() {
    rememberVersion()
    val c = Store.controller
    var screen by remember { mutableStateOf(if (c.settings.firstRunDone) Screen.HOME else Screen.WELCOME) }
    val home = { screen = Screen.HOME }
    BackHandler(enabled = screen != Screen.HOME && screen != Screen.WELCOME) { home() }
    when (screen) {
        Screen.WELCOME -> Welcome { screen = Screen.HOME }
        Screen.HOME -> Home { screen = it }
        Screen.SETTINGS -> SettingsScreen(home)
        Screen.SCHEDULES -> SchedulesScreen(home)
        Screen.APPS -> AppsScreen(home)
        Screen.NOTE -> NoteScreen(home)
        Screen.HISTORY -> HistoryScreen(home)
        Screen.ABOUT -> AboutScreen(home)
    }
}

// ---------------------------------------------------------------- welcome

@Composable
private fun Welcome(done: () -> Unit) {
    val c = Store.controller
    var step by remember { mutableIntStateOf(0) }
    var wait by remember { mutableIntStateOf(c.settings.unlockWaitHours) }
    var note by remember { mutableStateOf(c.settings.noteToSelf) }
    var steps by remember { mutableStateOf(c.settings.nextSteps.toSet()) }

    if (step == 0) {
        Column(Modifier.fillMaxSize().background(Ink).systemBarsPadding().verticalScroll(rememberScrollState()).padding(26.dp)) {
            Spacer(Modifier.height(40.dp))
            XLogo(64.dp)
            Spacer(Modifier.height(28.dp))
            Text("Urges don't wait for a good moment.", style = MaterialTheme.typography.displaySmall)
            Spacer(Modifier.height(16.dp))
            Text("Xclude spots explicit images and words on your screen and backs out of them in a couple of seconds, so the moment can pass.",
                style = MaterialTheme.typography.bodyLarge)
            Spacer(Modifier.height(14.dp))
            MutedText("It runs only on your phone. No account, and Xclude can't connect to the internet: Android doesn't give it permission to.")
            Spacer(Modifier.height(36.dp))
            Button(onClick = { step = 1 }, modifier = Modifier.fillMaxWidth().height(54.dp)) { Text("Set it up, about a minute") }
        }
        return
    }
    Page("Three choices, made now while you're calm", onBack = { step = 0 }) {
        Heading("1. How long should a pause wait?")
        MutedText("Pausing, switching Xclude off or loosening a setting will wait this long. Tightening is always instant, and you can make the wait longer at any time.")
        Spacer(Modifier.height(8.dp))
        Row { WAIT_CHOICES_HOURS.forEach { h -> Choice("$h hours", wait == h) { wait = h } } }

        Heading("2. A note to yourself")
        MutedText("You'll see it right after Xclude steps in. Why does this matter to you?")
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(note, { note = it.take(500) }, Modifier.fillMaxWidth().heightIn(min = 110.dp),
            placeholder = { Text(DEFAULT_NOTE, color = Muted) })

        Heading("3. Next steps Xclude can suggest")
        DEFAULT_NEXT_STEPS.forEach { s ->
            Row(Modifier.fillMaxWidth().clickable { steps = if (s in steps) steps - s else steps + s },
                verticalAlignment = Alignment.CenterVertically) {
                Checkbox(s in steps, { steps = if (it) steps + s else steps - s },
                    colors = CheckboxDefaults.colors(checkedColor = Amber, checkmarkColor = OnAmber))
                Text(s)
            }
        }
        MutedText("You can add your own later.")
        Spacer(Modifier.height(24.dp))
        Button(onClick = {
            c.settings = c.settings.copy(unlockWaitHours = wait, noteToSelf = note.trim(),
                nextSteps = DEFAULT_NEXT_STEPS.filter { it in steps }.ifEmpty { DEFAULT_NEXT_STEPS } +
                    c.settings.nextSteps.filter { it !in DEFAULT_NEXT_STEPS },
                firstRunDone = true).clamp()
            c.changeSettings(c.settings) // saves
            done()
        }, modifier = Modifier.fillMaxWidth().height(54.dp)) { Text("Continue") }
    }
}

// ---------------------------------------------------------------- home

@Composable
private fun Home(go: (Screen) -> Unit) {
    val ctx = LocalContext.current
    val c = Store.controller
    val enabled = GuardService.isEnabled(ctx)
    val paused = c.pausedReason()
    var showDisclosure by remember { mutableStateOf(false) }
    var showRestricted by remember { mutableStateOf(false) }
    var pauseMinutes by remember { mutableIntStateOf(60) }
    var confirmPause by remember { mutableStateOf(false) }
    var confirmOff by remember { mutableStateOf(false) }

    val notifLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { Store.notifyChanged() }
    val needsNotif = Build.VERSION.SDK_INT >= 33 &&
        ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED

    Page("", onBack = null) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            XLogo(40.dp)
            Spacer(Modifier.width(12.dp))
            Text("Xclude", style = MaterialTheme.typography.headlineSmall)
        }
        Spacer(Modifier.height(18.dp))

        // ---- status
        Card {
            when {
                GuardService.isStuck(ctx) -> {
                    Text("Xclude is switched on, but it isn't running", style = MaterialTheme.typography.titleLarge, color = Coral)
                    Spacer(Modifier.height(6.dp))
                    MutedText("Your phone stopped it in the background, so it isn't checking anything right now. To start it again, switch Xclude off and back on in Accessibility (restarting the phone works too). The card below helps stop this happening again.")
                    Spacer(Modifier.height(14.dp))
                    Button(onClick = { ctx.startActivity(Intent(AndroidSettings.ACTION_ACCESSIBILITY_SETTINGS)) }, modifier = Modifier.fillMaxWidth()) {
                        Text("Open Accessibility settings")
                    }
                }
                !enabled -> {
                    Text("Xclude isn't watching yet", style = MaterialTheme.typography.titleLarge)
                    Spacer(Modifier.height(6.dp))
                    MutedText("Turn on Xclude in Accessibility settings. That's what lets it see the screen and press Back for you.")
                    Spacer(Modifier.height(14.dp))
                    Button(onClick = { showDisclosure = true }, modifier = Modifier.fillMaxWidth()) { Text("Turn on Xclude") }
                    TextButton(onClick = { showRestricted = !showRestricted }) { Text("Is the switch greyed out?", color = Muted) }
                    if (showRestricted) {
                        MutedText("Android 13 and later hold back apps installed from a file. Open App info for Xclude, tap the ⋮ menu at the top right, choose \"Allow restricted settings\", then come back and tap Turn on Xclude again.")
                        TextButton(onClick = {
                            ctx.startActivity(Intent(AndroidSettings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}")))
                        }) { Text("Open App info") }
                    }
                }
                paused != null -> {
                    Text("${paused.first} until ${fmtTime(paused.second)}", style = MaterialTheme.typography.titleLarge)
                    Spacer(Modifier.height(6.dp))
                    MutedText("Xclude isn't checking the screen right now. Resuming is instant.")
                    Spacer(Modifier.height(14.dp))
                    Button(onClick = { c.resumeNow() }, modifier = Modifier.fillMaxWidth()) { Text("Resume now") }
                }
                else -> {
                    Text("Xclude is watching", style = MaterialTheme.typography.titleLarge, color = Amber)
                    Spacer(Modifier.height(6.dp))
                    MutedText(if (GuardService.canSeeImages()) "It checks images and words on your screen and backs out of anything explicit."
                          else "It checks words on your screen. Checking images needs Android 11 or later.")
                    if (GuardService.startedAt > 0) {
                        Spacer(Modifier.height(6.dp))
                        MutedText("Running since ${fmtTime(GuardService.startedAt)}." +
                            (if (GuardService.lastImageCheckAt > 0) " Last image check ${fmtTime(GuardService.lastImageCheckAt)}." else ""))
                    }
                }
            }
            if (needsNotif) {
                Spacer(Modifier.height(10.dp))
                TextButton(onClick = { notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS) }) {
                    Text("Let Xclude tell you when a wait is over")
                }
            }
        }

        if (enabled) KeepRunningCard()

        val week = Store.history().count { it.time > System.currentTimeMillis() - 7 * 86_400_000L }
        if (week > 0) {
            Spacer(Modifier.height(10.dp))
            MutedText("Xclude stepped in $week ${if (week == 1) "time" else "times"} in the last 7 days. Every one of those was a moment that passed.")
        }

        // ---- pause
        Heading("Pause")
        Card {
            when (c.status(Kind.PAUSE)) {
                "waiting" -> {
                    Text("Pause for ${c.payload(Kind.PAUSE).optInt("minutes", 60)} min: ${waitText(c, Kind.PAUSE)}", style = MaterialTheme.typography.titleSmall)
                    MutedText("If the urge has passed by then, you can just let it lapse.")
                    TextButton(onClick = { c.cancel(Kind.PAUSE) }) { Text("Cancel the pause") }
                }
                "ready" -> {
                    Text("Your pause is ready", style = MaterialTheme.typography.titleSmall)
                    MutedText("Start it within the next hour, or it lapses.")
                    Row {
                        Button(onClick = { c.pauseNow() }) { Text("Start pause now") }
                        TextButton(onClick = { c.cancel(Kind.PAUSE) }) { Text("I don't need it") }
                    }
                }
                else -> {
                    MutedText("A pause starts ${c.waitHours} hours after you ask for it.")
                    Spacer(Modifier.height(8.dp))
                    Row { PAUSE_CHOICES_MIN.forEach { m -> Choice(if (m < 60) "$m min" else "${m / 60} h", pauseMinutes == m) { pauseMinutes = m } } }
                    TextButton(onClick = { confirmPause = true }) { Text("Ask for a pause") }
                }
            }
        }

        // ---- waiting settings
        if (c.status(Kind.SETTINGS) != "none") {
            Heading("Looser settings")
            Card {
                val fields = c.payload(Kind.SETTINGS).keys().asSequence().toList()
                Text(Changes.describe(fields).replaceFirstChar { it.uppercase() }, style = MaterialTheme.typography.titleSmall)
                if (c.status(Kind.SETTINGS) == "ready") {
                    MutedText("Ready. Apply within the next hour, or it lapses.")
                    Row {
                        Button(onClick = { c.applyWaitingSettings() }) { Text("Apply") }
                        TextButton(onClick = { c.cancel(Kind.SETTINGS) }) { Text("Keep things as they are") }
                    }
                } else {
                    MutedText(waitText(c, Kind.SETTINGS))
                    TextButton(onClick = { c.cancel(Kind.SETTINGS) }) { Text("Cancel the change") }
                }
            }
        }

        Spacer(Modifier.height(10.dp))
        NavRow("Settings", "How strict Xclude is, and the wait") { go(Screen.SETTINGS) }
        NavRow("Planned pauses", "Times Xclude takes a break by itself") { go(Screen.SCHEDULES) }
        NavRow("Your note and next steps", "What you see after Xclude steps in") { go(Screen.NOTE) }
        NavRow("Apps never checked", "For apps Xclude gets wrong") { go(Screen.APPS) }
        NavRow("History and wiping data", "When it stepped in, and deleting that") { go(Screen.HISTORY) }
        NavRow("How Xclude works", "What it reads, and what it keeps") { go(Screen.ABOUT) }

        // ---- switch off
        Heading("Switch off or uninstall")
        Card {
            when (c.status(Kind.OFF)) {
                "waiting" -> {
                    Text(waitText(c, Kind.OFF), style = MaterialTheme.typography.titleSmall)
                    MutedText("Until then, Xclude steps back out of its own settings and its uninstall screen.")
                    TextButton(onClick = { c.cancel(Kind.OFF) }) { Text("Cancel, keep Xclude on") }
                }
                "ready" -> {
                    Text("You can switch Xclude off for the next hour", style = MaterialTheme.typography.titleSmall)
                    Spacer(Modifier.height(8.dp))
                    Button(onClick = { ctx.startActivity(Intent(AndroidSettings.ACTION_ACCESSIBILITY_SETTINGS)) }, modifier = Modifier.fillMaxWidth()) {
                        Text("Open Accessibility settings")
                    }
                    OutlinedButton(onClick = {
                        ctx.startActivity(Intent(Intent.ACTION_DELETE, Uri.parse("package:${ctx.packageName}")))
                    }, modifier = Modifier.fillMaxWidth()) { Text("Uninstall Xclude") }
                    TextButton(onClick = { c.cancel(Kind.OFF) }) { Text("Changed my mind, keep it on") }
                }
                else -> {
                    MutedText("Switching off waits ${c.waitHours} hours, like a pause. Restarting the phone in safe mode always switches Xclude off, if you ever need it gone at once.")
                    TextButton(onClick = { confirmOff = true }) { Text("Ask to switch off") }
                }
            }
        }
    }

    if (confirmPause) ConfirmDialog(
        title = "Ask for a ${if (pauseMinutes < 60) "$pauseMinutes-minute" else "${pauseMinutes / 60}-hour"} pause?",
        text = "It will be ready at ${fmtTime(c.now() + c.waitHours * 3_600_000L)}. If the urge has passed by then, you can let it lapse.",
        confirm = "Ask for it", onConfirm = { c.request(Kind.PAUSE, org.json.JSONObject().put("minutes", pauseMinutes)) },
        onDismiss = { confirmPause = false })
    if (confirmOff) ConfirmDialog(
        title = "Ask to switch Xclude off?",
        text = "In ${c.waitHours} hours you'll get an hour to switch it off or uninstall it. Nothing changes until then.",
        confirm = "Ask", onConfirm = { c.request(Kind.OFF) }, onDismiss = { confirmOff = false })
    if (showDisclosure) AlertDialog(
        onDismissRequest = { showDisclosure = false },
        title = { Text("Before you turn it on") },
        text = {
            Text("Xclude uses Android's accessibility service to read the words on your screen, take screenshots to check images, and press Back or Home when it finds something explicit. It also steps out of its own uninstall and switch-off screens until your wait is over.\n\nAll of it happens on this phone. Xclude has no internet permission, keeps no screenshots, and keeps no record of what you read.")
        },
        confirmButton = {
            TextButton(onClick = {
                showDisclosure = false
                ctx.startActivity(Intent(AndroidSettings.ACTION_ACCESSIBILITY_SETTINGS))
            }) { Text("Open settings") }
        },
        dismissButton = { TextButton(onClick = { showDisclosure = false }) { Text("Not now", color = Muted) } },
        containerColor = SurfaceDawn,
    )
}

@Composable
private fun ConfirmDialog(title: String, text: String, confirm: String, onConfirm: () -> Unit, onDismiss: () -> Unit) =
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) }, text = { Text(text) },
        confirmButton = { TextButton(onClick = { onConfirm(); onDismiss() }) { Text(confirm) } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel", color = Muted) } },
        containerColor = SurfaceDawn,
    )

// ---------------------------------------------------------------- settings

@Composable
private fun SettingsScreen(back: () -> Unit) {
    val c = Store.controller
    var draft by remember { mutableStateOf(c.pendingSettings()) }
    var result by remember { mutableStateOf<String?>(null) }
    val sensitivity = listOf(0.75 to "Stricter", 0.85 to "Balanced", 0.92 to "Fewer mistakes")
    Page("Settings", back) {
        MutedText("Making Xclude stricter works at once. Making it looser waits ${c.waitHours} hours.")
        Heading("What Xclude checks")
        SwitchRow("Images", if (GuardService.canSeeImages()) "Looks at the screen about once a second" else "Needs Android 11 or later",
            draft.checkImages, enabled = GuardService.canSeeImages()) { draft = draft.copy(checkImages = it) }
        SwitchRow("Words", "Explicit words in any app, including the address bar", draft.checkText) { draft = draft.copy(checkText = it) }
        SwitchRow("Guard Xclude's own settings", "Steps back out of Xclude's uninstall and switch-off screens until your wait is over",
            draft.guardSettings) { draft = draft.copy(guardSettings = it) }

        Heading("How sure Xclude must be")
        Row { sensitivity.forEach { (v, l) -> Choice(l, kotlin.math.abs(draft.visualThreshold - v) < 0.001) {
            draft = draft.copy(visualThreshold = v, instantThreshold = if (v > 0.9) 0.96 else 0.93)
        } } }
        MutedText("Stricter catches more, and sometimes closes things that are fine.")

        Heading("Checks in a row before closing")
        Row { listOf(1, 2, 3).forEach { n -> Choice("$n", draft.requiredStrikes == n) { draft = draft.copy(requiredStrikes = n) } } }
        MutedText("A very clear image closes at once either way.")

        Heading("Time between image checks")
        Row { listOf(500 to "0.5 s", 1000 to "1 s", 2000 to "2 s").forEach { (ms, l) ->
            Choice(l, draft.scanIntervalMs == ms) { draft = draft.copy(scanIntervalMs = ms) } } }
        MutedText("Shorter is quicker to step in and uses a little more battery.")

        Heading("The wait")
        Row { WAIT_CHOICES_HOURS.forEach { h -> Choice("$h hours", draft.unlockWaitHours == h) { draft = draft.copy(unlockWaitHours = h) } } }

        Spacer(Modifier.height(20.dp))
        Button(onClick = {
            val r = c.changeSettings(draft)
            result = buildString {
                if (r.applied.isNotEmpty()) append("On now: ${Changes.describe(r.applied)}. ")
                if (r.waiting.isNotEmpty()) append("Waiting until ${fmtTime(r.readyAt ?: 0)}: ${Changes.describe(r.waiting)}.")
                if (isEmpty()) append("Nothing changed.")
            }
            draft = c.pendingSettings()
        }, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Save") }
        result?.let { Spacer(Modifier.height(10.dp)); Text(it, color = Cream) }
    }
}

// ---------------------------------------------------------------- planned pauses

@Composable
private fun SchedulesScreen(back: () -> Unit) {
    rememberVersion()
    val ctx = LocalContext.current
    val c = Store.controller
    var label by remember { mutableStateOf("") }
    var days by remember { mutableStateOf(setOf(1, 2, 3, 4, 5)) }
    var once by remember { mutableStateOf<LocalDate?>(null) }
    var start by remember { mutableStateOf("19:00") }
    var end by remember { mutableStateOf("21:00") }
    var message by remember { mutableStateOf<String?>(null) }
    val names = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    Page("Planned pauses", back) {
        MutedText("Times Xclude takes a break by itself, like a film night with family. Adding one waits ${c.waitHours} hours. Removing one is instant.")
        Spacer(Modifier.height(12.dp))
        val active = c.settings.schedules
        val waiting = c.pendingSettings().schedules.filter { it !in active }
        if (active.isEmpty() && waiting.isEmpty()) MutedText("None yet.")
        (active.map { it to false } + waiting.map { it to true }).forEach { (s, isWaiting) ->
            Card(Modifier.padding(bottom = 8.dp)) {
                Text(Schedules.describe(s), style = MaterialTheme.typography.titleSmall)
                if (isWaiting) MutedText(waitText(c, Kind.SETTINGS))
                TextButton(onClick = { c.removeListItem("schedules", s.toJson().toString()) }) { Text("Remove") }
            }
        }

        Heading("Add a planned pause")
        OutlinedTextField(label, { label = it.take(40) }, Modifier.fillMaxWidth(), placeholder = { Text("Name, like Film night", color = Muted) })
        Spacer(Modifier.height(10.dp))
        Row(Modifier.horizontalScroll(rememberScrollState())) {
            names.forEachIndexed { i, n -> Choice(n, once == null && (i + 1) in days) {
                once = null; days = if ((i + 1) in days) days - (i + 1) else days + (i + 1) } }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Choice(once?.toString() ?: "Just once, on a date", once != null) {
                val t = LocalDate.now()
                DatePickerDialog(ctx, { _, y, m, d -> once = LocalDate.of(y, m + 1, d) }, t.year, t.monthValue - 1, t.dayOfMonth).show()
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            TimeButton(ctx, "From $start", start) { start = it }
            Spacer(Modifier.width(8.dp))
            TimeButton(ctx, "To $end", end) { end = it }
        }
        MutedText("Up to $MAX_SCHEDULE_HOURS hours, within one day.")
        Spacer(Modifier.height(14.dp))
        Button(onClick = {
            val item = Schedule(label.ifBlank { "Planned pause" }, start, end,
                days = if (once == null) days.sorted() else emptyList(), date = once?.toString())
            val clean = Schedules.clean(listOf(item))
            if (clean.isEmpty()) { message = "That doesn't work as a pause. Check the days and that it ends after it starts, within $MAX_SCHEDULE_HOURS hours."; return@Button }
            val r = c.changeSettings(c.pendingSettings().copy(schedules = c.pendingSettings().schedules + clean))
            message = "Added. It counts from ${fmtTime(r.readyAt ?: c.now())}."
            label = ""
        }, modifier = Modifier.fillMaxWidth()) { Text("Add") }
        message?.let { Spacer(Modifier.height(8.dp)); Text(it) }
    }
}

@Composable
private fun TimeButton(ctx: Context, text: String, value: String, onPick: (String) -> Unit) {
    OutlinedButton(onClick = {
        val (h, m) = Schedules.parseHhMm(value) ?: (19 to 0)
        TimePickerDialog(ctx, { _, hh, mm -> onPick("%02d:%02d".format(hh, mm)) }, h, m, true).show()
    }) { Text(text) }
}

// ---------------------------------------------------------------- apps never checked

@Composable
private fun AppsScreen(back: () -> Unit) {
    rememberVersion()
    val ctx = LocalContext.current
    val c = Store.controller
    val apps = remember {
        val pm = ctx.packageManager
        pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
            .map { it.activityInfo.packageName to it.loadLabel(pm).toString() }
            .distinctBy { it.first }
            .filter { it.first != ctx.packageName && !GuardService.isBrowser(ctx, it.first) }
            .sortedBy { it.second.lowercase() }
    }
    val active = c.settings.neverScanned
    val pending = c.pendingSettings().neverScanned
    Page("Apps never checked", back) {
        MutedText("For apps where Xclude keeps stepping in by mistake, like a drawing or medical app. Adding one waits ${c.waitHours} hours; removing is instant. Browsers can't be added, because one tab can show anything.")
        Spacer(Modifier.height(10.dp))
        apps.forEach { (pkg, name) ->
            val on = pkg in active
            val waiting = !on && pkg in pending
            Row(Modifier.fillMaxWidth().clickable {
                if (on || waiting) c.removeListItem("neverScanned", pkg)
                else c.changeSettings(c.pendingSettings().copy(neverScanned = pending + pkg))
            }.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Checkbox(on || waiting, null, colors = CheckboxDefaults.colors(checkedColor = Amber, checkmarkColor = OnAmber))
                Column {
                    Text(name)
                    if (waiting) Text(waitText(c, Kind.SETTINGS), color = Muted, style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
}

// ---------------------------------------------------------------- note

@Composable
private fun NoteScreen(back: () -> Unit) {
    val c = Store.controller
    var note by remember { mutableStateOf(c.settings.noteToSelf) }
    var steps by remember { mutableStateOf(c.settings.nextSteps) }
    var own by remember { mutableStateOf("") }
    var showCard by remember { mutableStateOf(c.settings.showAfterClose) }
    var saved by remember { mutableStateOf(false) }
    Page("Your note and next steps", back) {
        MutedText("Right after Xclude steps in, you see your note and one of these steps. Changes here are instant.")
        Heading("Your note")
        OutlinedTextField(note, { note = it.take(500); saved = false }, Modifier.fillMaxWidth().heightIn(min = 110.dp),
            placeholder = { Text(DEFAULT_NOTE, color = Muted) })
        Heading("Next steps")
        (DEFAULT_NEXT_STEPS + steps.filter { it !in DEFAULT_NEXT_STEPS }).forEach { s ->
            Row(Modifier.fillMaxWidth().clickable { steps = if (s in steps) steps - s else steps + s; saved = false },
                verticalAlignment = Alignment.CenterVertically) {
                Checkbox(s in steps, null, colors = CheckboxDefaults.colors(checkedColor = Amber, checkmarkColor = OnAmber))
                Text(s)
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(own, { own = it.take(80) }, Modifier.weight(1f), placeholder = { Text("Your own", color = Muted) }, singleLine = true)
            TextButton(onClick = { if (own.isNotBlank()) { steps = steps + own.trim(); own = ""; saved = false } }) { Text("Add") }
        }
        SwitchRow("Show this after a close", "Turn off to go straight back to your phone", showCard) { showCard = it; saved = false }
        Spacer(Modifier.height(16.dp))
        Button(onClick = {
            c.changeSettings(c.settings.copy(noteToSelf = note.trim(), nextSteps = steps, showAfterClose = showCard))
            saved = true
        }, modifier = Modifier.fillMaxWidth()) { Text(if (saved) "Saved" else "Save") }
    }
}

// ---------------------------------------------------------------- history

@Composable
private fun HistoryScreen(back: () -> Unit) {
    rememberVersion()
    var confirm by remember { mutableStateOf(false) }
    val events = Store.history().reversed()
    Page("History and wiping data", back) {
        MutedText("Xclude keeps only when it stepped in and in which app. Never the words, never a picture, never a web address.")
        Spacer(Modifier.height(12.dp))
        if (events.isEmpty()) MutedText("Nothing here.")
        events.take(60).forEach { e ->
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
                Text(fmtTime(e.time), color = Muted, modifier = Modifier.width(130.dp))
                Text(e.app, modifier = Modifier.weight(1f))
                Text(if (e.byText) "words" else "image", color = Muted)
            }
        }
        Spacer(Modifier.height(20.dp))
        OutlinedButton(onClick = { confirm = true }, modifier = Modifier.fillMaxWidth()) { Text("Delete history") }
        MutedText("This also deletes the technical log. Your settings, note and any waits stay as they are.", Modifier.padding(top = 6.dp))
    }
    if (confirm) ConfirmDialog("Delete the history?", "This removes every entry above from this phone.", "Delete",
        onConfirm = { Store.wipeHistory(); Diag.clear() }, onDismiss = { confirm = false })
}

// ---------------------------------------------------------------- keep running

private val isXiaomi = Build.MANUFACTURER.lowercase() in setOf("xiaomi", "redmi", "poco")

private fun prefs(ctx: Context) = ctx.getSharedPreferences("setup", Context.MODE_PRIVATE)

/** Phones stop background apps to save battery; Android then switches the guard off quietly. */
@Composable
private fun KeepRunningCard() {
    val ctx = LocalContext.current
    val pm = ctx.getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
    val batteryOk = pm.isIgnoringBatteryOptimizations(ctx.packageName)
    var autostartDone by remember { mutableStateOf(prefs(ctx).getBoolean("autostart_done", false)) }
    if (batteryOk && (!isXiaomi || autostartDone)) return

    fun open(intent: Intent, fallback: Intent? = null) {
        GuardService.allowSetupScreens()
        try { ctx.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        catch (e: Exception) { fallback?.let { try { ctx.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (x: Exception) {} } }
    }
    val appInfo = Intent(AndroidSettings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}"))

    Spacer(Modifier.height(12.dp))
    Card {
        Text("Keep Xclude running", style = MaterialTheme.typography.titleLarge)
        Spacer(Modifier.height(6.dp))
        MutedText("To save battery, your phone can stop Xclude in the background, and then it quietly stops watching. These steps keep it on.")
        if (!batteryOk) {
            Spacer(Modifier.height(12.dp))
            Text("1. Let it run in the background", style = MaterialTheme.typography.titleSmall)
            MutedText("Choose Allow when your phone asks.")
            @Suppress("BatteryLife")
            TextButton(onClick = {
                open(Intent(AndroidSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${ctx.packageName}")),
                    Intent(AndroidSettings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            }) { Text("Allow background running") }
        } else {
            Spacer(Modifier.height(8.dp))
            MutedText("✓ Background running is allowed.")
        }
        if (isXiaomi && !autostartDone) {
            Spacer(Modifier.height(12.dp))
            Text("${if (batteryOk) "1" else "2"}. Turn on Autostart", style = MaterialTheme.typography.titleSmall)
            MutedText("On Xiaomi, Redmi and POCO phones, find Xclude in the Autostart list and switch it on.")
            TextButton(onClick = {
                open(Intent().setClassName("com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity"), appInfo)
            }) { Text("Open Autostart") }
            Text("${if (batteryOk) "2" else "3"}. Set Battery saver to No restrictions", style = MaterialTheme.typography.titleSmall)
            MutedText("In App info, tap Battery saver (or App battery usage) and choose No restrictions. Xclude lets you through to that page for the next 3 minutes.")
            TextButton(onClick = { open(appInfo) }) { Text("Open App info") }
            Text("${if (batteryOk) "3" else "4"}. Lock it in recent apps", style = MaterialTheme.typography.titleSmall)
            MutedText("Open your recent apps, press and hold Xclude, and tap the lock.")
            Spacer(Modifier.height(10.dp))
            OutlinedButton(onClick = { prefs(ctx).edit().putBoolean("autostart_done", true).apply(); autostartDone = true },
                modifier = Modifier.fillMaxWidth()) { Text("I've done these") }
        }
    }
}

// ---------------------------------------------------------------- about

@Composable
private fun AboutScreen(back: () -> Unit) {
    Page("How Xclude works", back) {
        Heading("What it reads")
        Text("Android lets Xclude read the words apps show (web pages, titles, the address bar) and take a screenshot about once a second. A small model on your phone scores each screenshot for explicit images.")
        Heading("What it does")
        Text("When it finds something, it presses Back. If the same app shows it again within a few seconds, it goes to your Home screen. Then it shows your note.")
        Heading("What it keeps")
        Text("Only the time and the app's name for each close, so you can see your progress. Screenshots are checked in memory and thrown away. Xclude has no internet permission, so nothing can leave your phone.")
        Heading("What it can't do")
        Text("Android hides some screens from every app, such as incognito tabs and some video apps, so images there can't be checked; words usually still can. Images need Android 11 or later. Restarting in safe mode switches Xclude off.")
        Heading("If Xclude stops working")
        Text("Xclude keeps a short technical log on this phone: when the guard started and stopped, memory warnings and errors. Never what was on screen. Sharing it helps find out why it stopped.")
        val ctx = LocalContext.current
        TextButton(onClick = {
            val text = Diag.header(ctx) +
                "Switched on: ${GuardService.isEnabled(ctx)}, running: ${GuardService.instance != null}\n\n" + Diag.read()
            ctx.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain")
                .putExtra(Intent.EXTRA_SUBJECT, "Xclude diagnostics").putExtra(Intent.EXTRA_TEXT, text), "Share diagnostics"))
        }) { Text("Share diagnostics") }
        Spacer(Modifier.height(16.dp))
        MutedText("Xclude is free. Made by Chimdike John.")
    }
}
