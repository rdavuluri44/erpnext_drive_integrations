package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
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
import com.example.erp.core.HrRead
import com.example.erp.core.Incident
import com.example.erp.core.IncidentDecision
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import com.example.erp.core.SignedDecision
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** The incidents as read, with who is reading ([me], `bootstrap.user`: never decides their own). */
class Incidents(val me: String?, val list: List<Incident>)

/**
 * Presence incidents against the server (P172/P173; rules in core `Presence`): [reader] for the list (GET), [writer]
 * for a decision through the one [Saver] with its trace and request ID. Blocks: off the main thread. Nothing is kept.
 */
class ServerPresence(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    fun incidents(): Part<Incidents> {
        val boot = reader.call(ServerAttendance.BOOTSTRAP, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(boot)?.let { return Part.Missing(it) }
        val me = (boot as Reply.Answer).fields["user"]?.trim()?.takeIf { it.isNotEmpty() } ?: return Part.Missing(Why.UNREADABLE)
        val reply = reader.call(Presence.LIST, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val list = Presence.incidents(ServerAttendance.nested((reply as Reply.Answer).fields["value"])) ?: return Part.Missing(Why.UNREADABLE)
        return Part.Shown(Incidents(me, list))
    }

    /** One decision under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun decide(id: String, decision: IncidentDecision, args: Map<String, String?>): Pair<SaveResult, String?> {
        PresenceIds.sending = true
        try {
            return saver.save(id, "${decision.server} presence incident", Presence.DECIDE, args) to codes.take(id)
        } finally {
            PresenceIds.sending = false
        }
    }
}

/** The request ID of each decision not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object PresenceIds {
    private val ids = HashMap<String, String>()

    /**
     * A decision is on its way (set in the background call itself, cleared when it ends, whatever became of the
     * screen): no incident offers a decision meanwhile, also when the tool was left and opened again.
     */
    var sending by mutableStateOf(false)

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    @Synchronized
    fun isEmpty() = ids.isEmpty()

    @Synchronized
    fun clear() = ids.clear()
}

private fun toneKind(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

@Composable
private fun Page(onBack: () -> Unit, title: String, content: @Composable ColumnScope.() -> Unit) {
    // Who was away and why is personal: no screenshot and no picture in the recent apps, in every build (like pay).
    KeepOffScreenshots()
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

private fun line(incident: Incident) = listOfNotNull(Presence.whyWords(incident), incident.place).joinToString(", ") + "."

/** A decision to send, or sent without an answer for good: exactly these fields go (again) under the request ID of [key]. */
private class Kept(val decision: IncidentDecision, val key: String, val args: Map<String, String?>)

/**
 * Away-day incidents under More, for HR and the admin: the list, one incident with its decisions (never for the person
 * it concerns), each with a reason and signed with the fingerprint; the answer by its code in plain words.
 *
 * @param open the incident an Inbox row or an alert asked for: shown when the list has it, the list otherwise.
 */
@Composable
fun PresenceScreen(server: ServerPresence, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, open: String? = null) {
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<Incidents>?>(null) }
    var opened by remember(open) { mutableStateOf(open) }
    // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
    LaunchedEffect(version) { read = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.incidents() } }
    val again: () -> Unit = { read = null; version++ }
    // A decision ended that the incident page on screen did not send (the tool was left and opened again meanwhile):
    // what was read is from before it landed, so nothing of it is shown and the list is read again first.
    var wasSending by remember { mutableStateOf(PresenceIds.sending) }
    var sender by remember { mutableStateOf<String?>(null) }
    fun outdated() = wasSending && !PresenceIds.sending && (sender == null || sender != opened)
    val outdated = outdated()
    LaunchedEffect(PresenceIds.sending) {
        val sending = PresenceIds.sending
        if (outdated()) again()
        if (!sending) sender = null
        wasSending = sending
    }
    val current = if (outdated) null else read
    val shown = (current as? Part.Shown)?.value
    val incident = shown?.list?.firstOrNull { it.name == opened }
    if (incident != null) {
        IncidentPage(server, incident, shown.me, sign, onBack = { opened = null }, onFresh = { opened = null; again() }, onSent = { sender = incident.name })
        return
    }
    Page(onLeave, "Away-day incidents") {
        when (val now = current) {
            null -> Status(StatusKind.WAIT, "Reading the incidents.")
            is Part.Missing -> MissingRead(now.why, again)

            is Part.Shown -> {
                Text("People absent or on leave who used the app that day. Decide each one on this phone, with a reason.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (now.value.list.isEmpty()) Notice(StatusKind.OK, "No incidents for you to decide.")
                for (row in now.value.list) {
                    RowCard(R.drawable.ic_shield, row.person, line(row), pill = toneKind(row.state.tone) to row.state.word, onClick = { opened = row.name })
                }
            }
        }
    }
}

/** [onBack] leads to the list as it was read; [onFresh] reads it again first (after anything was sent); [onSent]: this page sends a decision. */
@Composable
private fun IncidentPage(
    server: ServerPresence, incident: Incident, me: String?, sign: (String, (Boolean, String?) -> Unit) -> Unit,
    onBack: () -> Unit, onFresh: () -> Unit, onSent: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var reason by remember(incident.name) { mutableStateOf("") }
    var answer by remember(incident.name) { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember(incident.name) { mutableStateOf(false) }
    // A refusal said the incident on screen is out of date: only reading the list again is offered.
    var stale by remember(incident.name) { mutableStateOf(false) }
    // A fingerprint question is open ([asking]) or the decision is on its way ([onWay]; [PresenceIds.sending] says
    // the same to a page opened again meanwhile): a second tap does nothing. Back waits only for [onWay] (b77).
    var asking by remember(incident.name) { mutableStateOf(false) }
    var onWay by remember(incident.name) { mutableStateOf(false) }
    // Read when asked, not when the page was drawn: two taps in one frame open one fingerprint question.
    fun busy() = asking || onWay || PresenceIds.sending
    var kept by remember(incident.name) { mutableStateOf<Kept?>(null) }
    // Something was sent from this page: the list behind it is out of date, so Back reads it again.
    var sent by remember(incident.name) { mutableStateOf(false) }
    // Whether this page is still on screen: a fingerprint answer that comes after it went sends nothing.
    val shown = remember(incident.name) { AtomicBoolean(true) }
    DisposableEffect(incident.name) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!(onWay || PresenceIds.sending)) (if (sent) onFresh() else onBack()) }

    fun send(what: Kept) {
        if (busy()) return
        asking = true
        sign("${what.decision.server}: ${incident.person}, ${Presence.whyWords(incident)}. Reason: ${what.args["reason"]}") { signed, trouble ->
            // The page went while the question was open: nothing is sent.
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            sent = true
            onWay = true
            onSent()
            // The request ID only now (accepted and signed): text never sent leaves none behind. A retry finds the same one.
            val id = PresenceIds.of(what.key)
            val args = what.args + ("request_id" to id)
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.decide(id, what.decision, args) }
                    // SD6 (S10): kept on the phone with its signature; it sends by itself, so no Try again.
                    if (result.kept) {
                        kept = null
                        answer = StatusKind.WAIT to result.sentence
                    } else when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            PresenceIds.forget(what.key)
                            kept = null
                            done = true
                            answer = StatusKind.OK to what.decision.done
                        }
                        // No answer: "Try again" sends exactly this again, under the same request ID.
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> {
                            kept = what
                            answer = StatusKind.NONE to result.sentence
                        }
                        // Still being carried out (409): no answer yet either, so the same request goes again.
                        else -> if (code == "in_progress") {
                            kept = what
                            answer = StatusKind.NONE to (Presence.refusal(code) ?: result.sentence)
                        } else {
                            PresenceIds.forget(what.key)
                            kept = null
                            stale = Presence.stale(code)
                            answer = StatusKind.BAD to (Presence.refusal(code) ?: result.sentence)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    Page(back, incident.person) {
        Text(line(incident), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Status(toneKind(incident.state.tone), incident.state.word)
        incident.reason?.let { Text("Reason given: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        val decisions = Presence.decisions(incident, me)
        val again = kept
        // SD13 (cleanup 3.62 a): the outbox still keeps this incident's signed decision: said so, no button.
        val held = heldDecision(setOf(Presence.DECIDE), incident.name)
        // Opus review 4: once the outbox finished it, the list is read again (never this page with its buttons).
        WhenHeldEnds(held, onWay, kept = answer?.second == SignedDecision.KEPT, onFresh)
        answer?.takeIf { !(held && it.second == SignedDecision.KEPT) }?.let { (kind, words) -> Notice(kind, words) }
        when {
            // On its way (also one sent before this page was opened again): no button, and the line says why Back waits.
            onWay || PresenceIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
            stale -> MainButton("Refresh the list", back)
            // Unanswered: the reason and the other decisions are locked until the same request is answered.
            again != null -> {
                Text("Reason: ${again.args["reason"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton("Try again", { send(again) })
            }
            incident.user == me -> Notice(StatusKind.INFO, "This is about you. Only HR decides this.") // the owner agreed, 8126980869; the MD's word is asked
            decisions.isEmpty() -> Text("Nothing to decide.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
            else -> {
                ReasonField(reason, { reason = Presence.limit(it) }, "Reason (5 to 1,000 characters)")
                Presence.reasonProblem(reason)?.let { if (reason.isNotEmpty()) Status(StatusKind.WARN, it) }
                for (decision in decisions) {
                    OutlineButton("${decision.button} with your fingerprint", {
                        val key = Presence.idKey(incident, decision, reason)
                        // Without a request ID yet: `send` gives it one once the fingerprint signed.
                        val args = Presence.args(incident, decision, reason, me, "")
                        // A problem with a typed reason is already shown under the field; say it once.
                        if (args == null) {
                            if (reason.isEmpty() || Presence.reasonProblem(reason) == null) answer = StatusKind.WARN to (Presence.reasonProblem(reason) ?: "Nothing to decide.")
                        } else {
                            send(Kept(decision, key, args))
                        }
                    }, danger = decision == IncidentDecision.SUSPEND)
                }
            }
        }
    }
}
