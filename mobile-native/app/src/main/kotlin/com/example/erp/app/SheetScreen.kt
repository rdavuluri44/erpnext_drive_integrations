package com.example.erp.app

import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import com.example.erp.core.Approvals
import com.example.erp.core.Format
import com.example.erp.core.Inbox
import com.example.erp.core.Outcome
import com.example.erp.core.Recovery
import com.example.erp.core.Said
import com.example.erp.core.SheetReview
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamSite
import com.example.erp.core.Verdict
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What came back for the whole sheet: per entry, or one sentence for the whole call. */
private class SheetAnswer(val results: List<SheetReview.Result>?, val said: Said?)

/**
 * What the person chose on the open sheet, held by Inbox and not by the page, which goes off the screen while one
 * worker's own page is open: the site, and each rejected entry with the revision it was rejected on (S18). A new one per
 * opening of the sheet; in memory only.
 */
internal class SheetHeld {
    var sites by mutableStateOf<List<TeamSite>?>(null)
    var site by mutableStateOf<TeamSite?>(null)
    val rejected = mutableStateMapOf<String, Int>()

    /** S20: the worker's name of each Reject last seen in the list and not sent since: gone from it, that is said. */
    val waiting = mutableStateMapOf<String, String>()

    /** S20: sent in a step and not clearly answered yet: gone from the list, it may be this person's own work. */
    private val unanswered = mutableSetOf<String>()

    /** S21: decided, or perhaps, on the own page while this sheet is open: never approved in the step. */
    private val alone = mutableSetOf<String>()

    fun reject(row: SheetReview.Row) {
        rejected[row.name] = row.revision ?: return
        waiting[row.name] = row.page.employeeName
        unanswered.remove(row.name)
    }

    /** The Reject goes (done, or undone): back to no choice, or to "decided alone" for one decided on the own page. */
    fun drop(name: String) {
        if (name in alone) rejected[name] = SheetReview.ON_OWN_PAGE else rejected.remove(name)
        waiting.remove(name)
        unanswered.remove(name)
    }

    /** The step goes out with [names]; before the send, so a page that leaves meanwhile names none of them later. */
    fun sending(names: Collection<String>) {
        unanswered += names
        names.forEach(waiting::remove)
    }

    /** The server clearly answered for [names]. */
    fun answered(names: Collection<String>) {
        unanswered -= names.toSet()
    }

    /**
     * S20, S21: decided on the own page (done, kept on the phone, or perhaps done), rejected in the sheet before or not:
     * gone from the list later, that is the person's own work. Still in it, a row without a warning would be approved by
     * the step, perhaps against the decision made there: it is decided alone again, or rejected again.
     */
    fun onOwnPage(name: String) {
        alone += name
        rejected[name] = SheetReview.ON_OWN_PAGE
        waiting.remove(name)
    }

    /** A new reading (never an old one shown again): a Reject still in the list is waited for (again), not one decided on the own page. */
    fun seen(rows: List<SheetReview.Row>) {
        for (r in rows) if (r.name !in unanswered && (rejected[r.name] ?: SheetReview.ON_OWN_PAGE) != SheetReview.ON_OWN_PAGE) waiting[r.name] = r.page.employeeName
    }

    /** Another site: nothing chosen there yet. A decision made on an own page stays known when this site is opened again (S21). */
    fun choose(next: TeamSite?) {
        rejected.clear()
        for (name in alone) rejected[name] = SheetReview.ON_OWN_PAGE
        waiting.clear()
        unanswered.clear()
        site = next
    }
}

/** The signed decisions on one attendance entry, made on its own page. */
internal val ENTRY_DECISIONS = setOf(Approvals.VERIFY, Approvals.REVIEW, Approvals.HR_CONFIRM)

private typealias PhotoLoad = (String, (ImageBitmap?) -> Unit) -> Unit

