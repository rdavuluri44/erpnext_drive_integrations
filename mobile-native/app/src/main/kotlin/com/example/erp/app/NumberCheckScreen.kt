package com.example.erp.app

import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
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
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import com.example.erp.core.CheckStart
import com.example.erp.core.CheckState
import com.example.erp.core.CheckStatus
import com.example.erp.core.PollSpread
import com.example.erp.core.HrRead
import com.example.erp.core.NumberCheck
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.PendingCheck
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * The mobile number check against the server (P184; rules in core `NumberCheck`): [reader] for the status and the
 * waiting list (GET), [writer] for the start and the in-person confirmation through the one [Saver] with its trace and
 * request ID. [openSms] opens the phone's messaging app with the number and the text filled in (an `ACTION_SENDTO`
 * `smsto:` intent, no SMS permission: the person presses Send there; false when no app takes it). Blocks: off the main
 * thread. Nothing is kept.
 */
class ServerNumberCheck(private val reader: Transport, writer: Transport, tracer: Tracer, val openSms: (to: String, text: String) -> Boolean) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    private fun <T> read(method: String, parse: (Map<String, String?>) -> T?): Part<T> {
        val reply = reader.call(method, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return parse((reply as Reply.Answer).fields)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    fun status(): Part<CheckStatus> = read(NumberCheck.STATUS, NumberCheck::status)

    fun pending(): Part<List<PendingCheck>> = read(NumberCheck.PENDING) { NumberCheck.pending(ServerAttendance.nested(it["items"])) }

    /** A new code under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun start(id: String): Pair<SaveResult, String?> = saver.save(id, "Verify my number", NumberCheck.START, mapOf("request_id" to id)) to codes.take(id)

    fun inPerson(id: String, args: Map<String, String?>): Pair<SaveResult, String?> = saver.save(id, "Number checked in person", NumberCheck.IN_PERSON, args) to codes.take(id)
}

/** A code the server gave this phone: its SMS and the steady clock's reading when the answer came, for the time left. */
internal class LiveCode(val start: CheckStart, val startedAt: Long)

/**
 * In memory only, wiped at sign-out: the request ID of a start not answered for good (a retry is the same request, so
 * no second try is used), the live code (so leaving the screen and coming back keeps the countdown and the message,
 * and asks for no new code), and the request ID of each in-person confirmation not answered for good.
 */
internal object NumberCheckIds {
    private var start: String? = null
    private val ids = HashMap<String, String>()

    /** Compose state: the screen redraws when a code arrives or goes, even when the status read says the same as before. */
    var live by mutableStateOf<LiveCode?>(null)

    @Synchronized
    fun startId(): String = start ?: UUID.randomUUID().toString().also { start = it }

    @Synchronized
    fun startWaiting(): Boolean = start != null

    @Synchronized
    fun startDone() {
        start = null
    }

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    /** N5: the outbox settled the request [id]: the same step done again is a new request. */
    @Synchronized
    fun forgetId(id: String) {
        ids.values.remove(id)
    }

    @Synchronized
    fun isEmpty() = ids.isEmpty() && start == null

    @Synchronized
    fun clear() {
        ids.clear()
        start = null
        live = null
    }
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
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

@Composable
private fun Muted(text: String) = Text(text, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

/**
 * "Verify my number" under More (P184): the state of the check with its fixed sentence, "Verify my number" (a code
 * from the server, then the phone's messaging app with the text ready: the app sends nothing itself), the time the
 * code has left on the phone's steady clock, "Check again"; the refusals in plain words. For a project manager the
 * server's list "Number checks waiting", each confirmed in person with a reason and the fingerprint: shown only when
 * the server lists someone (no role is guessed). The person's own number is never typed or shown: no answer carries it.
 *
 * @param clock the steady clock in milliseconds (never the time of day, which the person can change).
 */
@Composable
fun NumberCheckScreen(server: ServerNumberCheck, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, clock: () -> Long = SystemClock::elapsedRealtime) {
    val scope = rememberCoroutineScope()
    var version by remember { mutableIntStateOf(0) }
    var status by remember { mutableStateOf<Part<CheckStatus>?>(null) }
    var pending by remember { mutableStateOf<Part<List<PendingCheck>>?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var starting by remember { mutableStateOf(false) }
    var opened by remember { mutableStateOf<PendingCheck?>(null) }
    var now by remember { mutableLongStateOf(clock()) }
    LaunchedEffect(version) {
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        status = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.status() }
        // No connection for the status: the list is not tried too, so the page waits one limit, not two.
        pending = if ((status as? Part.Missing)?.why == Why.NO_CONNECTION) Part.Missing(Why.NO_CONNECTION) else OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.pending() }
    }
    // "Check again" and "Try again" read again without clearing what is on screen (the countdown and the message stay).
    val again: () -> Unit = { version++ }
    val shown = (status as? Part.Shown)?.value
    // The server ended the code (matched, ran out, another number): nothing of it is kept on this phone.
    LaunchedEffect(shown?.state) {
        if (shown?.state in setOf(CheckState.MATCHED, CheckState.EXPIRED, CheckState.WRONG_NUMBER)) NumberCheckIds.live = null
    }
    val live = NumberCheckIds.live
    val secondsLeft = live?.let { NumberCheck.secondsLeft(it.start.expiresInS, now - it.startedAt) } ?: 0L
    val codeLives = live != null && secondsLeft > 0
    // While a code waits on this phone and has time left, and only while the app is in front: the countdown each second,
    // and the status read again gently. Over its time, or with the app in the background, nothing is asked.
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(live) {
        if (live == null) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            // b57: each wait is the gap +-20 % (core PollSpread), so phones that started together do not ask together.
            val nextAsk = { PollSpread.of(NumberCheck.POLL_S * 1_000, kotlin.random.Random.nextDouble()) / 1_000 }
            var tick = 0L
            var ask = nextAsk()
            while (NumberCheck.secondsLeft(live.start.expiresInS, clock() - live.startedAt) > 0) {
                now = clock()
                if (++tick >= ask) {
                    tick = 0
                    ask = nextAsk()
                    status = withContext(Dispatchers.IO) { server.status() }
                }
                delay(1_000)
            }
            now = clock()
        }
    }

    fun startCheck() {
        if (starting) return
        starting = true
        trouble = null
        val id = NumberCheckIds.startId()
        scope.launch {
            try {
                val (result, code) = withContext(Dispatchers.IO) { server.start(id) }
                when (result.outcome) {
                    Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                        NumberCheckIds.startDone()
                        val got = NumberCheck.start(result.fields)
                        if (got == null) {
                            // A repeat whose code ended: no text comes back, and a new start is a new code.
                            NumberCheckIds.live = null
                            trouble = CheckState.EXPIRED.sentence
                        } else if (!NumberCheck.usableNumber(got.to)) {
                            // NC7: a damaged `to` never reaches the messaging app.
                            NumberCheckIds.live = null
                            trouble = NumberCheck.BAD_NUMBER
                        } else {
                            NumberCheckIds.live = LiveCode(got, clock())
                            if (!server.openSms(got.to, got.text)) trouble = NumberCheck.NO_MESSAGING
                        }
                        status = withContext(Dispatchers.IO) { server.status() }
                    }
                    // No answer, or still being carried out: "Try again" is the same request under the same ID (no second try used).
                    Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> trouble = result.sentence
                    else -> if (code == "in_progress") trouble = Requests.sentence(code) else {
                        NumberCheckIds.startDone()
                        trouble = NumberCheck.startRefusal(code) ?: result.sentence
                    }
                }
            } finally {
                starting = false
            }
        }
    }

    val row = opened
    if (row != null) {
        InPersonPage(server, row, sign, onBack = { opened = null }, onFresh = { opened = null; pending = null; again() })
        return
    }
    Page(onLeave, "Verify my number") {
        Muted("Your phone sends one text message with a one-time code to the company's number. That proves the mobile number on your record is yours. The app never sends a message by itself; your messaging app does, when you press Send.")
        when (val read = status) {
            null -> Status(StatusKind.WAIT, "Reading your number check.")
            is Part.Missing -> MissingRead(read.why, { status = null; again() }, sent = live != null)

            is Part.Shown -> {
                val state = read.value
                val (tone, sentence) = NumberCheck.sentence(state)
                Panel {
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Pill(toneKind(state.state.tone), state.state.word)
                        NumberCheck.tries(state.triesLeft)?.let { Text(it, style = MaterialTheme.typography.labelMedium, color = Look.Muted) }
                    }
                    Status(toneKind(tone), sentence, report = true)
                    NumberCheck.howWords(state.how)?.let { Muted(it) }
                }
                if (live != null) {
                    Notice(StatusKind.INFO, NumberCheck.SMS_OPENS)
                    Status(StatusKind.WAIT, NumberCheck.leftWords(secondsLeft))
                    if (codeLives) OutlineButton("Open the message again", { if (!server.openSms(live.start.to, live.start.text)) trouble = NumberCheck.NO_MESSAGING })
                }
                trouble?.let { RefusalNotice(it) }
                when {
                    starting -> Status(StatusKind.WAIT, "Getting a code.")
                    // Verified, the manager calls, no try left, or a code still waits with time left (a new start would spend
                    // a try and end the waiting code): no code is asked for.
                    state.verified || state.inPerson || state.triesLeft == 0 || codeLives -> Unit
                    else -> MainButton(if (NumberCheckIds.startWaiting()) "Try again" else "Verify my number", ::startCheck)
                }
                OutlineButton("Check again", again)
            }
        }
        val waiting = (pending as? Part.Shown)?.value.orEmpty()
        if (waiting.isNotEmpty()) {
            SectionHeader("Number checks waiting", count = "${waiting.size}")
            Muted("These people used up their tries. Call the number on record, see that phone ring, then confirm it here.")
            for (person in waiting) {
                RowCard(R.drawable.ic_phone, person.person, person.number?.let { "Number on record: $it" } ?: "No number on record.", onClick = { opened = person })
            }
        }
    }
}

