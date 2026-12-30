package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.erp.core.Amendment
import com.example.erp.core.ApprovalDocument
import com.example.erp.core.Approvals
import com.example.erp.core.DocGot
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.Inbox
import com.example.erp.core.OtherApprovals
import com.example.erp.core.OtherDecision
import com.example.erp.core.OtherItem
import com.example.erp.core.OtherOpen
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.RequestProgress
import com.example.erp.core.RequestStatus
import com.example.erp.core.Requests
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.SignedDecision
import com.example.erp.core.ThenStep
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Unread
import com.example.erp.core.WaitingItem
import com.example.erp.core.Why
import java.time.LocalDateTime
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What `approvals` gave, by each item's mark; [complete] false when more pages wait than the app reads. */
class OtherList(val byMark: Map<String, OtherItem>, val complete: Boolean) {
    companion object {
        /** Not read yet (or nothing to read): the rows show what `waiting` says, and no note. */
        val PENDING = OtherList(emptyMap(), complete = true)
    }
}

/** One decision's answer: the Saver's result, and a refusal's `code` and `now` (API.md `approval_decide`). */
class OtherAnswer(val result: SaveResult, val code: String?, val now: Map<*, *>?)

/**
 * The other approvals (P118; rules and path table in core `OtherApprovals`) against the real server: [reader] (GET)
 * for the list, one item and `request_status`; [writer] for `approval_decide`, through the one [Saver] with its trace.
 * Every function blocks: call it off the main thread. Nothing it reads is kept beyond the screen that shows it.
 */
class ServerApprovals(private val reader: Transport, writer: Transport, tracer: Tracer, internal val fetcher: FileFetch? = null) {
    private val refusals = HashMap<String, Map<String, String?>>()

    @Synchronized
    private fun keep(id: String, fields: Map<String, String?>?) {
        if (fields == null) refusals.remove(id) else refusals[id] = fields
    }

    @Synchronized
    private fun take(id: String): Map<String, String?>? = refusals.remove(id)

    // A refusal's `code` and `now` stand beside its sentence (HttpTransport hands them on); kept by the request ID.
    private val saver = Saver(tracer) { method, args, id ->
        writer.call(method, args, id).also { keep(id, (it as? Reply.Answer)?.takeIf { a -> a.status >= 400 }?.fields) }
    }

    private fun get(method: String, args: Map<String, String?>) = reader.call(method, args, UUID.randomUUID().toString())

    /** P1, P2: every page of `approvals` (at most [OtherApprovals.MOST_PAGES]); null when any page cannot be read. */
    fun list(): OtherList? {
        val found = LinkedHashMap<String, OtherItem>()
        var next: String? = null
        repeat(OtherApprovals.MOST_PAGES) {
            val reply = get(OtherApprovals.LIST, OtherApprovals.listArgs(next))
            if (reply !is Reply.Answer || reply.status !in 200..299) return null
            val f = reply.fields
            val page = OtherApprovals.page(mapOf("items" to ServerAttendance.nested(f["items"]), "more" to f["more"], "next" to f["next"])) ?: return null
            for (item in page.items) item.mark?.let { found[it] = item }
            if (!page.more) return OtherList(found, complete = true)
            next = page.next
        }
        return OtherList(found, complete = false)
    }

    /** P21: one item, read live. */
    fun open(doctype: String, name: String): OtherOpen {
        val reply = get(OtherApprovals.ONE, mapOf("doctype" to doctype, "name" to name))
        if (reply is Reply.Unsafe) return OtherOpen.Unreadable(reply.sentence)
        if (reply !is Reply.Answer) return OtherOpen.Unreadable(OtherApprovals.UNREADABLE)
        if (reply.status !in 200..299) return OtherApprovals.refusal(reply.status, reply.fields["code"])
        val map = reply.fields.mapValues { (key, value) -> if (key in NESTED) ServerAttendance.nested(value) else value }
        return OtherApprovals.item(map)?.let { OtherOpen.Shown(it) } ?: OtherOpen.Unreadable(OtherApprovals.UNREADABLE)
    }

