package com.example.erp.app

import android.os.SystemClock
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.example.erp.core.AppSettings
import com.example.erp.core.ChatGate
import java.time.LocalDateTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * Chat against the library (P1b), for the frame: the activity's [link], started with the facts only the activity has
 * ([start]: the modules, the chat name, the lock, the offline limit). [walk] walks a tapped chat sign-in inside the app,
 * with a fingerprint. [version] moves when chat was signed in or taken away elsewhere, so the place starts chat again.
 * [hiddenIn]: how long until the offline limit hides what is kept (0: now), so chat is started again at that moment,
 * not up to a minute later (rule 7, as Mail's b74).
 */
class ChatHere(val link: ChatLink, val version: Int, val start: () -> ChatGate, val walk: Walk, val hiddenIn: () -> Long = { Long.MAX_VALUE })

/** How often the open Chat place reads the lock and the offline limit again by itself. */
private const val RECHECK_MS = 60_000L

/** Never sooner than this: the limit's own moment is checked, then the next one. */
private const val MIN_WAKE_MS = 250L

/**
 * The app is in front again after it was behind (never on opening the page): [back] runs at once, before the page is drawn
 * again. The wait of an open page stands still while the phone sleeps, but the offline limit runs on (the owner, 24 Dec
 * 2026). ON_START, not ON_RESUME: the screen going off stops the page before the phone sleeps, and this is the first event
 * on the way back.
 */
@Composable
internal fun OnReturn(back: () -> Unit) {
    var behind by remember { mutableStateOf(false) }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { behind = true }
    LifecycleEventEffect(Lifecycle.Event.ON_START) {
        if (behind) {
            behind = false
            back()
        }
    }
}

/** The chat sign-in button. */
const val SIGN_IN_TO_CHAT = "Sign in to chat"

/**
 * The Chat place with the real chat: its gate's sentence, the chat sign-in, or the chat screen. While it is in front a
 * read that failed is tried again ([ChatLink.front]); otherwise only what the library tells changes it.
 */
@Composable
fun ServerChatScreen(here: ChatHere, sign: (String, (Boolean, String?) -> Unit) -> Unit, settings: AppSettings, asked: String?, onOpened: () -> Unit) {
    val link = here.link
    var tick by remember { mutableIntStateOf(0) }
    // SF2: the gate is the link's Compose state, so an ending by the server or a pause redraws at once. Each change the
    // library tells starts chat again (the lock and the offline limit are read anew), and so does every minute here, so
    // nothing of chat stays on the screen past the offline limit without a word from the library (rule 7).
    val changed = link.changes()?.collectAsState()?.value
    LaunchedEffect(here.version, tick, changed, link.signingIn) {
        while (true) {
            // Asked before the start and after it: a limit that ends in between answers "nothing to wait for" the second time,
            // and chat then stayed for the whole minute (the owner, 23 Dec 2026). On this thread, as the start's own look at
            // the limit, so the start never waits for a free IO thread.
            val before = here.hiddenIn()
            here.start()
            link.front(true) // after the start: the client is there now
            // In a minute, or when the offline limit ends if that comes first.
            delay(minOf(RECHECK_MS, before, withContext(Dispatchers.IO) { here.hiddenIn() }).coerceAtLeast(MIN_WAKE_MS))
        }
    }
    // The start looks at the limit now; the loop above then does what it does every minute and measures its wait anew.
    OnReturn {
        here.start()
        tick++
    }
    // Hidden by the offline limit: the app asks the server again at the recovery's passes, and this place looks after each.
    AutoRecover(link.gate == ChatGate.OFFLINE_TOO_LONG) { tick++ }
    DisposableEffect(link) { onDispose { link.front(false) } }
    Column(Modifier.fillMaxSize()) {
        when (val g = link.gate) {
            ChatGate.RUN -> {
                link.trouble()?.let { Notice(StatusKind.WARN, it, Modifier.padding(horizontal = Look.Gap, vertical = 8.dp)) }
                link.actions(sign)?.let { actions ->
                    Box(Modifier.weight(1f)) {
                        // ponytail: no task from chat yet. P406: without a signal the screen says so (the library's queue sends when it is back).
                        val spaces = link.spaces()
                        // P73: a tapped alert's room is looked for once chat has read its rooms (just unlocked, it has none yet);
                        // a room chat does not know then leaves the list as it is.
                        ChatScreen(spaces, LocalDateTime.now(), online = link.online(Recover.online, Recover.anyNetwork), manager = false, people = emptyMap(), actions = actions, asked = asked?.takeIf { spaces.isNotEmpty() }, onOpened = onOpened, settings = settings)
                    }
                }
            }
            ChatGate.SIGN_IN, ChatGate.ENDED -> Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                g.sentence?.let { Notice(StatusKind.WARN, it) }
                link.signInNote?.let { Notice(StatusKind.WARN, it) }
                MainButton(SIGN_IN_TO_CHAT, { link.signIn(SystemClock::elapsedRealtime, here.walk) { tick++ } }, enabled = !link.signingIn)
            }
            else -> g.sentence?.let { Notice(StatusKind.WARN, it, Modifier.padding(Look.Gap)) }
        }
    }
}
