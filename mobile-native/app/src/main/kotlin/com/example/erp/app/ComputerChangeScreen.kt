package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminPhone
import com.example.erp.core.ComputerChange
import com.example.erp.core.ComputerChanges
import com.example.erp.core.NotMeSaid
import com.example.erp.core.Why
import com.example.erp.core.SlowDown
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Why there is no change to show, in words; [auto]: it is read again by itself. */
private class NoChange(val words: String, val auto: Boolean, val why: Why?)

private fun Listed<ComputerChange>.trouble() = NoChange(if (offline) ComputerChanges.NO_SIGNAL else problem ?: "", auto = offline || why != null, why = why)

/**
 * P364 (rules in core ComputerChanges): the admin's settings change started on a computer. Scan its QR code ([reader]
 * takes no other code), read what it changes, then the fingerprint, or "Not me". Only the row in the admin's area leads
 * here: no link, alert or other app. No screenshot by the phone, the camera's page too; nothing is kept on the phone.
 *
 * @param onSessions the page "Sign out other devices" with its "End all other sign-ins"; null: this person has it not.
 */
@Composable
internal fun ComputerChangeScreen(server: ServerAdminLists, sign: Sign, onLeave: () -> Unit, onSessions: (() -> Unit)?, reader: @Composable (onRead: (String?) -> Unit) -> Unit) {
    KeepOffScreenshots()
    var id by remember { mutableStateOf<String?>(null) }
    // Said in place of the change: this code leads no further.
    var ended by remember { mutableStateOf<String?>(null) }
    var notMe by remember { mutableStateOf(false) }
    val now = id
    val words = ended
    when {
        words != null -> AdminPage(onLeave, ComputerChanges.TITLE) { NoMore(words) { ended = null; id = null } }
        now == null -> Column(Modifier.fillMaxSize()) {
            TopBar(Modifier.padding(horizontal = 8.dp), onBack = onLeave)
            Box(Modifier.weight(1f)) {
                reader { text ->
                    if (text == null) onLeave()
                    else {
                        id = ComputerChanges.id(text)
                        // The reader hands on no other code; asked again all the same.
                        if (id == null) ended = ComputerChanges.NOT_A_CHANGE
                    }
                }
            }
        }
        notMe -> NotMePage(server, now, onLeave, onSessions)
        else -> {
            var version by remember { mutableIntStateOf(0) }
            val read = rememberListed(version) { server.computerChange(now) }
            val change = read?.value
            if (change != null) ConfirmPage(server, sign, change, onLeave, onNotMe = { notMe = true }, onEnded = { ended = it })
            else AdminPage(onLeave, ComputerChanges.TITLE) {
                val trouble = read?.trouble()
                when {
                    trouble == null -> Status(StatusKind.WAIT, "Reading the settings.")
                    trouble.auto -> {
                        Notice(StatusKind.NONE, if (trouble.why == Why.SLOW_DOWN || trouble.why == Why.SERVER_FAILED) byItselfNow() else trouble.words)
                        AutoRecover(true) { version++ }
                        QuietRetry { version++ }
                    }
                    else -> NoMore(trouble.words) { id = null }
                }
            }
        }
    }
}

@Composable
private fun NoMore(words: String, onScan: () -> Unit) {
    Notice(StatusKind.BAD, words)
    MainButton("Scan a new code", onScan)
}

/** What the admin confirms: exactly what is signed (core ComputerChange.args). */
@Composable
private fun ConfirmPage(server: ServerAdminLists, sign: Sign, change: ComputerChange, onLeave: () -> Unit, onNotMe: () -> Unit, onEnded: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var looking by remember { mutableStateOf(false) }
    // One request ID for one scan: the open page repeats with it; the same code scanned again starts new, so a new
    // fingerprint never goes with the old signature.
    val key = "computer\n${change.id}"
    DisposableEffect(key) { onDispose { AdminListIds.forget(key) } }
    val until = remember { Recover.clock() + change.expiresInS * 1000 }
    // Read once more before the fingerprint: without signal, or once the change is gone, nothing is signed at all.
    val lookThenSign: Sign = { what, done ->
        looking = true
        scope.launch {
            val now = OfflineReads.within({ Listed<ComputerChange>(null, ComputerChanges.NO_SIGNAL, offline = true) }) { server.computerChange(change.id) }
            looking = false
            val trouble = now.trouble()
            when {
                now.value?.copy(expiresInS = change.expiresInS) == change -> sign(what, done)
                now.value != null -> onEnded(AdminPhone.refusal("stale_decision").orEmpty())
                // It follows a tap on Confirm: a 429 keeps a save's words.
                trouble.auto -> done(false, if (trouble.why == Why.SLOW_DOWN) SlowDown.SLOW_DOWN else trouble.words)
                else -> onEnded(trouble.words)
            }
        }
    }
    ChangePage(
        server, lookThenSign, ComputerChanges.QUESTION, held = false, onBack = onLeave, onFresh = onLeave,
        result = { AdminPhone.settingResult(change.setting, change.value, it, change.value) },
        refusal = { code, said -> ComputerChanges.refusal(code, said) ?: said }, doneLabel = "Back",
        onRefused = { _, words -> onEnded(words); true }, askAgain = ComputerChanges.NO_ANSWER_YET, askedOut = ComputerChanges.NO_ANSWER_LEFT, asksItself = { Recover.clock() < until },
    ) { submit ->
        MaterialTheme.typography.titleLarge.let { Text(change.setting.label, style = it, color = Look.Ink, autoSize = WholeWords(it.fontSize.value.toInt(), 15, oneLine = false)) }
        NowAndAfter(change.words(change.setting.value), change.words(change.value))
        Text("Reason typed on the computer: ${change.reason}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Text(change.started, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        if (looking) Status(StatusKind.WAIT, "Reading the settings.")
        else {
            MainButton(ComputerChanges.CONFIRM, {
                submit(AdminChange(key, AdminPhone.SETTING_SET, "Change a setting", change.args, "Change ${AdminPhone.change(change.setting, change.value)}. Reason: ${change.reason}"), null)
            })
            OutlineButton(ComputerChanges.NOT_ME, onNotMe)
        }
    }
}

/** "Not me": the stop goes at once, without a fingerprint (it only takes something away), and again by itself until it is answered. */
@Composable
private fun NotMePage(server: ServerAdminLists, id: String, onLeave: () -> Unit, onSessions: (() -> Unit)?) {
    var version by remember { mutableIntStateOf(0) }
    var said by remember { mutableStateOf<NotMeSaid?>(null) }
    LaunchedEffect(version) {
        said = null
        val key = "computer, not me\n$id"
        val request = AdminListIds.of(key)
        val (got, code) = withContext(Dispatchers.IO) { server.change(request, ComputerChanges.NOT_ME, ComputerChanges.STOP, mapOf("change" to id, "request_id" to request)) }
        said = ComputerChanges.notMe(got, code).also { if (!it.again) AdminListIds.forget(key) }
    }
    val answer = said
    AdminPage({ if (answer != null) onLeave() }, ComputerChanges.NOT_ME) {
        if (answer == null) Status(StatusKind.WAIT, "Sending. Wait for the answer.")
        else {
            Notice(if (answer.done) StatusKind.WARN else if (answer.again) StatusKind.WAIT else StatusKind.BAD, answer.words)
            if (answer.again) {
                AutoRecover(true) { version++ }
                QuietRetry { version++ }
            }
            if (onSessions != null) MainButton(ComputerChanges.END_OTHERS, onSessions)
            OutlineButton("Back", onLeave)
        }
    }
}