    /** P11 to P18: one decision with the request ID [id]. */
    fun decide(id: String, decision: OtherDecision): OtherAnswer {
        val result = saver.save(id, "Decide approval", OtherApprovals.DECIDE, OtherApprovals.args(decision, id))
        val refused = take(id)
        return OtherAnswer(result, refused?.get("code"), ServerAttendance.nested(refused?.get("now")) as? Map<*, *>)
    }

    /** P19, P20: `request_status` of [id], and the first answer of the decision sent with it when the server has one. */
    fun status(id: String): Pair<RequestStatus?, Map<*, *>?> {
        val reply = get(Requests.STATUS, Requests.statusArgs(id))
        val status = Requests.status(reply)
        return status to OtherApprovals.firstAnswer(status, ServerAttendance.nested((reply as? Reply.Answer)?.fields?.get("found")))
    }

    fun firstAnswer(id: String): Map<*, *>? = status(id).second

    /** R11 (core ApprovalDocument D1 to D7): `approval_document`, the whole document read live as the person. */
    fun document(doctype: String, name: String): DocGot {
        val reply = get(ApprovalDocument.READ, ApprovalDocument.args(doctype, name))
        if (reply is Reply.Unsafe) return DocGot.No(reply.sentence)
        if (reply !is Reply.Answer) return DocGot.No(ApprovalDocument.UNREADABLE, unread = Unread(Why.NO_CONNECTION, retry = true))
        if (reply.status in 200..299) {
            return ApprovalDocument.document(reply.fields.mapValues { ServerAttendance.nested(it.value) }, doctype, name)?.let { DocGot.Yes(it) }
                ?: DocGot.No(ApprovalDocument.UNREADABLE)
        }
        if (reply.status == 413) return DocGot.No(ApprovalDocument.TOO_LARGE, again = false)
        // The same refusals as `approval` (P21), in the same words.
        return when (val refused = OtherApprovals.refusal(reply.status, reply.fields["code"])) {
            is OtherOpen.Refused -> DocGot.No(refused.sentence, again = false)
            // A busy or failing server says so itself: "no connection" would be wrong.
            else -> HrRead.why(reply)?.takeIf { Recovery.retries(reply) }?.let { DocGot.No(it.sentence, unread = Unread(it, retry = true)) }
                ?: DocGot.No(ApprovalDocument.UNREADABLE)
        }
    }

    /** D9, D10: `approval_amend` with the request ID [id], signed like a decision; the answer in plain words. */
    fun amend(id: String, amendment: Amendment): Said {
        val result = saver.save(id, "Amend document", ApprovalDocument.AMEND, ApprovalDocument.amendArgs(amendment, id))
        val refused = take(id)
        return ApprovalDocument.said(result, refused?.get("code"), refused?.get("amended"))
    }

    private companion object {
        /** `approval`'s fields that are a list or an object; every other field is read as the text it came as. */
        val NESTED = setOf("actions", "sent_by", "others", "intents", "project_labels")
    }
}

/** A waiting row's second line from `approvals` (the amount first, the title, who, how long); null when it has none there. */
internal fun OtherList?.line(row: WaitingItem, now: LocalDateTime): String? = this?.byMark?.get(row.mark)?.let { OtherApprovals.rowLine(it, now) }

/** b132 (E1): the row's third line from `approvals`: what it is for (P27 to P29) on its own line, then the title, the sender, the wait; null when the item is not in the read list. */
internal fun OtherList?.detailLine(row: WaitingItem, now: LocalDateTime): String? = this?.byMark?.get(row.mark)?.let { d ->
    val about = listOfNotNull(Inbox.short(d.title), d.sentBy?.shown?.let { "From $it" }, d.since?.let { "Waiting ${Format.waiting(it, now)}" }).joinToString(" · ")
    listOfNotNull(OtherApprovals.contextLine(d), about).joinToString("\n")
}

/**
 * b132 (E1): the money at the right of the row's first line, from the typed amount only: the figure (no mark), or the
 * warning mark with "Amount hidden from you" / "Currency not sent"; null when the item is not in the read list or has no amount.
 */
internal fun OtherList?.figure(row: WaitingItem): Pair<String, StatusKind?>? = this?.byMark?.get(row.mark)?.let {
    when {
        OtherApprovals.amountHidden(it) -> "Amount hidden from you" to StatusKind.WARN
        OtherApprovals.currencyMissing(it) -> "Currency not sent" to StatusKind.WARN
        else -> OtherApprovals.amount(it)?.let { a -> a to null }
    }
}

