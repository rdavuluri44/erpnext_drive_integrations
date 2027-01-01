package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import com.example.erp.core.Ended
import com.example.erp.core.HrRead
import com.example.erp.core.OtherSession
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Sessions
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDateTime
import java.time.ZoneId
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** `my_sessions` as read; [phoneOnly]: the server said this is not the key phone. */
class SessionsRead(val part: Part<List<OtherSession>>, val phoneOnly: Boolean = false)

/**
 * The kill switch against the server (P183; rules in core `Sessions`): [reader] for `my_sessions` (GET), [writer] for
 * `end_other_sessions` and the admin's `tablet_allow` through the one [Saver] with its trace and request ID. Blocks:
 * off the main thread. The list is kept for reading offline (b34, core OfflineCopies); nothing else is.
 */
class ServerSessions(private val reader: Transport, writer: Transport, tracer: Tracer) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    fun sessions(): SessionsRead {
        val reply = reader.call(Sessions.LIST, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return SessionsRead(Part.Missing(it), phoneOnly = (reply as? Reply.Answer)?.fields?.get("code") == "phone_only") }
        val list = Sessions.sessions(mapOf("sessions" to ServerAttendance.nested((reply as Reply.Answer).fields["sessions"]))) ?: return SessionsRead(Part.Missing(Why.UNREADABLE))
        return SessionsRead(Part.Shown(list))
    }

    /** KS3 to KS5: ends every other session under the request ID [id]; the answer read, and the refusal's code. */
    fun end(id: String): Said {
        val result = saver.save(id, "End other sessions", Sessions.END, Sessions.endArgs(id))
        val done: Ended? = result.fields.takeIf { it.isNotEmpty() }?.let { f -> Sessions.ended(f.mapValues { (key, value) -> if (key in NESTED) ServerAttendance.nested(value) else value }) }
        return Sessions.said(result, codes.take(id), done)
    }

    /** KS6, KS7: the admin allows a tablet again, under the request ID [id]. */
    fun allowTablet(id: String, args: Map<String, String?>): Said {
        val result: SaveResult = saver.save(id, "Allow a tablet again", Sessions.TABLET_ALLOW, args)
        return Sessions.tabletSaid(result, codes.take(id))
    }

    private companion object {
        val NESTED = setOf("ended", "not_ended")
    }
}

private const val END_KEY = "sessions\nend"

/** Why the list could not be read, where the kill switch is not offered either. */
private val NO_END = setOf(Why.NOT_ALLOWED, Why.SIGNED_OUT)

/**
 * More, "Sign out other devices": the person's other sign-ins by device in plain words, one button that ends them all
 * (signed with the fingerprint, once per request ID; Try again sends the same request), and for the admin "Allow a
 * tablet again" (user ID, a reason of 5 to 1,000 characters, signed). The phone stays signed in. Every answer is a
 * fixed sentence; nothing the server wrote is shown, but its sentence for a phone clock that is ahead.
 */
