package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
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
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.erp.core.ApprovedDays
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
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import com.example.erp.core.SignedDecision
import com.example.erp.core.SlowDown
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
    /** P24: this server has cancelled approved days; it sends them in the list only to an app that asks. */
    val cancelledDays: () -> Boolean = { false },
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
        val NESTED = setOf("causes", "entry_details", "capture_details", "follow_up_causes", "action_choices")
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
    // P316: kind and site behind one Filter button (shown with more than 10 rows or more than one site).
    var filtering by remember { mutableStateOf(false) }
    // The sites seen in any reading: chosen one by one, as the server takes them.
    var sites by remember { mutableStateOf<Set<String>>(emptySet()) }
    LaunchedEffect(version, state, kind, site) {
        read = null
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        val now = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.list(Exceptions.filters(state, kind, site, server.cancelledDays())) }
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
                Text(Exceptions.TITLE, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                // One chip row: not done (the server's default, Open and Under review) or done, and the Filter capsule
                // only with more than 10 rows or more than one site (P316 X1). Its chips open below it, not in a sheet.
                val many = ((read as? Part.Shown)?.value?.size ?: 0) > 10 || sites.size > 1
                val filterOpen = filtering || kind != null || site != null
                FlowRow(Modifier.padding(vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (choice in listOf(null, ExceptionState.CLOSED)) ChoiceChip(if (choice == null) Exceptions.NOT_DONE else Exceptions.DONE, choice == state, { state = choice; if (kind !in Exceptions.kinds(choice, server.cancelledDays())) kind = null })
                    if (many && !filterOpen) CapsuleButton(Exceptions.FILTER, { filtering = true })
                }
                if (filterOpen) {
                    Chips(listOf(null) + Exceptions.kinds(state, server.cancelledDays()), kind, { it?.word ?: "All kinds" }) { kind = it }
                    if (sites.size > 1) Chips(listOf(null) + sites.toList(), site, { it ?: "All sites" }) { site = it }
                }
                when (val shown = read) {
                    null -> Status(StatusKind.WAIT, "Reading the attendance problems.")
                    // Beside an open problem (a tablet) its answer may stand at the right: as on its own page.
                    is Part.Missing -> ActionMessage(if (shown.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, if (opened != null && shown.why == Why.SLOW_DOWN) SlowDown.SLOW_DOWN else shown.why.sentence, "Try again", onAct = again)
                    is Part.Shown -> {
                        if (shown.value.isEmpty()) {
                            Column(Modifier.fillMaxWidth().widthIn(max = 460.dp).padding(top = 24.dp), verticalArrangement = Arrangement.spacedBy(8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(StatusKind.OK.mark, style = MaterialTheme.typography.titleMedium.copy(fontSize = 28.sp, lineHeight = 32.sp), color = StatusKind.OK.color())
                                Text(Exceptions.EMPTY, style = MaterialTheme.typography.bodyLarge, color = Look.Ink, textAlign = TextAlign.Center)
                            }
                        }
                        // Plain rows with an inset line between them, as the Inbox's (P316 X1).
                        Column {
                            shown.value.forEachIndexed { index, row ->
                                if (index > 0) HorizontalDivider(Modifier.padding(horizontal = 16.dp), thickness = Look.LineWidth, color = Look.Line)
                                ProblemRow(row, wide && row.name == opened) { if (!ExceptionIds.sending) opened = row.name }
                            }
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
                    Text("A problem you open is shown here.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                }
            }
        }
    } else if (name != null) page(name) else list()
}

/** The kind's own picture at the left of a row (P316 X1). */
private fun kindIcon(kind: ExceptionKind) = when (kind) {
    ExceptionKind.REJECTION -> R.drawable.ic_cross_mark
    ExceptionKind.SUPERVISOR -> R.drawable.ic_fact_check
    ExceptionKind.NO_LOCATION -> R.drawable.ic_location_off
    ExceptionKind.DAY_CANCELLED -> R.drawable.ic_cross_mark
}

/** One problem in the list (P316 X1): a plain row, at least 72 dp, its sentence, site and age, and its state as a pill. */
@Composable
private fun ProblemRow(row: AttendanceException, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 72.dp).background(if (selected) Look.Soft else Color.Transparent)
            .clickable(role = Role.Button, onClick = onClick).padding(horizontal = 16.dp, vertical = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(painterResource(kindIcon(row.kind)), contentDescription = null, modifier = Modifier.padding(top = 2.dp).size(20.dp), tint = Look.Accent)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(Exceptions.title(row), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Text(Exceptions.rowLine(row), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            Pill(toneKind(row.state.tone), row.state.word)
        }
    }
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
    // P316: someone else answered it first (`changed`): said with who and when, once it is read again.
    var answeredElsewhere by remember(name) { mutableStateOf(false) }
    // P316: a note typed for a review the server refused as out of date (`changed`, `exception_closed`): kept on the page
    // as text the person can copy, since the page is read again and its field starts from the server's value.
    var lostNote by remember(name) { mutableStateOf<String?>(null) }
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
        sign("${what.button}: $about." + (what.args["cause"]?.let { " Why: ${Exceptions.causeWord(it)}." } ?: "") + (Exceptions.doneSaid(what.args["action_choice"], what.args["action_taken"])?.let { " What was done: $it." } ?: "") + (what.args["status"]?.let { " $it." } ?: "")) { signed, trouble ->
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
                        answeredElsewhere = false
                        lostNote = null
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
                        answeredElsewhere = code == "changed" && what.method == Exceptions.REVIEW
                        if (what.method == Exceptions.REVIEW && code in setOf("changed", "exception_closed")) lostNote = what.args["action_taken"]?.takeUnless(Exceptions::blank)
                        answer = if (answeredElsewhere) null else StatusKind.BAD to ((if (what.method == Exceptions.RECORD_DAY) Exceptions.dayRefusal(code) else Exceptions.refusal(code)) ?: result.sentence)
                        if (Exceptions.stale(code, what.method)) { onSaved(); version++ }
                    }
                }
              } finally {
                onWay = false
              }
              // Also when the page went before the call began.
            }.invokeOnCompletion { ExceptionIds.sending = false }
        }
    }

    // SD13 (cleanup 3.62 a): the outbox still keeps this exception's signed review: said so, no button.
    val held = heldDecision(setOf(Exceptions.REVIEW, Exceptions.RECORD_DAY), name)
    // P316 (X2): the answer being given, kept by the page so the fixed bar at the foot sends what the question shows.
    val page = (read as? Part.Shown)?.value
    // A page read again starts a fresh answer: keyed on [version] too, since a quick read may never show the page empty in between.
    val draft = remember(name, page?.exception?.revision, version) { page?.let { Draft(it) } }
    Column(Modifier.fillMaxSize().imePadding()) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(Look.Gap)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                if (onBack != null) TopBar(onBack = { if (!(onWay || ExceptionIds.sending)) onBack() }) // b77: not held by an open fingerprint question
                // Opus review 4: once the outbox finished it, the page and the list are read again; nothing said before stays.
                WhenHeldEnds(held, onWay, kept = answer?.second == SignedDecision.KEPT) { answer = null; kept = null; onSaved(); version++ }
                answer?.takeIf { !(held && it.second == SignedDecision.KEPT) }?.let { (kind, words) -> Notice(kind, words) }
                when (val now = read) {
                    null -> Status(StatusKind.WAIT, if (sending) "Sending. Wait for the answer." else "Reading the problem.")
                    // Beside the answer to a signed review "Didn't work." would be taken for the review: the sent words stay.
                    is Part.Missing -> ActionMessage(if (now.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, if ((answer != null || answeredElsewhere) && now.why == Why.SLOW_DOWN) SlowDown.SLOW_DOWN else now.why.sentence, "Try again", onAct = { version++ })
                    is Part.Shown -> {
                        if (answeredElsewhere) Notice(StatusKind.WARN, Exceptions.answeredBy(now.value.exception))
                    lostNote?.let { SelectionContainer { Text("What was done: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) } }
                        PageBody(now.value, draft, kept, busy(), held, photo = { server.photo(it) }, onSend = { send(now.value, it) })
                    }
                }
            }
        }
        if (page != null && draft != null && !busy() && !held && kept == null && Exceptions.mayReview(page.exception)) ReviewBar(page, draft) { send(page, it) }
    }
}