/** Under the list: the other approvals' details could not all be read; each still opens and is read live. */
@Composable
internal fun OtherListNote(rows: List<WaitingItem>, other: OtherList?) {
    if (rows.none(OtherApprovals::opensHere)) return
    when {
        other == null -> Notice(StatusKind.NONE, "The details of payments and other approvals could not be read. Each one still opens.")
        !other.complete -> Notice(StatusKind.INFO, "More approvals wait than the list shows in detail. Each one still opens.")
    }
}

/**
 * One of the other approvals (P118), opened from Inbox: read live, the server's actions as buttons after "I have
 * looked at everything above", each signed with the fingerprint, and every answer in plain words. No "Decide later" (MD, 28 Nov): Back goes back and sends nothing.
 */
@Composable
internal fun ApprovalPage(
    server: ServerApprovals, row: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, now: LocalDateTime,
    sending: Boolean, onSending: (Boolean) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
    /** P24: My attendance, to check in; null where the person has none. P25: signing out. */
    onCheckIn: (() -> Unit)? = null, onSignOut: (() -> Unit)? = null,
    /** PP3 (P183): drawn above the decisions once the document has loaded. */
    above: @Composable () -> Unit = {},
    /** PP3: the `phone_pending` version of this item; each new one (v2, then v3) switches "I have looked" off again. */
    sentVersion: String? = null,
    /** b129: "Remind me later" in the decision bar; null where it is not offered. */
    onRemind: (() -> Unit)? = null,
    /** b129: an action went through (the server's action name and its `intents` word, if any), for "Done today". */
    onDone: (String, String?) -> Unit = { _, _ -> },
) {
    NoErrorPicture() // any kind of document with its amount: a claim, an advance, a salary
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    // P24, P25: the way on after the last refusal.
    var step by remember(row.mark) { mutableStateOf<ThenStep?>(null) }
    // P25: the one question before sign-out, as everywhere it is offered.
    var confirm by remember(row.mark) { mutableStateOf(false) }
    var readCount by remember(row.mark) { mutableIntStateOf(0) }
    var open by remember(row.mark) { mutableStateOf<OtherOpen?>(null) }
    var asking by remember(row.mark) { mutableStateOf(false) }
    val busy = asking || sending
    var trouble by remember(row.mark) { mutableStateOf<String?>(null) }
    var said by remember(row.mark) { mutableStateOf<Pair<OtherDecision, Said>?>(null) }
    // b137: the unknown decision arrived, but its first answer could not be read: the person's "Try again".
    var stuck by remember(row.mark) { mutableStateOf(false) }
    // P18c: an earlier decision of this document whose answer was lost, and that the server never got.
    var resumed by remember(row.mark) { mutableStateOf<String?>(null) }
    // P18c, P24: the way on under that line (Check in, when the earlier decision was refused for no check-in).
    var resumedStep by remember(row.mark) { mutableStateOf<ThenStep?>(null) }
    // A fingerprint answer that comes after the page went sends nothing.
    val shown = remember(row.mark) { AtomicBoolean(true) }
    DisposableEffect(row.mark) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!sending) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(row.mark, readCount) {
        open = null
        resumed = null
        resumedStep = null
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        val got = OfflineReads.within({ OtherOpen.Unreadable(OtherApprovals.UNREADABLE) }) { server.open(row.doctype, row.name) }
        // P18c: decisions on this document whose answer was lost (their request IDs are still kept, whatever version
        // they were made on: a decision that went through changed it): each is asked about with its own ID before any
        // button is offered again.
        val doc = (got as? OtherOpen.Shown)?.item
        val kept = doc?.let { InboxIds.under(OtherApprovals.keyPrefix(it.doctype, it.name)) }.orEmpty()
        // S10 (SD6): a decision the outbox still keeps with its signature sends by itself: said so, no buttons.
        val waiting = withContext(Dispatchers.IO) { kept.firstNotNullOfOrNull { (key, id) -> OtherApprovals.decisionOf(key)?.takeIf { keptDecision(context, id) } } }
        if (doc != null && waiting != null) {
            said = waiting to Said(SignedDecision.KEPT, false, keepId = true, kept = true)
            open = got
            return@LaunchedEffect
        }
        val checks = withContext(Dispatchers.IO) {
            kept.mapNotNull { (key, id) -> OtherApprovals.decisionOf(key)?.let { d -> Triple(key, d, server.status(id)) } }
        }
        val found = OtherApprovals.reopened(checks.map { it.second to it.third })
        if (doc != null && found != null) {
            // What the server never got goes when it is of an older version, or when another one was done.
            for ((key, d, s) in checks) {
                if (s.first?.state == RequestProgress.NOT_RECEIVED && (found.said?.done == true || d.version != doc.version)) InboxIds.forget(key)
            }
            val words = found.said
            if (words == null) {
                // SF2: every refused request ID is spent: the same choice again must be a new request.
                for (d in found.spent) InboxIds.forget(OtherApprovals.key(d))
                // Only Check in is offered here: the other refusals' steps are of that day, not of now. Without My
                // attendance nothing is added: the line above already says what happened then.
                resumedStep = OtherApprovals.next(found.refused).takeIf { it == ThenStep.CHECK_IN }
                resumed = if (found.refused != null || found.decision.version != doc.version) OtherApprovals.resumedAnew(found.decision.action, found.refused)
                else OtherApprovals.resumed(found.decision.action)
            } else {
                if (words.done) {
                    // P320: the intent as it was sent; the document read again no longer offers the action done.
                    val key = OtherApprovals.key(found.decision)
                    val intent = InboxIds.intentOf(key) ?: doc.intents[found.decision.action]
                    InboxIds.forget(key)
                    onDone(found.decision.action, intent)
                    onDecided()
                }
                said = found.decision to words
            }
        }
        open = got
    }
    val item = (open as? OtherOpen.Shown)?.item
    // "I have looked" belongs to one version of one document.
    var seen by remember(row.mark, item?.version, sentVersion) { mutableStateOf(false) }
    // R11: the whole document, inside the app; Back returns here with "I have looked" as it was.
    var whole by remember(row.mark) { mutableStateOf(false) }
    if (whole) return DocumentPage(server, row.doctype, row.name, Approvals.heading(row), sign, onBack = { whole = false })

    /** The answer to [decision], for the page; [intent] (P320): the server's word for its action as it was sent, for "Done today". */
    fun show(decision: OtherDecision, answer: Said, intent: String?) {
        stuck = false
        said = decision to answer
        if (answer.done) onDone(decision.action, intent)
        // P15: read again and asked again. The item read before goes in the same step: no frame offers its buttons, and
        // "I have looked" is off even when the new reading (of the same version) comes before the next frame.
        if (answer.lookAgain) {
            open = null
            readCount++
        }
        if (answer.done || answer.reread) onDecided()
    }

    /** b137: `request_status` said the unknown decision arrived: its first answer read (nothing sent); unreadable: [stuck]. */
    fun arrived(decision: OtherDecision) {
        val id = InboxIds.of(OtherApprovals.key(decision))
        scope.launch {
            val first = withContext(Dispatchers.IO) { server.firstAnswer(id)?.let { OtherApprovals.accepted(decision.action, it) } }
            if (!shown.get()) return@launch
            if (first == null) {
                stuck = true
                return@launch
            }
            val intent = InboxIds.intentOf(OtherApprovals.key(decision)) // read before its ID goes, and the intent with it
            InboxIds.forget(OtherApprovals.key(decision))
            show(decision, first, intent)
        }
    }

    /**
     * [decision] sent under its request ID; [again]: its first answer first. P319: also the page's own resend of a
     * `busy` decision, with no new fingerprint (the same request ID and header, SD5).
     */
    fun send(decision: OtherDecision, again: Boolean) {
        val action = decision.action
        val key = OtherApprovals.key(decision)
        val id = InboxIds.of(key)
        onSending(true)
        scope.launch {
            try {
                val (answer, next) = withContext(Dispatchers.IO) {
                    // A done first answer stands; anything else is the same call again with the same ID (the
                    // server carries it out once, or answers its first answer).
                    (if (again) server.firstAnswer(id)?.let { OtherApprovals.accepted(action, it) }?.let { it to null } else null)
                        ?: server.decide(id, decision).let { OtherApprovals.said(action, it.result, it.code, it.now, now) to OtherApprovals.next(it.code) }
                }
                step = next
                val intent = InboxIds.intentOf(key)
                if (!answer.keepId) InboxIds.forget(key)
                show(decision, answer, intent)
            } finally {
                onSending(false)
            }
        }
    }

    /**
     * [decision] as first sent; [again]: Try again after an answer that may have been done: `request_status` first,
     * then exactly the same request with the same ID.
     */
    fun decide(decision: OtherDecision, again: Boolean) {
        val doc = item ?: return
        // S5: what may not be decided from the app is never sent, on any path; a new decision only as the server offers.
        if (busy || OtherApprovals.blocked(doc) != null || (!again && decision.action !in doc.actions)) return
        val action = decision.action
        trouble = null
        asking = true
        sign(OtherApprovals.question(action, doc)) { signed, why ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            // P320: the intent as first sent; a "Try again" keeps it (the document read since may no longer offer the action).
            if (!again) InboxIds.keepIntent(OtherApprovals.key(decision), doc.intents[action])
            send(decision, again)
        }
    }

    // P26, R11 (MD 13 Dec): the document is read in the app, never on the web.
    val document: @Composable () -> Unit = { OutlineButton("Show the whole document", { whole = true }) }
    val then: @Composable (ThenStep?) -> Unit = { next ->
        when (next) {
            ThenStep.CHECK_IN -> if (onCheckIn != null) MainButton("Check in", onCheckIn) else Notice(StatusKind.INFO, OtherApprovals.CHECK_IN_WHERE)
            ThenStep.SIGN_OUT -> if (onSignOut != null) MainButton("Sign out", { confirm = true })
            null -> Unit
        }
    }
    if (confirm && onSignOut != null) SignOutDialog(onSignOut = { confirm = false; onSignOut() }, onCancel = { confirm = false })
    // b129: the look and the server's actions in the bar at the foot of the page, whenever they are offered.
    val inBar = item != null && (said == null || said?.second?.lookAgain == true) && !sending && OtherApprovals.notHere(item) == null
    val bar: (@Composable ColumnScope.() -> Unit)? = if (!inBar || item == null) null else ({
        DecisionBar(seen, { seen = it }, trouble, onRemind) {
            for (action in item.actions) {
                // b132 (the designer's E4, review of 628e1cdd): a button's look never comes from its words. The server's
                // `intents` (positive / negative) pick the primary and the danger look; without them every action is the
                // same outlined button with the fingerprint.
                val label = "${Inbox.short(action)} with your fingerprint"
                val go = { decide(OtherApprovals.decision(item, action), again = false) }
                when (item.intents[action]) {
                    OtherApprovals.POSITIVE -> MainButton(label, go, Modifier.testTag(ACTION_PRIMARY), icon = R.drawable.ic_fingerprint)
                    OtherApprovals.NEGATIVE -> OutlineButton(label, go, Modifier.testTag(ACTION_DANGER), danger = true, icon = R.drawable.ic_cross_mark)
                    else -> OutlineButton(label, go, Modifier.testTag(ACTION_PLAIN), icon = R.drawable.ic_fingerprint)
                }
            }
        }
    })
    InboxPage(bar) {
        TopBar(onBack = back)
        Text(Approvals.heading(row), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        val answer = said
        if (answer != null && !answer.second.lookAgain) {
            val (decision, words) = answer
            DecisionAnswer(words)
            if (!words.done) then(step)
            // P319 (owner's review): busy and not kept here: the same request again by itself at the app's passes.
            if (words.busy && !words.kept) {
                AutoRecover(!sending) { send(decision, again = false) }
            } else if (words.unknown && !words.kept) {
                // b137 (G5): a result not known is checked by itself; "Try again" only when the server never got it.
                UnknownResult(InboxIds.of(OtherApprovals.key(decision)), sending, { server.status(it).first }, stuck, { arrived(decision) }) { said = null; stuck = false; decide(decision, again = true) }
            } else if (words.keepId && !words.kept) MainButton("Try again", { said = null; decide(decision, again = true) })
            // R15: after a decision (a Cancel too) the document stays one tap away; a cancelled one gets its corrected copy there.
            if (words.web || words.done) document()
            OutlineButton("Back to the list", back)
            return@InboxPage
        }
        when (val got = open) {
            null -> Status(StatusKind.WAIT, "Reading it.")
            is OtherOpen.Unreadable -> {
                // b42: read again by itself; the quiet "Try again" once the tries slowed down.
                AutoRecover(true) { readCount++ }
                Notice(StatusKind.NONE, got.sentence)
                QuietRetry { readCount++ }
            }
            is OtherOpen.Refused -> {
                Notice(StatusKind.INFO, got.sentence)
                then(got.next)
                if (got.document) document()
                OutlineButton("Back to the list", back)
            }
            is OtherOpen.Shown -> Shown(got.item, now, answer?.second?.sentence ?: resumed, { if (answer == null && onCheckIn != null) then(resumedStep) }, sending, document, above)
        }
    }
}