@Composable
fun SessionsScreen(server: ServerSessions, sign: (String, (Boolean, String?) -> Unit) -> Unit, admin: Boolean, onLeave: () -> Unit, now: () -> LocalDateTime = LocalDateTime::now, zone: ZoneId = ZoneId.systemDefault()) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<SessionsRead?>(null) }
    // b34: the list from the copy kept on the phone (no connection): its time; nothing can be ended or allowed from it.
    var asOf by remember { mutableStateOf<Long?>(null) }
    LaunchedEffect(version) {
        read = null
        val kept = OfflineReads.read({ it.part is Part.Shown }) { server.sessions() }
        asOf = kept.asOf
        read = kept.value
    }
    // A fingerprint question is open, or a request is on its way: a second tap does nothing. Back waits only for the request (b77).
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    val gap = remember { RetryGap() }
    // KS5: a request ID still kept (an earlier end whose answer never came, also after leaving this screen): that same
    // request is offered first, never a new one beside it.
    var answer by remember { mutableStateOf(if (InboxIds.under(END_KEY).isNotEmpty()) Said(Sessions.EARLIER_UNANSWERED, false, keepId = true) else null) }
    var tabletAnswer by remember { mutableStateOf<Said?>(null) }
    var user by remember { mutableStateOf("") }
    var reason by remember { mutableStateOf("") }
    var trouble by remember { mutableStateOf<String?>(null) }
    var tabletTrouble by remember { mutableStateOf<String?>(null) }
    val shown = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    fun busy() = asking || sending
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!sending) onLeave() }
    BackHandler(onBack = back)
    // SD13, SD22: while the outbox keeps an "Allow a tablet" there is no button for another; its "No answer yet" goes with it.
    val tabletHeld = heldWhere(setOf(Sessions.TABLET_ALLOW))
    WhenHeldEnds(tabletHeld) { if (tabletAnswer?.kept == true) tabletAnswer = null }

    /** One signed request: the fingerprint, then [send] under the request ID of [key]; the ID is kept while the answer may still come. */
    fun signed(question: String, key: String, send: (String) -> Said, problem: (String?) -> Unit, tell: (Said) -> Unit) {
        if (busy() || gap.tooSoon()) return
        asking = true
        sign(question) { ok, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!ok) {
                problem(why ?: "Not signed. Nothing was sent.")
                return@sign
            }
            problem(null)
            sending = true
            gap.mark()
            val id = InboxIds.of(key)
            scope.launch {
                try {
                    val said = withContext(Dispatchers.IO) { send(id) }
                    if (!said.keepId) InboxIds.forget(key)
                    if (said.keepId) gap.mark()
                    tell(said)
                    // Something was ended: the list is read again.
                    if (said.done) version++
                } finally {
                    sending = false
                }
            }
        }
    }

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text("Sign out other devices", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text("Every other sign-in of your account: computers signed in by this phone's QR code, tablets and Apple sign-ins. This phone stays signed in.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            // Round 8: the network rule's heartbeat ended some (core `Heartbeat` H7): one quiet line.
            PhoneBeat.endedLine?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
            val part = read?.part
            KeptCopy(asOf.takeIf { part != null }, { version++ }) {
                when (part) {
                    null -> Status(StatusKind.WAIT, "Reading your other sign-ins.")
                    is Part.Missing -> if (read?.phoneOnly == true) MissingRead(part.why, { read = null; version++ }, Sessions.PHONE_ONLY, auto = false)
                        else MissingRead(part.why, { read = null; version++ }, sent = answer != null || tabletAnswer != null)
                    is Part.Shown -> {
                        if (part.value.isEmpty()) Notice(StatusKind.OK, Sessions.NONE_OPEN)
                        for (row in part.value) RowCard(R.drawable.ic_computer, row.device.words, Sessions.line(row, now(), zone))
                    }
                }
            }
            trouble?.let { Notice(StatusKind.WARN, it) }
            answer?.let { if (it.done) Notice(StatusKind.OK, it.sentence) else RefusalNotice(it.sentence) }
            when {
                sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
                asOf != null -> Notice(StatusKind.NONE, NEEDS_CONNECTION_END)
                answer?.keepId == true -> MainButton("Try again (the earlier request)", { signed(Sessions.END_QUESTION, END_KEY, server::end, { trouble = it }) { answer = it } })
                // The kill switch is offered also when the list could not be read (no connection, a failure, a damaged
                // answer): only an account that may not, or a signed-out one, has no button.
                read?.phoneOnly != true && (part !is Part.Missing || part.why !in NO_END) -> OutlineButton("End other sessions with your fingerprint", { answer = null; signed(Sessions.END_QUESTION, END_KEY, server::end, { trouble = it }) { answer = it } }, danger = true)
            }
            if (admin) {
                SectionHeader("Allow a tablet again")
                Text("For the admin: a tablet whose key the kill switch blocked. Give the person's user ID and the reason.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                val problem = Sessions.tabletProblem(user, reason)
                tabletTrouble?.let { Notice(StatusKind.WARN, it) }
                tabletAnswer?.let { if (it.done) Notice(StatusKind.OK, it.sentence) else if (it.kept) Notice(StatusKind.WAIT, it.sentence) else RefusalNotice(it.sentence) }
                when {
                    sending -> Unit
                    tabletHeld -> if (tabletAnswer?.kept != true) Notice(StatusKind.WAIT, com.example.erp.core.SignedDecision.noAnswer())
                    asOf != null -> Notice(StatusKind.NONE, NEEDS_CONNECTION_SEND)
                    tabletAnswer?.keepId == true && tabletAnswer?.kept != true -> MainButton("Try again", {
                        val args = Sessions.tabletArgs(user, reason, "") ?: return@MainButton
                        signed(Sessions.tabletQuestion(user, reason), Sessions.tabletKey(user, reason), { id -> server.allowTablet(id, args + ("request_id" to id)) }, { tabletTrouble = it }) { tabletAnswer = it }
                    })
                    else -> {
                        OutlinedTextField(user, { user = it.take(200) }, Modifier.fillMaxWidth(), label = { Text("User ID of the person") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
                        ReasonField(reason, { reason = Presence.limit(it) }, "Reason (5 to 1,000 characters)")
                        if (problem != null && (user.isNotEmpty() || reason.isNotEmpty())) Status(StatusKind.WARN, problem)
                        OutlineButton("Allow the tablet with your fingerprint", {
                            val args = Sessions.tabletArgs(user, reason, "")
                            if (args == null) tabletTrouble = problem
                            else {
                                tabletAnswer = null
                                signed(Sessions.tabletQuestion(user, reason), Sessions.tabletKey(user, reason), { id -> server.allowTablet(id, args + ("request_id" to id)) }, { tabletTrouble = it }) { tabletAnswer = it }
                            }
                        })
                    }
                }
            }
        }
    }
}