/** The answer on one problem's page, from the problem as read: a new revision (after a review, or read again) starts from the server's values. */
private class Draft(page: ExceptionPage) {
    var cause by mutableStateOf(page.exception.cause?.takeIf { it in page.causes })
    var action by mutableStateOf(page.exception.actionTaken.orEmpty())
    // X19: what was done, tapped; kept only while it is one of the chosen cause's choices.
    var tapped by mutableStateOf<String?>(null)
    var problem by mutableStateOf<String?>(null)
}

/**
 * P316 (X2): the one button, fixed at the foot of the page: "Tap why it happened first" (not a button) until a cause is
 * chosen, then Done, or Save while a follow-up waits, signed with the fingerprint. Its words follow the phone's font
 * size up to [BAR_FONT_SCALE], as the bottom bar's.
 */
@Composable
private fun ReviewBar(page: ExceptionPage, draft: Draft, onSend: (ReviewKept) -> Unit) {
    val x = page.exception
    val picked = Exceptions.choice(page, draft.cause, draft.tapped)
    val review = Exceptions.reviewFor(page, draft.cause, draft.action, picked)
    val density = LocalDensity.current
    val capsule = RoundedCornerShape(Look.Touch / 2)
    Column(Modifier.fillMaxWidth().background(Look.Surface)) {
        HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
        CompositionLocalProvider(LocalDensity provides Density(density.density, minOf(density.fontScale, BAR_FONT_SCALE))) {
            Box(Modifier.navigationBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp)) {
                val cause = draft.cause
                if (cause == null) {
                    Row(
                        Modifier.fillMaxWidth().heightIn(min = Look.Touch).border(Look.LineWidth, Look.Line, capsule).padding(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(Exceptions.CAUSE_NEEDED.removeSuffix("."), style = MaterialTheme.typography.labelLarge, color = Look.Muted, textAlign = TextAlign.Center)
                    }
                } else Button({
                    val args = Exceptions.args(page, review, cause, draft.action, "", picked)
                    if (args == null) draft.problem = Exceptions.problem(page, review, cause, draft.action, picked)
                    // Without a request ID yet: the page gives it one once the fingerprint signed.
                    else onSend(ReviewKept(review.button, review.done, Exceptions.idKey(x, review, cause, draft.action, picked), args - "request_id"))
                }, Modifier.fillMaxWidth().heightIn(min = Look.Touch), shape = capsule) {
                    Icon(painterResource(R.drawable.ic_fingerprint), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(20.dp))
                    Text("${review.button} - with your fingerprint", style = MaterialTheme.typography.labelLarge)
                }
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
private fun PageBody(page: ExceptionPage, draft: Draft?, kept: ReviewKept?, busy: Boolean, held: Boolean, photo: (AttendanceException) -> PhotoRead, onSend: (ReviewKept) -> Unit) {
    val x = page.exception
    // P316 (X2): what happened in one big sentence (20 sp), at most three facts on one card with the photo, the rest one
    // tap away under "More details".
    val title = MaterialTheme.typography.titleMedium
    Text(Exceptions.summary(x), style = title.copy(fontSize = title.fontSize * 20 / 17, lineHeight = title.lineHeight * 27 / 23), color = Look.Ink)
    Status(toneKind(x.state.tone), listOfNotNull(x.state.word, Exceptions.openFor(x)).joinToString(". "))
    // What the server flags as wrong (`ExceptionPage.warnings`) always shows, first; then the site and the rest up to three.
    val plain = listOf("Site: ${x.site}") + page.details.filterNot { it in page.warnings }
    val shown = plain.take(maxOf(0, 3 - page.warnings.size))
    Panel {
        (page.warnings + shown).forEachIndexed { index, line ->
            if (index > 0) HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
            Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        }
        if (page.hasPhoto && Exceptions.photoCall(x) != null) ExceptionPhoto(x, photo)
    }
    if (x.kind == ExceptionKind.DAY_CANCELLED) Status(StatusKind.NONE, if (x.attendanceRecord == null) ApprovedDays.DONE else ApprovedDays.DONE_HALF)
    // An earlier answer, in words.
    x.cause?.let { Text("Why: ${Exceptions.causeWord(it)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    x.actionChoice?.let { Text("What was done (tapped): $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    x.actionTaken?.takeIf { it != x.actionChoice }?.let { Text("What was done: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    val more = plain.drop(shown.size) + listOfNotNull(x.rejectionRemarks?.let { "Remarks when rejected: $it" }, x.correctionReason?.let { (if (x.kind == ExceptionKind.DAY_CANCELLED) "Why the day is cancelled: " else "Reason for the record: ") + it }) + Exceptions.people(x)
    var open by remember(x.name) { mutableStateOf(false) }
    if (more.isNotEmpty() || x.attendanceRecord != null) {
        // Closed at first; its header row opens and closes it, the chevron turned down while open.
        Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), border = BorderStroke(Look.LineWidth, Look.Line), color = Look.Surface, contentColor = Look.Ink) {
            Column {
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 52.dp).clickable(role = Role.Button) { open = !open }.padding(horizontal = 16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(Exceptions.MORE, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = Look.Accent)
                    Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, modifier = Modifier.size(24.dp).rotate(if (open) 90f else 0f), tint = Look.Accent)
                }
                if (open) Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    for (line in more) Text(line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                    if (x.attendanceRecord != null) Status(StatusKind.OK, "HR's attendance record for the day is linked.")
                }
            }
        }
    }
    if (x.kind == ExceptionKind.REJECTION && x.attendanceRecord == null && !page.canRecordDay) Text(Exceptions.LINK_NOT_YET, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    when {
        busy -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
        held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
        // Unanswered: the same request is offered again, nothing else, until it is answered.
        kept != null -> MainButton("Try again", { onSend(kept) })
        Exceptions.mayReview(x) && draft != null -> {
            ReviewPart(page, draft)
            if (page.canRecordDay) RecordDayPart(page, onSend)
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
    // P316 (X2): on its own card, below the question.
    Panel {
        SectionHeader(Exceptions.DAY_QUESTION)
        if (!open) OutlineButton(Exceptions.RECORD_DAY_BUTTON, { open = true })
        else {
            Text("How the day was worked", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((wire, words) in Exceptions.DAY_STATUSES) ChoiceChip(words, wire == status, { status = wire; problem = null })
            }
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
    }
}

/**
 * X7 to X9, X17 (P316): one question, "Why did this happen?", four answers in our words (the server's order) as large
 * cards, and an optional note (needed only for a cause someone must fix). The button is the page's fixed bar ([ReviewBar]).
 */
@Composable
private fun ReviewPart(page: ExceptionPage, draft: Draft) {
    val picked = Exceptions.choice(page, draft.cause, draft.tapped)
    SectionHeader(Exceptions.QUESTION)
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        for (choice in page.causes) CauseCard(Exceptions.causeWord(choice), choice == draft.cause) { draft.cause = choice; draft.problem = null }
    }
    val followUp = Exceptions.followUp(page, draft.cause)
    if (followUp) Notice(StatusKind.INFO, Exceptions.FOLLOW_UP)
    val choices = Exceptions.choices(page, draft.cause)
    if (choices.isNotEmpty()) FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (choice in choices) ChoiceChip(choice, choice == picked, { draft.tapped = if (choice == picked) null else choice; draft.problem = null })
    }
    NoteField(draft.action, { draft.action = Exceptions.limit(it); draft.problem = null }, if (followUp) Exceptions.NOTE_NEEDED else Exceptions.NOTE_OPTIONAL)
    val length = Exceptions.length(draft.action.trim())
    if (length >= Exceptions.COUNT_FROM) Text(String.format(java.util.Locale.ENGLISH, "%,d of 2,000", length), style = MaterialTheme.typography.labelLarge, color = if (length > Exceptions.ACTION_MAX) Look.Bad else Look.Muted)
    if (length > Exceptions.ACTION_MAX) Status(StatusKind.WARN, Exceptions.ACTION_TOO_LONG)
    draft.problem?.let { Notice(StatusKind.WARN, it) }
}

/**
 * One answer to "Why did this happen?" (P316 X2): a card at least 56 dp high with a round mark that is ticked when
 * chosen, a thicker accent edge and the soft fill, so the choice never rests on colour alone. Read out as a radio button.
 */
@Composable
private fun CauseCard(label: String, chosen: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(16.dp)
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).background(if (chosen) Look.Soft else Look.Surface, shape)
            .border(if (chosen) Look.LineWidth + 1.dp else Look.LineWidth, if (chosen) Look.Accent else Look.Line, shape)
            .selectable(chosen, role = Role.RadioButton, onClick = onClick).padding(horizontal = 16.dp, vertical = 10.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier.size(22.dp).then(if (chosen) Modifier.background(Look.Accent, CircleShape) else Modifier.border(2.dp, Look.Muted, CircleShape)),
            contentAlignment = Alignment.Center,
        ) {
            if (chosen) Icon(painterResource(R.drawable.ic_tick), contentDescription = null, modifier = Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onPrimary)
        }
        Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold, color = Look.Ink)
    }
}

/** The note under the question (P316 X2): one line at first, 52 dp, growing to about five lines, 14 dp corners. */
@Composable
private fun NoteField(value: String, onChange: (String) -> Unit, label: String) {
    androidx.compose.material3.OutlinedTextField(
        value, onChange, Modifier.fillMaxWidth().heightIn(min = 52.dp), label = { Text(label) },
        textStyle = MaterialTheme.typography.bodyLarge, minLines = 1, maxLines = 5, shape = RoundedCornerShape(14.dp),
    )
}
