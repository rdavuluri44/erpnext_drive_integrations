package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import com.example.erp.core.AttendanceException
import com.example.erp.core.ExceptionKind
import com.example.erp.core.ExceptionPage
import com.example.erp.core.ExceptionState
import com.example.erp.core.Exceptions
import com.example.erp.core.HrRead
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Review
import com.example.erp.core.SAVED_BEFORE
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

/**
 * Attendance exceptions against the server (AD3; rules in core `Exceptions`): [reader] for the list and one exception
 * (GET), [writer] for a review through the one [Saver] with its trace and request ID. Blocks: off the main thread.
 * Nothing is kept on the phone.
 */
class ServerExceptions(
    private val reader: Transport, writer: Transport, tracer: Tracer,
    /** X15 (R17): one picture (GET) in memory only, its refusal handed to the third argument ([Account.picture]). */
    private val picture: (String, Map<String, String?>, (Reply.Answer) -> Unit) -> ByteArray? = { _, _, _ -> null },
) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /** X15: the exception's photo, decoded in memory only (never a file), or the sentence why not. */
    fun photo(x: AttendanceException): PhotoRead {
        val (method, args) = Exceptions.photoCall(x) ?: return PhotoRead(null, Exceptions.PHOTO_GONE, null)
        var refusal: Reply.Answer? = null
        val shown = picture(method, args) { refusal = it }?.let(ServerAttendance::decoded)
        val code = refusal?.fields?.get("code")
        return if (shown != null) PhotoRead(shown, null, null) else PhotoRead(null, Exceptions.photoRefusal(refusal?.status, code), code)
    }

    /** X1, X10: the list as the filters ask; why not, when it cannot be read. */
    fun list(filters: Map<String, String?>): Part<List<AttendanceException>> {
        val reply = reader.call(Exceptions.LIST, filters, UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return Exceptions.list(ServerAttendance.nested((reply as Reply.Answer).fields["value"]))?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** X6: one exception; unreadable also when the answer is about another one than [name]. */
    fun page(name: String): Part<ExceptionPage> {
        val reply = reader.call(Exceptions.DETAIL, mapOf("name" to name), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        // Only the three nested parts are read as JSON: a remark that happens to look like a list stays a remark.
        val fields = (reply as Reply.Answer).fields.mapValues { (key, value) -> if (key in NESTED) ServerAttendance.nested(value) else value }
        return Exceptions.page(fields)?.takeIf { it.exception.name == name }?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** One review under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun review(id: String, button: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> {
        ExceptionIds.sending = true
        try {
            return saver.save(id, "$button (attendance exception)", method, args) to codes.take(id)
        } finally {
            ExceptionIds.sending = false
        }
    }

    private companion object {
        val NESTED = setOf("causes", "entry_details", "capture_details")
    }
}

/** The request ID of each review not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object ExceptionIds {
    private val ids = HashMap<String, String>()

    /** A review is on its way (set in the background call itself): no exception offers a review meanwhile. */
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

/** The list row's second line: who (never the supervisor's user ID), where, how long open. */
private fun rowLine(x: AttendanceException) =
    listOfNotNull(x.person.takeIf { x.kind != ExceptionKind.SUPERVISOR }, x.site, Exceptions.openFor(x)).joinToString(", ")

/**
 * Attendance exceptions under More (AD3), for the admin, HR and a project manager: the list with its filters (state and
 * kind as the server takes them, the sites seen), one exception with what the record says, and the review (only with
 * the server's `can_review`), signed with the fingerprint. From 840 dp the list stays at the left (40 %) and the
 * exception at the right (60 %). No screenshot in any build.
 *
 * @param open the exception an Inbox row asked for: opened at once.
 */
@Composable
fun ExceptionsScreen(server: ServerExceptions, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, open: String? = null) = CockpitType {
    KeepOffScreenshots()
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<List<AttendanceException>>?>(null) }
    var opened by remember(open) { mutableStateOf(open) }
    var state by remember { mutableStateOf<ExceptionState?>(null) }
    var kind by remember { mutableStateOf<ExceptionKind?>(null) }
    var site by remember { mutableStateOf<String?>(null) }
    // The sites seen in any reading: chosen one by one, as the server takes them.
    var sites by remember { mutableStateOf<Set<String>>(emptySet()) }
    LaunchedEffect(version, state, kind, site) {
        read = null
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        val now = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.list(Exceptions.filters(state, kind, site)) }
        (now as? Part.Shown)?.value?.map { it.site }?.let { seen -> if (!sites.containsAll(seen)) sites = (sites + seen).toSortedSet() }
        read = now
    }
    val again: () -> Unit = { version++ }
    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    // Read when Back is pressed, not when the screen was drawn: a review set on its way a moment ago keeps the page.
    BackHandler { if (!ExceptionIds.sending) { if (opened != null && !wide) { opened = null; again() } else onLeave() } }
    val list = @Composable {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(if (wide) 20.dp else Look.Gap)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                TopBar(onBack = { if (!ExceptionIds.sending) onLeave() })
                Text("Attendance exceptions", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                Chips(listOf(null) + ExceptionState.entries, state, { it?.word ?: "Not closed" }) { state = it }
                Chips(listOf(null) + ExceptionKind.entries, kind, { it?.word ?: "All kinds" }) { kind = it }
                if (sites.size > 1) Chips(listOf(null) + sites.toList(), site, { it ?: "All sites" }) { site = it }
                when (val shown = read) {
                    null -> Status(StatusKind.WAIT, "Reading the exceptions.")
                    is Part.Missing -> ActionMessage(if (shown.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, shown.why.sentence, "Try again", onAct = again)
                    is Part.Shown -> {
                        if (shown.value.isEmpty()) Notice(StatusKind.OK, "No exceptions here.")
                        for (row in shown.value) {
                            RowCard(
                                R.drawable.ic_fact_check, row.kind.word, rowLine(row), pill = toneKind(row.state.tone) to row.state.word,
                                selected = wide && row.name == opened, chevron = true, minHeight = 84.dp,
                                onClick = { if (!ExceptionIds.sending) opened = row.name },
                            )
                        }
                        ReadAgain(null, again)
                    }
                }
            }
        }
    }
    val name = opened
    val page = @Composable { n: String -> ExceptionPageView(server, n, sign, onBack = if (wide) null else ({ opened = null; again() }), onSaved = again) }
    if (wide) {
        Row(Modifier.fillMaxSize()) {
            Box(Modifier.weight(0.4f).fillMaxHeight()) { list() }
            VerticalDivider(color = Look.Line, thickness = Look.LineWidth)
            Box(Modifier.weight(0.6f).fillMaxHeight(), contentAlignment = if (name == null) Alignment.Center else Alignment.TopStart) {
                if (name != null) page(name)
                else Panel(Modifier.widthIn(max = 420.dp).padding(20.dp)) {
                    IconTile(R.drawable.ic_fact_check)
                    Text("An exception you open is shown here.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                }
            }
        }
    } else if (name != null) page(name) else list()
}

/** One group of filter chips; they wrap to the next line when they do not fit. */
@Composable
private fun <T> Chips(choices: List<T?>, chosen: T?, word: (T?) -> String, onChoose: (T?) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (choice in choices) ChoiceChip(word(choice), choice == chosen, { onChoose(choice) })
    }
}

/** A review to send, or sent without an answer for good: exactly these fields go (again) under the request ID of [key]. */
private class ReviewKept(val button: String, val done: String, val key: String, val args: Map<String, String?>, val method: String = Exceptions.REVIEW)

/**
 * One exception (X4 to X9): what it is about, the record in words, an earlier review, and, only with the server's
 * `can_review`, the cause, what was done and the two ways to save, each signed with the fingerprint. [onBack] null: the
 * list stays beside it (a tablet). [onSaved]: the list behind is out of date.
 */
@Composable
private fun ExceptionPageView(server: ServerExceptions, name: String, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: (() -> Unit)?, onSaved: () -> Unit) {
    val scope = rememberCoroutineScope()
    var version by remember(name) { mutableIntStateOf(0) }
    var read by remember(name) { mutableStateOf<Part<ExceptionPage>?>(null) }
    LaunchedEffect(name, version) {
        read = null
        read = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.page(name) }
    }
    // A review this page did not send ended (it was sent before the page was opened again): what is shown is from
    // before it landed, so it is read again.
    val sending = ExceptionIds.sending
    var own by remember(name) { mutableStateOf(false) }
    var saw by remember(name) { mutableStateOf(sending) }
    LaunchedEffect(sending) {
        if (sending) saw = true
        else {
            if (saw && !own) version++
            saw = false
            own = false
        }
    }
    var answer by remember(name) { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var kept by remember(name) { mutableStateOf<ReviewKept?>(null) }
    var asking by remember(name) { mutableStateOf(false) }
    // Signed and on its way, from the fingerprint's answer until the server's: no second send and Back waits, also in
    // the moment before the call itself sets [ExceptionIds.sending].
    var onWay by remember(name) { mutableStateOf(false) }
    val shown = remember(name) { AtomicBoolean(true) }
    DisposableEffect(name) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    fun busy() = asking || onWay || ExceptionIds.sending

    fun send(page: ExceptionPage, what: ReviewKept) {
        if (busy()) return
        asking = true
        val x = page.exception
        val about = listOfNotNull(x.kind.word, x.person.takeIf { x.kind != ExceptionKind.SUPERVISOR }, x.site).joinToString(", ")
        sign("${what.button}: $about." + (what.args["cause"]?.let { " Cause: $it." } ?: "") + (what.args["status"]?.let { " $it." } ?: "")) { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            // The request ID only now (signed): a retry finds the same one.
            val id = ExceptionIds.of(what.key)
            val args = what.args + ("request_id" to id)
            own = true
            onWay = true
            // Said to the whole screen at once (the list's taps and the phone's Back), not only once the call starts.
            ExceptionIds.sending = true
            scope.launch {
              try {
                val (result, code) = withContext(Dispatchers.IO) { server.review(id, what.button, what.method, args) }
                when {
                    result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> {
                        ExceptionIds.forget(what.key)
                        kept = null
                        answer = StatusKind.OK to (if (Requests.repeated(result.fields)) SAVED_BEFORE else what.done)
                        onSaved()
                        version++
                    }
                    // SD6 (S10): kept on the phone with its signature; it sends by itself, so no Try again.
                    result.kept -> {
                        kept = null
                        answer = StatusKind.WAIT to result.sentence
                    }
                    // No answer, or still being carried out (409): "Try again" sends exactly this again, under the same ID.
                    result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED || code == "in_progress" -> {
                        kept = what
                        answer = StatusKind.NONE to (Requests.sentence(code) ?: result.sentence)
                    }
                    else -> {
                        ExceptionIds.forget(what.key)
                        kept = null
                        answer = StatusKind.BAD to ((if (what.method == Exceptions.RECORD_DAY) Exceptions.dayRefusal(code) else Exceptions.refusal(code)) ?: result.sentence)
                        if (Exceptions.stale(code)) { onSaved(); version++ }
                    }
                }
              } finally {
                onWay = false
                ExceptionIds.sending = false
              }
            }
        }
    }

    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (onBack != null) TopBar(onBack = { if (!(onWay || ExceptionIds.sending)) onBack() }) // b77: not held by an open fingerprint question
            // SD13 (cleanup 3.62 a): the outbox still keeps this exception's signed review: said so, no button.
            val held = heldDecision(setOf(Exceptions.REVIEW, Exceptions.RECORD_DAY), name)
            // Opus review 4: once the outbox finished it, the page and the list are read again; nothing said before stays.
            WhenHeldEnds(held) { answer = null; kept = null; onSaved(); version++ }
            answer?.takeIf { !(held && it.second == SignedDecision.KEPT) }?.let { (kind, words) -> Notice(kind, words) }
            when (val now = read) {
                null -> Status(StatusKind.WAIT, if (sending) "Sending. Wait for the answer." else "Reading the exception.")
                is Part.Missing -> ActionMessage(if (now.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, now.why.sentence, "Try again", onAct = { version++ })
                is Part.Shown -> PageBody(now.value, kept, busy(), held, photo = { server.photo(it) }, onSend = { send(now.value, it) })
            }
        }
    }
}

/** X15 (R17): the rejected entry's or face capture's photo on request, in memory only and for this page only. */
@Composable
private fun ExceptionPhoto(x: AttendanceException, read: (AttendanceException) -> PhotoRead) {
    val scope = rememberCoroutineScope()
    var image by remember(x.name) { mutableStateOf<ImageBitmap?>(null) }
    var said by remember(x.name) { mutableStateOf<String?>(null) }
    var opening by remember(x.name) { mutableStateOf(false) }
    DisposableEffect(x.name) { onDispose { image = null } }
    val shown = image
    if (shown != null) Image(shown, contentDescription = "The photo of this day", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
    else {
        said?.let { Notice(StatusKind.NONE, it) }
        if (opening) Status(StatusKind.WAIT, "Opening the photo.")
        else OutlineButton(Exceptions.SEE_PHOTO, {
            opening = true
            said = null
            scope.launch {
                try {
                    val got = withContext(Dispatchers.IO) { read(x) }
                    image = got.image
                    said = got.sentence
                } finally {
                    opening = false
                }
            }
        })
    }
}

@Composable
private fun PageBody(page: ExceptionPage, kept: ReviewKept?, busy: Boolean, held: Boolean, photo: (AttendanceException) -> PhotoRead, onSend: (ReviewKept) -> Unit) {
    val x = page.exception
    Text(x.kind.word, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text(Exceptions.summary(x), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    Text("Site: ${x.site}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    Status(toneKind(x.state.tone), listOfNotNull(x.state.word, Exceptions.openFor(x)).joinToString(". "))
    for (line in listOfNotNull(x.rejectionRemarks?.let { "Remarks when rejected: $it" }) + page.details) {
        Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    }
    if (page.hasPhoto && Exceptions.photoCall(x) != null) ExceptionPhoto(x, photo)
    // An earlier review, in words.
    x.cause?.let { Text("Cause: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    x.actionTaken?.let { Text("What was done: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    if (x.attendanceRecord != null) Status(StatusKind.OK, "HR's attendance record for the day is linked.")
    x.correctionReason?.let { Text("Reason for the record: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    for (line in Exceptions.people(x)) Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    if (x.kind == ExceptionKind.REJECTION && x.attendanceRecord == null && !page.canRecordDay) Text(Exceptions.LINK_NOT_YET, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    when {
        busy -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
        held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
        // Unanswered: the same request is offered again, nothing else, until it is answered.
        kept != null -> MainButton("Try again", { onSend(kept) })
        Exceptions.mayReview(x) -> {
            if (page.canRecordDay) RecordDayPart(page, onSend)
            ReviewPart(page, onSend)
        }
        page.canRecordDay -> RecordDayPart(page, onSend)
        x.state != ExceptionState.CLOSED -> Text("You cannot review this one.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
    }
}

/** X16 (R18): HR records the worked day: Present or Half day, a reason, one fingerprint. */
@Composable
private fun RecordDayPart(page: ExceptionPage, onSend: (ReviewKept) -> Unit) {
    val x = page.exception
    var open by remember(x.name, x.revision) { mutableStateOf(false) }
    var status by remember(x.name, x.revision) { mutableStateOf<String?>(null) }
    var reason by remember(x.name, x.revision) { mutableStateOf("") }
    var problem by remember(x.name, x.revision) { mutableStateOf<String?>(null) }
    SectionHeader("Worked day")
    if (!open) {
        OutlineButton(Exceptions.RECORD_DAY_BUTTON, { open = true })
        return
    }
    Text("How the day was worked", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    for ((wire, words) in Exceptions.DAY_STATUSES) Choice(words, wire == status, { status = wire; problem = null })
    ReasonField(reason, { reason = Exceptions.limit(it); problem = null }, "Why the day is recorded (up to 500 characters)")
    problem?.let { Notice(StatusKind.WARN, it) }
    MainButton("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint", {
        val chosen = status
        val args = chosen?.let { Exceptions.dayArgs(page, it, reason, "") }
        if (chosen == null || args == null) {
            problem = if (chosen == null) Exceptions.refusal("status_unknown") else Exceptions.dayProblem(reason)
        } else {
            onSend(ReviewKept(Exceptions.RECORD_DAY_BUTTON, Exceptions.DAY_RECORDED, Exceptions.dayKey(x, chosen, reason), args - "request_id", Exceptions.RECORD_DAY))
        }
    })
    OutlineButton("Do not record it", { open = false })
}

/** X7 to X9: the cause (server order), what was done (counted), "Save, keep open" and "Close it" (asked once more: final). */
@Composable
private fun ReviewPart(page: ExceptionPage, onSend: (ReviewKept) -> Unit) {
    val x = page.exception
    // From the exception as read: a new revision (after a review, or read again) starts from the server's values.
    var cause by remember(x.name, x.revision) { mutableStateOf(x.cause?.takeIf { it in page.causes }) }
    var action by remember(x.name, x.revision) { mutableStateOf(x.actionTaken.orEmpty()) }
    var confirming by remember(x.name, x.revision) { mutableStateOf(false) }
    var problem by remember(x.name, x.revision) { mutableStateOf<String?>(null) }
    fun go(review: Review) {
        val args = Exceptions.args(page, review, cause, action, "")
        if (args == null) {
            problem = Exceptions.problem(page, review, cause, action)
            confirming = false
            return
        }
        problem = null
        confirming = false
        // Without a request ID yet: the page gives it one once the fingerprint signed.
        onSend(ReviewKept(review.button, review.done, Exceptions.idKey(x, review, cause, action), args - "request_id"))
    }
    SectionHeader("Review")
    Text("Cause", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    for (choice in page.causes) Choice(choice, choice == cause, { cause = choice; problem = null })
    ReasonField(action, { action = Exceptions.limit(it); problem = null }, "What was done (up to 2,000 characters)")
    val length = Exceptions.length(action.trim())
    Text(String.format(java.util.Locale.ENGLISH, "%,d of 2,000", length), style = MaterialTheme.typography.bodyMedium, color = if (length > Exceptions.ACTION_MAX) Look.Bad else Look.Muted)
    if (length > Exceptions.ACTION_MAX) Status(StatusKind.WARN, Exceptions.ACTION_TOO_LONG)
    problem?.let { Notice(StatusKind.WARN, it) }
    if (confirming) {
        Notice(StatusKind.WARN, Exceptions.CLOSE_FINAL)
        MainButton("Close it with your fingerprint", { go(Review.CLOSE) })
        OutlineButton("Do not close", { confirming = false })
    } else {
        MainButton("${Review.KEEP_OPEN.button} with your fingerprint", { go(Review.KEEP_OPEN) })
        OutlineButton(Review.CLOSE.button, {
            problem = Exceptions.problem(page, Review.CLOSE, cause, action)
            confirming = problem == null
        })
    }
}