/**
 * b72, P315: a whole site's attendance decided in one signed step (core `SheetReview`). Read live, never from a kept
 * copy. Without signal the signed step is kept and sent by itself only within `decision_windows.signal_seconds` of the
 * fingerprint (120 by default, SD22); after that the app only asks what became of it and says so. Workers without a warning are approved
 * unless rejected in their row; a warned one may be rejected in its row and is approved only on its own page (P332), opened through [onOne] like the others the server takes one at a time.
 * The button waits, with its reason in words, until the list was seen to its end (owner, 20 Dec 2026). The fingerprint
 * question names the site, both counts and the rejected workers.
 */
@Composable
internal fun SheetPage(
    server: ServerInbox, held: SheetHeld, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
    /** Opens one entry (by its name) on the single review page, with all its warnings. */
    onOne: (String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val sites = held.sites
    val site = held.site
    var sitesCount by remember { mutableIntStateOf(0) }
    var readCount by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<SheetReview.Read?>(null) }
    var loaded by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var answer by remember { mutableStateOf<SheetAnswer?>(null) }
    // QC4: the sheet read again by itself after an answer, with the site it is of; null while not read or when that
    // reading failed. A reading of another site is never shown (review of 1e3313e56): it is kept with its site.
    var fresh by remember { mutableStateOf<Pair<String, SheetReview.Read>?>(null) }
    var freshJob by remember { mutableStateOf<Job?>(null) }
    var lastSent by remember { mutableStateOf<List<Pair<SheetReview.Row, Verdict>>>(emptyList()) }
    // P319: the step last sent, for its `request_status` and the page's own resend of a `busy` one.
    var sent by remember { mutableStateOf<SentDecision?>(null) }
    val shown = remember { AtomicBoolean(true) }
    // One step at a time: a second tap that lands before the state above is drawn signs and sends nothing.
    val tapped = remember { AtomicBoolean(false) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    val busy = asking || sending
    // b77: Back waits only while the decision is on its way; a fingerprint question that never answers never holds the page.
    val back = { if (!sending) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(sitesCount) {
        if (held.sites != null) return@LaunchedEffect // back from a worker's own page
        val mine = withContext(Dispatchers.IO) { server.sites() }.filter { it.approver }
        held.sites = mine
        if (mine.size == 1) held.choose(mine.first())
    }
    LaunchedEffect(site, readCount) {
        val chosen = site ?: return@LaunchedEffect
        loaded = false
        // S18: a reading never clears a choice.
        read = withContext(Dispatchers.IO) { server.sheet(chosen.name) }.also { held.seen(it.rows.orEmpty()) }
        loaded = true
    }
    // S21 (SD13): the entries whose decision, made on their own page, the phone still keeps to send.
    val kept = heldEntries(ENTRY_DECISIONS)
    // Marked with the very drawing that shows them as kept, also before the list was read: when the phone then stops
    // keeping one (sent, or refused for good), no drawing has it as "Will be approved". So too the Rejects of a kept step.
    val keptRejects = heldRejects()
    SideEffect { (kept + keptRejects).forEach(held::onOwnPage) }
    // SD13, SD22: this site's step itself is still kept: nothing more is decided here until it went; then the list is read
    // again. Not while this page sends one (a busy one again): the answer is its own.
    val stepKept = site != null && heldWhere(setOf(SheetReview.METHOD)) { it["site"] == site.name }
    key(site?.name) { WhenHeldEnds(stepKept, sending, kept = answer?.said?.kept == true) { answer = null; readCount++ } }
    val photoScope = rememberCoroutineScope()
    val load: PhotoLoad = { name, done -> photoScope.launch { done(withContext(Dispatchers.IO) { server.photo(name) }) } }

    /** S5 to S7, S18 to S20: a line per entry of the step [decided], read from the server's [answered] results. */
    fun perEntry(decided: List<Pair<SheetReview.Row, Verdict>>, answered: Any?): SheetAnswer {
        val before = read?.rows.orEmpty()
        // Every entry sent has a line: one the answer does not tell about says the app cannot tell.
        val each = SheetReview.results(answered, decided.map { it.first.name to it.second })
        // S18: a Reject goes once the server did it; one it did not do stays chosen for the next reading.
        for (r in each) if (r.done) held.drop(r.name)
        held.answered(each.filter { it.told }.map { it.name })
        // S20: who was gone was said above the button; said once.
        for (name in SheetReview.gone(before, held.waiting).keys) held.drop(name)
        // S19: the workers left for their own page are said too.
        return SheetAnswer(each + SheetReview.leftAlone(before.filterNot { it.name in kept }, each.map { it.name }, held.sites.orEmpty(), held.rejected), null)
    }

    fun tell(chosen: TeamSite, got: SheetAnswer) {
        fresh = null
        answer = got
        // QC4: one reading by itself; if it fails, the old list stays and "Read the sheet again" reads.
        if (got.results != null) freshJob = scope.launch {
            val again = withContext(Dispatchers.IO) { server.sheet(chosen.name) }
            if (again.rows != null && held.site?.name == chosen.name) fresh = chosen.name to again
        }
    }

    /** The step [decided] sent under [id]: the first send, and the page's own resend of a `busy` one (SD5: the same request). */
    fun deliver(chosen: TeamSite, decided: List<Pair<SheetReview.Row, Verdict>>, key: String, id: String) {
        sending = true
        val names = decided.map { it.first.name }
        held.sending(names)
        scope.launch {
            try {
                val (result, code) = withContext(Dispatchers.IO) { server.reviewMany(id, SheetReview.args(decided, id, chosen.name)) }
                val got = if (result.outcome == Outcome.SAVED) {
                    perEntry(decided, ServerAttendance.nested(result.fields["results"]))
                } else {
                    SheetAnswer(null, SheetReview.whole(result, code, decided.all { it.second == Verdict.REJECT }))
                }
                // A kept step is the outbox's, with its ID: signed again after that one ended, it is a new request.
                if (got.said?.keepId != true || got.said.kept) InboxIds.forget(key)
                // S20: only a whole step that clearly decided nothing leaves its Rejects waiting as before.
                if (got.said != null && !perhapsDone(got.said, result, code)) {
                    held.answered(names)
                    held.seen(decided.map { it.first })
                }
                tell(chosen, got)
                // Something may have changed (done, or not told): the list is read again.
                if (got.results?.any { it.done || !it.told } == true || got.said?.reread == true) onDecided()
            } finally {
                sending = false
                tapped.set(false)
            }
        }
    }

    /** S17 (P319): the lost step had arrived: its first answer, a line per entry (nothing is sent); one that cannot be read says only that it arrived. */
    fun arrived(chosen: TeamSite, decided: List<Pair<SheetReview.Row, Verdict>>, id: String) {
        scope.launch {
            val first = withContext(Dispatchers.IO) { server.sheetAnswer(id) }
            if (!shown.get()) return@launch
            // Another site was chosen meanwhile: never shown under that one, and its choices stay untouched.
            if (held.site?.name == chosen.name) tell(chosen, first?.let { perEntry(decided, it) } ?: SheetAnswer(null, Approvals.HAS_ARRIVED))
            onDecided()
        }
    }

    fun send(chosen: TeamSite, decided: List<Pair<SheetReview.Row, Verdict>>) {
        if (busy || decided.isEmpty() || !tapped.compareAndSet(false, true)) return
        trouble = null
        asking = true
        val approve = decided.count { it.second == Verdict.APPROVE }
        val rejected = decided.filter { it.second == Verdict.REJECT }.map { it.first.page.employeeName }
        // b77: one answer per question. In the app MainActivity.sign (askOnce) never throws and answers once; this copy
        // only guards a page given another sign (the tests' fakes): a throw frees the page, a later answer sends nothing.
        val answered = AtomicBoolean(false)
        try {
            sign(SheetReview.question(chosen.label, approve, rejected)) { signed, why ->
                if (!answered.compareAndSet(false, true)) return@sign
                if (!shown.get()) return@sign
                asking = false
                if (!signed) {
                    tapped.set(false)
                    trouble = why ?: SheetReview.CHOICES_KEPT
                    return@sign
                }
                val key = SheetReview.idKey(chosen.name, decided)
                val id = InboxIds.of(key)
                lastSent = decided
                sent = SentDecision(key, id) { deliver(chosen, decided, key, id) }
                deliver(chosen, decided, key, id)
            }
        } catch (e: RuntimeException) {
            // Already answered: the trouble came from handling the answer, not from the question.
            if (!answered.compareAndSet(false, true)) throw e
            asking = false
            tapped.set(false)
            trouble = FINGERPRINT_NOT_OPENED
        }
    }

    val otherSite = { freshJob?.cancel(); fresh = null; held.choose(null); read = null; loaded = false; trouble = null }
    BoxWithConstraints(Modifier.fillMaxSize()) { Column(Modifier.fillMaxSize().padding(Look.Gap)) {
        // Tablets from 840 dp use the full width for the 40 / 60 split; phones keep the reading width.
        val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
        // Large text or a low screen: the headline and the bar go with the list, or they would leave it no room.
        val short = this@BoxWithConstraints.maxHeight / LocalDensity.current.fontScale.coerceAtLeast(1f) < SHORT_ROOM
        val headline = @Composable { Text("Approve a site's attendance", style = MaterialTheme.typography.headlineMedium, color = Look.Ink) }
        Column((if (wide) Modifier.fillMaxWidth() else Modifier.widthIn(max = 640.dp)).weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            if (!short) headline()
            val chosen = site
            val list = sites.orEmpty()
            val got = answer
            val rows = read?.rows
            if (got == null && chosen != null && loaded && rows != null && (!stepKept || sending)) {
                Sheet(chosen, rows, list, held, kept, sending, trouble, load, { if (!busy) onOne(it) }, { send(chosen, it) }, otherSite.takeIf { list.size > 1 && !busy }, headline.takeIf { short })
                return@Column
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (short) headline()
                when {
                    // SD21: the server takes a whole step only within its first minutes: said so, also right after sending it.
                    stepKept && !sending -> {
                        Notice(StatusKind.WAIT, SignedDecision.noAnswer())
                        if (got != null) OutlineButton("Back to the Inbox", back) // right after sending, as the other pages
                    }
                    got != null -> Answer(
                        // The rows as sent too: a step kept meanwhile has read the list again, without those it decided.
                        got, lastSent.map { it.first } + read?.rows.orEmpty(), chosen, list, sending, onOne,
                        notSettled = { said ->
                            NotSettled(said, sent, sending, server::status, arrived = { sent?.let { s -> if (chosen != null) arrived(chosen, lastSent, s.id) } }) {
                                answer = null
                                if (chosen != null) send(chosen, lastSent)
                            }
                        },
                        readAgain = {
                            answer = null
                            val kept = fresh?.takeIf { it.first == chosen?.name }?.second
                            fresh = null
                            if (kept != null) { held.seen(kept.rows.orEmpty()); read = kept } else readCount++
                        },
                        next = { s -> freshJob?.cancel(); answer = null; fresh = null; trouble = null; read = null; loaded = false; held.choose(s) },
                        back = back,
                    )
                    sites == null -> Status(StatusKind.WAIT, "Reading your sites.")
                    chosen == null -> {
                        if (list.isEmpty()) {
                            Notice(StatusKind.INFO, "You approve attendance at no site, or your sites could not be read.")
                            OutlineButton("Read again", { held.sites = null; sitesCount++ })
                        } else {
                            SectionHeader("Choose a site")
                        }
                        for (s in list) OutlineButton(Inbox.short(s.label), { held.choose(s) })
                    }
                    !loaded -> Status(StatusKind.WAIT, "Getting the sheet…")
                    else -> {
                        val failed = read
                        if (failed?.again != false) {
                            // b42: read again by itself; the quiet "Try again" once the tries slowed down.
                            AutoRecover(true) { readCount++ }
                            Notice(StatusKind.NONE, "${failed?.trouble ?: SheetReview.NO_CONNECTION} ${Recovery.BY_ITSELF}")
                            QuietRetry { readCount++ }
                        } else {
                            // Not allowed, damaged or refused: reading again by itself would not help.
                            RefusalNotice(failed.trouble ?: SheetReview.NOT_GIVEN)
                            OutlineButton("Read the sheet again", { readCount++ })
                        }
                    }
                }
                // b80 (cleanup 3.52 c): with several sites, another one is chosen here, not only by Back and opening again.
                if (got == null && chosen != null && list.size > 1 && !busy) OutlineButton("Choose another site", otherSite)
            }
        }
    } }
}

/**
 * The least height of the page, divided by the text size, that keeps its headline and its bar fixed around the list.
 * Measured at 320 to 411 dp and text 1.0 to 2.0: they take at most 332 dp of it, 391 dp with a trouble sentence in the bar.
 */
private val SHORT_ROOM = 420.dp

/** The answer: the summary, each worker in words, then the next site or back to the Inbox. */
@Composable
private fun Answer(
    got: SheetAnswer, rows: List<SheetReview.Row>, chosen: TeamSite?, sites: List<TeamSite>, sending: Boolean, onOne: (String) -> Unit,
    notSettled: @Composable (Said) -> Unit, readAgain: () -> Unit, next: (TeamSite) -> Unit, back: () -> Unit,
) {
    val said = got.said
    if (said != null) {
        DecisionAnswer(said)
        notSettled(said)
    } else {
        val results = got.results.orEmpty()
        val all = SheetReview.allDone(results)
        Notice(if (all) StatusKind.OK else StatusKind.WARN, SheetReview.summary(results))
        val view = LocalView.current
        // A short buzz for done, a different one when some were not decided.
        if (all) LaunchedEffect(got) { view.performHapticFeedback(if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.CONTEXT_CLICK) }
        else RefusalBuzz(System.identityHashCode(got).toString())
        val byName = rows.associateBy { it.name }
        for (r in results) Panel {
            val who = byName[r.name]?.page?.employeeName?.let(Inbox::short) ?: Inbox.short(r.name)
            Text(who, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            val kind = when {
                r.done -> if (r.verdict == Verdict.REJECT) StatusKind.BAD else StatusKind.OK
                r.told && !r.opens -> StatusKind.BAD
                else -> StatusKind.WARN
            }
            Status(kind, r.sentence, report = !r.done)
            // S13 (P215), S19: kept in the list with its own page, where it is decided alone.
            if (r.opens) OutlineButton("Open $who", { onOne(r.name) })
        }
        val after = chosen?.let { c -> sites.dropWhile { it.name != c.name }.drop(1).firstOrNull() ?: sites.firstOrNull { it.name != c.name } }
        if (after != null) MainButton("Next: ${Inbox.short(after.label)}", { next(after) })
    }
    // P319: not while the page sends a busy step again by itself: its answer comes first.
    if (!sending) OutlineButton("Read the sheet again", readAgain)
    OutlineButton("Back to the Inbox", back)
}

@Composable
private fun ColumnScope.Sheet(
    site: TeamSite, rows: List<SheetReview.Row>, sites: List<TeamSite>, held: SheetHeld, kept: Set<String>, sending: Boolean, trouble: String?,
    load: PhotoLoad, onOne: (String) -> Unit, onSend: (List<Pair<SheetReview.Row, Verdict>>) -> Unit, other: (() -> Unit)?,
    /** Set where the room is short: the page's headline, drawn with the list; the bar then follows the last worker. */
    headline: (@Composable () -> Unit)?,
) {
    val rejected = held.rejected
    val gone = SheetReview.gone(rows, held.waiting)
    // S21: a worker whose own decision still waits in the outbox is shown and not decided here.
    val (waits, open) = rows.partition { it.name in kept }
    val groups = open.distinctBy { it.name }.groupBy { SheetReview.group(it, sites, rejected) }
    val warned = groups[SheetReview.Group.WARNED].orEmpty()
    val ready = groups[SheetReview.Group.READY].orEmpty()
    val own = groups[SheetReview.Group.OWN_PAGE].orEmpty()
    val notMine = groups[SheetReview.Group.NOT_MINE].orEmpty() + waits.distinctBy { it.name }
    val decided = SheetReview.decided(open, sites, rejected)
    val choiceOf = { r: SheetReview.Row -> if (r in waits) null else SheetReview.choice(r, sites, rejected) }
    val changed = { r: SheetReview.Row -> r !in waits && SheetReview.changed(r, sites, rejected) }
    // S22: the list counts as seen once it could not scroll further (also when it fits). Each reading brings its own
    // scroll state, so the short "Getting the sheet…" page never counts.
    val scroll = remember(rows) { ScrollState(0) }
    var seenEnd by remember(rows) { mutableStateOf(false) }
    LaunchedEffect(scroll) { snapshotFlow { scroll.canScrollForward }.collect { if (!it) seenEnd = true } }
    // Tablets from 840 dp (owner's rule): the list at the left (40 %), the chosen worker's details at the right (60 %).
    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    var picked by remember(rows) { mutableStateOf((warned + ready + own + notMine).firstOrNull()?.name) }
    val groupOf = { r: SheetReview.Row -> if (r in warned) 0 else if (r in ready) 1 else if (r in own) 2 else 3 }
    /** Its own Reject button (then Undo): tapping the row never changes the choice. */
    val rejectOrUndo: @Composable (SheetReview.Row) -> Unit = { r ->
        if (choiceOf(r) == Verdict.REJECT) SmallAction("Undo", { held.drop(r.name) }) else RejectButton({ held.reject(r) })
    }
    /** The row's buttons: Reject (ready), Reject and Open (warned), Open (own page), or why it cannot be decided here. */
    val controls: @Composable (SheetReview.Row) -> Unit = { r ->
        when (groupOf(r)) {
            // P332: no Approve here; its own page approves it. One above the other, so a long name keeps its words whole.
            0 -> {
                rejectOrUndo(r)
                OutlineButton("Open ${Inbox.short(r.page.employeeName)}", { onOne(r.name) })
            }
            1 -> rejectOrUndo(r)
            2 -> OutlineButton("Open ${Inbox.short(r.page.employeeName)}", { onOne(r.name) })
            else -> if (r in waits) Status(StatusKind.WAIT, SignedDecision.KEPT) else Status(StatusKind.NONE, "You cannot decide this one here.")
        }
    }
    val bar = @Composable { Bar(decided, sending, trouble, seenEnd, onSend) }
    val list: @Composable (Modifier) -> Unit = { modifier ->
        Column(modifier.verticalScroll(scroll), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            headline?.invoke()
            Text(Inbox.short(site.label), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            if (ready.isNotEmpty() || warned.isNotEmpty()) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (ready.isNotEmpty()) Pill(StatusKind.OK, "${ready.size} ready")
                if (warned.isNotEmpty()) Pill(StatusKind.WARN, "${warned.size} to look at")
            }
            // S15 (R14): a full answer may not be the whole sheet: said, never a web pointer.
            if (SheetReview.mayHaveMore(rows)) Notice(StatusKind.INFO, SheetReview.MORE_WAIT)
            // S20: a rejected worker whose entry left the list is named, never dropped without a word.
            for (worker in gone.values) Panel {
                Text(Inbox.short(worker), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                Status(StatusKind.WARN, Approvals.CHANGED)
            }
            if (warned.isEmpty() && ready.isEmpty() && own.isEmpty()) Notice(StatusKind.OK, "Nothing at this site waits for your approval.")
            for ((title, part) in listOf("Look at these first" to warned, "Ready to approve" to ready, "Approve these on their own page" to own, null to notMine)) {
                if (part.isEmpty()) continue
                if (title != null) SectionHeader(title)
                if (part === own) Text("The company system approves these one at a time. Tap a name to open it.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                for (r in part) {
                    val pick = if (wide) ({ picked = r.name }) else null
                    when {
                        // The designer's compact row (72 dp, divider): the ready ones, and every row of the tablet's list.
                        part === ready || wide -> ReadyRow(r, sites, choiceOf(r), load, chosen = groupOf(r) < 2, changed = changed(r), picked = wide && picked == r.name, onPick = pick) { if (!wide) controls(r) }
                        else -> Worker(r, sites, choiceOf(r), load, chosen = groupOf(r) < 2, changed = changed(r), warnedBar = part === warned) { controls(r) }
                    }
                }
            }
            other?.let { OutlineButton("Choose another site", it) }
            if (headline != null) Column { bar() }
        }
    }
    if (wide) {
        Row(Modifier.weight(1f).fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
            // The designer's tablet: the list and the fingerprint bar at the left, a line, the worker at the right.
            Column(Modifier.weight(0.4f)) {
                list(Modifier.weight(1f))
                if (headline == null) bar()
            }
            VerticalDivider(thickness = Look.LineWidth, color = Look.Line)
            Column(Modifier.weight(0.6f).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                rows.firstOrNull { it.name == picked }?.let { r -> Worker(r, sites, choiceOf(r), load, chosen = groupOf(r) < 2, changed = changed(r), warnedBar = groupOf(r) == 0) { controls(r) } }
            }
        }
    } else {
        list(Modifier.weight(1f))
        if (headline == null) bar()
    }
}

/**
 * The bar: fixed under the list and always in view (after the last worker where the room is short), with the reason in
 * words while the button waits (designer: top line, 10 dp, 56 dp button).
 */
@Composable
private fun Bar(
    decided: List<Pair<SheetReview.Row, Verdict>>, sending: Boolean, trouble: String?, seenEnd: Boolean,
    onSend: (List<Pair<SheetReview.Row, Verdict>>) -> Unit,
) {
    if (decided.isEmpty()) return
    HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
    Column(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (sending) {
            Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
            return@Column
        }
        trouble?.let {
            Notice(StatusKind.WARN, it)
            if (it != SheetReview.CHOICES_KEPT) Status(StatusKind.NONE, SheetReview.CHOICES_KEPT)
        }
        val reject = decided.count { it.second == Verdict.REJECT }
        if (reject > 0) Text(SheetReview.REJECT_FINAL, style = MaterialTheme.typography.bodyMedium, color = Look.Ink)
        val waits = SheetReview.waits(seenEnd)
        waits?.let { Status(StatusKind.WAIT, it) }
        // The bottom bar's words follow the phone's text size up to 1.15 (the bar rule); the fingerprint mark before them.
        val density = LocalDensity.current
        CompositionLocalProvider(LocalDensity provides Density(density.density, density.fontScale.coerceAtMost(1.15f))) {
            Button(
                { onSend(decided) }, Modifier.fillMaxWidth().heightIn(min = Look.Touch), enabled = waits == null,
                shape = RoundedCornerShape(Look.Touch / 2),
                // While it waits it stays readable (the designer's high-contrast inactive button, never faded words).
                colors = ButtonDefaults.buttonColors(disabledContainerColor = Look.Soft, disabledContentColor = Look.Ink),
            ) {
                Icon(painterResource(R.drawable.ic_fingerprint), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(20.dp))
                Text(SheetReview.button(decided.size - reject, reject), style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

/** Reject: the cross icon and the word, 48 dp, in the danger colour; never the icon alone. */
@Composable
private fun RejectButton(onClick: () -> Unit, modifier: Modifier = Modifier) = OutlinedButton(
    onClick, modifier.heightIn(min = 48.dp).widthIn(min = 88.dp), shape = RoundedCornerShape(Look.Touch / 2), border = BorderStroke(Look.LineWidth, Look.Bad),
    colors = ButtonDefaults.outlinedButtonColors(contentColor = Look.Bad),
) {
    Icon(painterResource(R.drawable.ic_close), contentDescription = null, modifier = Modifier.padding(end = 8.dp).size(18.dp))
    Text("Reject", style = MaterialTheme.typography.labelLarge)
}

/**
 * One worker's card: name, day, the entry page's own warnings, the photo on request, the choice in words. [warnedBar]:
 * the designer's 4 dp warning bar at its left edge ("Look at these first").
 */
@Composable
private fun Worker(
    r: SheetReview.Row, sites: List<TeamSite>, choice: Verdict?, load: PhotoLoad, chosen: Boolean, changed: Boolean, warnedBar: Boolean,
    below: @Composable () -> Unit,
) = Panel(
    (if (choice == Verdict.REJECT) Modifier.border(2.dp, Look.Bad, RoundedCornerShape(Look.Corner)) else Modifier)
        .then(if (warnedBar) Modifier.clip(RoundedCornerShape(Look.Corner)).warnBar(Look.Warn) else Modifier),
) {
    Text(Inbox.short(r.page.employeeName), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    Text(
        listOfNotNull(Format.date(r.page.attendanceDate), Approvals.shiftLabel(r.page, sites)?.let(Inbox::short), r.page.status?.lowercase()).joinToString(", "),
        style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
    )
    val warnings = SheetReview.warnings(r, sites)
    // The entry page's own warnings (one list for both pages), and that some could not be read.
    for (c in warnings) Status(StatusKind.WARN, c)
    if (changed) Status(StatusKind.WARN, Approvals.CHANGED)
    // P315 (owner): a photo flag per row; the photo itself only on request, in memory only.
    if (r.hasPhoto) EntryPhoto(r.name, true, load)
    if (chosen) when (choice) {
        null -> if (!changed) Status(StatusKind.WAIT, SheetReview.ON_ITS_OWN_PLAIN) // a changed Reject is no approval
        Verdict.REJECT -> Status(StatusKind.BAD, "Will be rejected")
        else -> Status(StatusKind.OK, "Will be approved")
    }
    below()
}

/** The designer's 4 dp bar at the left edge of a warned worker's card. */
private fun Modifier.warnBar(color: androidx.compose.ui.graphics.Color) = drawWithContent {
    drawContent()
    drawRect(color, size = androidx.compose.ui.geometry.Size(4.dp.toPx(), size.height))
}

/**
 * The designer's compact row (72 dp, 12 x 16 dp, a line under it): a ready worker on the phone, and every row of the
 * tablet's list ([onPick]: tapping it shows the worker at the right; it never changes a choice). A rejected one gets the
 * danger tint and a 2 dp danger edge besides its words.
 */
@Composable
private fun ReadyRow(
    r: SheetReview.Row, sites: List<TeamSite>, choice: Verdict?, load: PhotoLoad, chosen: Boolean, changed: Boolean, picked: Boolean, onPick: (() -> Unit)?,
    action: @Composable () -> Unit,
) = Column(
    Modifier.fillMaxWidth()
        .then(if (choice == Verdict.REJECT) Modifier.background(Look.BadSoft).border(2.dp, Look.Bad) else if (picked) Modifier.border(2.dp, Look.Accent) else Modifier)
        .then(if (onPick != null) Modifier.clickable(onClick = onPick) else Modifier),
) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(horizontal = 16.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(Inbox.short(r.page.employeeName), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Text(
                listOfNotNull(Format.date(r.page.attendanceDate), Approvals.shiftLabel(r.page, sites)?.let(Inbox::short), r.page.status?.lowercase()).joinToString(", "),
                style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
            )
            for (c in SheetReview.warnings(r, sites)) Status(StatusKind.WARN, c)
            if (changed) Status(StatusKind.WARN, Approvals.CHANGED)
            if (chosen) when (choice) {
                null -> if (!changed) Status(StatusKind.WAIT, SheetReview.ON_ITS_OWN_PLAIN) // a changed Reject is no approval
                Verdict.REJECT -> Status(StatusKind.BAD, "Will be rejected")
                else -> Status(StatusKind.OK, "Will be approved")
            }
        }
        action()
    }
    // The photo on request (phone); on the tablet it shows at the right.
    if (onPick == null && r.hasPhoto) Column(Modifier.padding(start = 16.dp, end = 16.dp, bottom = 12.dp)) { EntryPhoto(r.name, true, load) }
    HorizontalDivider(thickness = Look.LineWidth, color = Look.Line)
}