@Composable
private fun Shown(
    item: OtherItem, now: LocalDateTime, changed: String?, next: @Composable () -> Unit, sending: Boolean, document: @Composable () -> Unit, above: @Composable () -> Unit,
) {
    changed?.let { Notice(StatusKind.WARN, it) }
    above()
    next()
    // The amount first and named; the sender's title after it, one short line that cannot pose as the amount.
    // b132 (the designer's E4): the amount in its own block (20 dp corners, 16 dp inside), at 28 sp, in main's words "Amount: X";
    // P320: smaller where that does not fit on one line, down to 18 sp, then on two lines; the number is never broken.
    val amount = OtherApprovals.amount(item)
    if (OtherApprovals.amountHidden(item) || OtherApprovals.currencyMissing(item) || amount != null) {
        Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(Look.Corner), color = Look.Soft, contentColor = Look.Ink, border = BorderStroke(Look.LineWidth, Look.Line)) {
            Column(Modifier.padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                when {
                    OtherApprovals.amountHidden(item) -> Status(StatusKind.INFO, "Amount hidden from you")
                    OtherApprovals.currencyMissing(item) -> Status(StatusKind.INFO, "Currency not sent")
                    else -> Text("Amount: $amount", style = MaterialTheme.typography.headlineMedium.copy(fontSize = 28.sp, lineHeight = 34.sp), color = Look.Ink, autoSize = WholeWords(28, 18))
                }
            }
        }
    }
    Text(Inbox.short(item.title), style = MaterialTheme.typography.titleMedium, color = Look.Ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
    // P27 to P29: what it is for, by the names the server sent; they wrap, and nothing is said where it sent none.
    // One project is said as "Project: <name>" here, beside "Cost centre:" and "Party:"; the list's row has the bare name.
    OtherApprovals.projectLine(item)?.let { Text(if (item.projectCount == 1) "Project: $it" else it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    item.siteLabel?.let { Text("Site: ${Inbox.short(it)}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    Panel {
        item.sentBy?.shown?.let { Text("From $it", style = MaterialTheme.typography.bodyLarge) }
        item.since?.let { Text("Waiting for you since ${Format.inSentence(it, now)}", style = MaterialTheme.typography.bodyLarge) }
        item.state?.let { Text("Now: ${Inbox.short(it)}", style = MaterialTheme.typography.bodyLarge) }
        for (line in OtherApprovals.contextLines(item)) Text(line, style = MaterialTheme.typography.bodyLarge)
        // R12: a document of any other kind says which kind it is, in ERPNext's own word.
        OtherApprovals.kind(item)?.let { Text("Document: $it", style = MaterialTheme.typography.bodyLarge) }
        Text("Reference: ${Inbox.short(item.name)}", style = MaterialTheme.typography.bodyLarge)
        OtherApprovals.othersLine(item)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    }
    val why = OtherApprovals.notHere(item)
    when {
        sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
        why != null -> {
            Notice(StatusKind.INFO, why)
            document()
        }
        // b129: the look and the actions are in the bar at the foot of the page.
        else -> {
            Text("Its lines, taxes and attachments are in the whole document.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            document()
            // P311 (SignedDecision SD16): how this kind behaves without signal, from the server's hours, before the fingerprint.
            Status(StatusKind.INFO, SignedDecision.beforeDeciding(SettingsInUse.windows.hours(OtherApprovals.DECIDE, mapOf("doctype" to item.doctype))))
        }
    }
}