/** A confirmation to send, or sent without an answer for good: exactly these fields go (again) under the request ID of [key]. */
private class Confirmation(val key: String, val args: Map<String, String?>)

/** The project manager's page for one person: the number to call, the reason, "Checked in person" signed with the fingerprint. */
@Composable
private fun InPersonPage(server: ServerNumberCheck, person: PendingCheck, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onFresh: () -> Unit) {
    val scope = rememberCoroutineScope()
    var reason by remember(person.check) { mutableStateOf("") }
    var answer by remember(person.check) { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember(person.check) { mutableStateOf(false) }
    var stale by remember(person.check) { mutableStateOf(false) }
    var asking by remember(person.check) { mutableStateOf(false) }
    var onWay by remember(person.check) { mutableStateOf(false) }
    var kept by remember(person.check) { mutableStateOf<Confirmation?>(null) }
    var sent by remember(person.check) { mutableStateOf(false) }
    // Whether this page is still on screen: a fingerprint answer that comes after it went sends nothing.
    val shown = remember(person.check) { AtomicBoolean(true) }
    DisposableEffect(person.check) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    fun busy() = asking || onWay
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!onWay) (if (sent) onFresh() else onBack()) }
    // SD13, SD22: while the outbox keeps this person's confirmation there is no button; once it is closed, the list is read again.
    val held = heldWhere(setOf(NumberCheck.IN_PERSON)) { it["user"] == person.user }
    WhenHeldEnds(held && !onWay, onFresh) // not while this page sends: the answer is its own

    fun send(what: Confirmation) {
        if (busy()) return
        asking = true
        sign("Number checked in person: ${person.person}. Reason: ${what.args["reason"]}") { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            sent = true
            onWay = true
            // The request ID only now (signed): a reason never sent leaves none behind. A retry finds the same one.
            val id = NumberCheckIds.of(what.key)
            val args = what.args + ("request_id" to id)
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.inPerson(id, args) }
                    // SD6 (S10): kept on the phone with its signature; it sends by itself, so no Try again.
                    if (result.kept) {
                        kept = null
                        done = true
                        answer = StatusKind.WAIT to result.sentence
                    } else when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            NumberCheckIds.forget(what.key)
                            kept = null
                            done = true
                            answer = if (NumberCheck.inPersonDone(result.fields)) StatusKind.OK to NumberCheck.DONE_IN_PERSON else StatusKind.WARN to "It arrived, but the answer did not say the number is verified. Refresh the list."
                        }
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> {
                            kept = what
                            answer = StatusKind.NONE to result.sentence
                        }
                        else -> if (code == "in_progress") {
                            kept = what
                            answer = StatusKind.NONE to (Requests.sentence(code) ?: result.sentence)
                        } else {
                            NumberCheckIds.forget(what.key)
                            kept = null
                            stale = NumberCheck.stale(code)
                            answer = StatusKind.BAD to (NumberCheck.inPersonRefusal(code) ?: result.sentence)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    Page(back, person.person) {
        Text(person.number?.let { "Number on record: $it" } ?: "No number on record. HR adds it.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Muted("Call this number and see that phone ring in the person's hand. Then confirm it here with a reason, for example where you both were.")
        val again = kept
        answer?.let { (kind, words) -> Notice(kind, words) }
        when {
            onWay -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            stale -> MainButton("Refresh the list", back)
            held -> Notice(StatusKind.WAIT, com.example.erp.core.SignedDecision.noAnswer())
            again != null -> {
                Text("Reason: ${again.args["reason"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton("Try again", { send(again) })
            }
            else -> {
                ReasonField(reason, { reason = NumberCheck.limit(it) }, "Reason (${NumberCheck.REASON_MIN} to ${NumberCheck.REASON_MAX} characters)")
                NumberCheck.reasonProblem(reason)?.let { if (reason.isNotEmpty()) Status(StatusKind.WARN, it) }
                MainButton("Checked in person with your fingerprint", {
                    // Without a request ID yet: `send` gives it one once the fingerprint signed.
                    val args = NumberCheck.inPersonArgs(person.user, reason, "")
                    // A problem with a typed reason is already shown under the field; say it once.
                    if (args == null) {
                        if (reason.isEmpty()) answer = StatusKind.WARN to (NumberCheck.reasonProblem(reason) ?: "Nothing to send.")
                    } else send(Confirmation(NumberCheck.inPersonKey(person.user, reason), args))
                }, enabled = !asking)
            }
        }
    }
}
