package app.xclude.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.xclude.core.DEFAULT_NEXT_STEPS
import app.xclude.core.DEFAULT_NOTE
import app.xclude.core.Store
import app.xclude.core.WRONG_CLOSE_MIN

/** Shown right after a close: the user's own note and one next step. */
class AfterCloseActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Store.init(this)
        val pkg = intent.getStringExtra(EXTRA_PKG).orEmpty()
        val app = intent.getStringExtra(EXTRA_APP).orEmpty()
        val browser = intent.getBooleanExtra(EXTRA_BROWSER, true)
        setContent { XcludeTheme { Card(pkg, app, browser) { finish() } } }
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        recreate()
    }

    @Composable
    private fun Card(pkg: String, app: String, browser: Boolean, done: () -> Unit) {
        val c = Store.controller
        val note = c.settings.noteToSelf.trim().ifEmpty { DEFAULT_NOTE }
        val step = remember { (c.settings.nextSteps.ifEmpty { DEFAULT_NEXT_STEPS }).random() }
        var message by remember { mutableStateOf<String?>(null) }
        var passesLeft by remember { mutableIntStateOf(c.wrongCloseLeft()) }

        Column(
            Modifier.fillMaxSize().background(Ink).systemBarsPadding().verticalScroll(rememberScrollState())
                .padding(28.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Spacer(Modifier.height(24.dp))
            XLogo(44.dp)
            Spacer(Modifier.height(28.dp))
            Text("Xclude stepped in.", color = Muted, style = MaterialTheme.typography.bodyLarge)
            Spacer(Modifier.height(10.dp))
            Text(note, style = MaterialTheme.typography.headlineMedium.copy(fontSize = 26.sp, lineHeight = 34.sp))
            Spacer(Modifier.height(32.dp))
            Surface(color = SurfaceDawn, shape = MaterialTheme.shapes.large) {
                Column(Modifier.fillMaxWidth().padding(20.dp)) {
                    Text("One next step", color = Muted, style = MaterialTheme.typography.labelMedium)
                    Spacer(Modifier.height(6.dp))
                    Text(step, color = Amber, style = MaterialTheme.typography.titleLarge)
                }
            }
            Spacer(Modifier.height(32.dp))
            Button(onClick = done, modifier = Modifier.fillMaxWidth().height(54.dp)) {
                Text("I'm okay", style = MaterialTheme.typography.labelLarge.copy(fontSize = 16.sp))
            }
            if (pkg.isNotEmpty() && !browser) {
                Spacer(Modifier.height(10.dp))
                if (passesLeft > 0) {
                    TextButton(onClick = {
                        val (ok, msg) = c.wrongClose(pkg, app, browser)
                        message = msg
                        passesLeft = c.wrongCloseLeft()
                        if (ok) window.decorView.postDelayed({ done() }, 1800)
                    }, modifier = Modifier.fillMaxWidth()) {
                        Text("Closed by mistake? Allow $app for $WRONG_CLOSE_MIN min ($passesLeft left today)",
                            color = Muted, textAlign = TextAlign.Center)
                    }
                } else {
                    Text("Both wrong-close passes are used today.", color = Muted,
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.fillMaxWidth(),
                        textAlign = TextAlign.Center)
                }
            }
            message?.let {
                Spacer(Modifier.height(8.dp))
                Text(it, color = Cream, style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center)
            }
        }
    }

    companion object {
        const val EXTRA_PKG = "pkg"
        const val EXTRA_APP = "app"
        const val EXTRA_BROWSER = "browser"
    }
}
