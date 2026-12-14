package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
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
import com.example.erp.core.Approvals
import com.example.erp.core.Format
import com.example.erp.core.Inbox
import com.example.erp.core.Recovery
import com.example.erp.core.Said
import com.example.erp.core.SheetReview
import com.example.erp.core.TeamSite
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What came back for the whole sheet: per entry, or one sentence for the whole call. */
private class SheetAnswer(val results: List<SheetReview.Result>?, val said: Said?)

/**
 * b72: a whole site's attendance sheet approved in one signed step (core `SheetReview`). Read live, only online, never
 * queued: a decision is never sent later. The count and the site are in the fingerprint question; the answer says per
 * entry what was approved and what was not, and why. MD, 9 Dec 2026 (option A): "Approve all" takes only the entries
 * with no warning; each warned one (also "warnings not known") opens on its own page through [onOne].
 */
@Composable
internal fun SheetPage(
    server: ServerInbox, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
    /** Opens one entry (by its name) on the single review page, with all its warnings. */
    onOne: (String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var sites by remember { mutableStateOf<List<TeamSite>?>(null) }
    var sitesCount by remember { mutableIntStateOf(0) }
    var site by remember { mutableStateOf<TeamSite?>(null) }
    var readCount by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<SheetReview.Read?>(null) }
    var loaded by remember { mutableStateOf(false) }
    var seen by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var answer by remember { mutableStateOf<SheetAnswer?>(null) }
    val shown = remember { AtomicBoolean(true) }
    // One step at a time: a second tap that lands before the state above is drawn signs and sends nothing.
    val tapped = remember { AtomicBoolean(false) }
    DisposableEffect(Unit) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    val busy = asking || sending
    // b77: Back waits only while the decision is on its way; a fingerprint question that never answers never holds the page.
    val back = { if (!sending) onBack() }
    BackHandler(onBack = back)
    LaunchedEffect(sitesCount) {
        val mine = withContext(Dispatchers.IO) { server.sites() }.filter { it.approver }
        sites = mine
        if (mine.size == 1) site = mine.first()
    }
    LaunchedEffect(site, readCount) {
        val chosen = site ?: return@LaunchedEffect
        loaded = false
        seen = false
        read = withContext(Dispatchers.IO) { server.sheet(chosen.name) }
        loaded = true
    }

    fun approve(chosen: TeamSite, mine: List<SheetReview.Row>) {
        if (busy || mine.isEmpty() || !tapped.compareAndSet(false, true)) return
        trouble = null
        asking = true
        // b77: one answer per question. In the app MainActivity.sign (askOnce) never throws and answers once; this copy
        // only guards a page given another sign (the tests' fakes): a throw frees the page, a later answer sends nothing.
        val answered = AtomicBoolean(false)
        try {
            sign(SheetReview.question(mine.size, chosen.label)) { signed, why ->
                if (!answered.compareAndSet(false, true)) return@sign
                if (!shown.get()) return@sign
                asking = false
                if (!signed) {
                    tapped.set(false)
                    trouble = why
                    return@sign
                }
                val key = SheetReview.idKey(chosen.name, mine)
                val id = InboxIds.of(key)
                sending = true
                scope.launch {
                    try {
                        val (result, code) = withContext(Dispatchers.IO) { server.reviewMany(id, SheetReview.args(mine, id)) }
                        // Every entry sent has a line: one the answer does not tell about says the app cannot tell.
                        val got = if (result.outcome == com.example.erp.core.Outcome.SAVED) {
                            SheetAnswer(SheetReview.results(ServerAttendance.nested(result.fields["results"]), mine.map { it.name }), null)
                        } else {
                            SheetAnswer(null, SheetReview.whole(result, code))
                        }
                        if (got.said?.keepId != true) InboxIds.forget(key)
                        answer = got
                        // Something may have changed (done, or not told): the list is read again.
                        if (got.results?.any { it.done || !it.told } == true || got.said?.reread == true) onDecided()
                    } finally {
                        sending = false
                        tapped.set(false)
                    }
                }
            }
        } catch (e: RuntimeException) {
            // Already answered: the trouble came from handling the answer, not from the question.
            if (!answered.compareAndSet(false, true)) throw e
            asking = false
            tapped.set(false)
            trouble = FINGERPRINT_NOT_OPENED
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = back)
            Text("Approve a whole sheet", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            val chosen = site
            val list = sites
            val got = answer
            when {
                got != null -> {
                    val said = got.said
                    if (said != null) {
                        if (said.kept) Notice(StatusKind.WAIT, said.sentence) else RefusalNotice(said.sentence)
                        if (said.keepId && !said.kept && chosen != null) MainButton("Try again", { answer = null; read?.rows?.let { approve(chosen, SheetReview.clean(it, list.orEmpty())) } })
                    } else {
                        val results = got.results.orEmpty()
                        Notice(if (SheetReview.allDone(results)) StatusKind.OK else StatusKind.WARN, SheetReview.summary(results))
                        val byName = read?.rows.orEmpty().associateBy { it.name }
                        for (r in results) Panel {
                            Text(byName[r.name]?.page?.employeeName?.let(Inbox::short) ?: Inbox.short(r.name), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                            Status(if (r.done) StatusKind.OK else if (r.told && !r.onItsOwn) StatusKind.BAD else StatusKind.WARN, r.sentence)
                            // S13 (P215): kept in the list with its own page, where it is approved alone.
                            if (r.onItsOwn) OutlineButton("Open ${byName[r.name]?.page?.employeeName?.let(Inbox::short) ?: Inbox.short(r.name)}", { onOne(r.name) })
                        }
                    }
                    OutlineButton("Read the sheet again", { answer = null; readCount++ })
                    OutlineButton("Back to the list", back)
                }
                list == null -> Status(StatusKind.WAIT, "Reading your sites.")
                chosen == null -> {
                    if (list.isEmpty()) {
                        Notice(StatusKind.INFO, "You approve attendance at no site, or your sites could not be read.")
                        OutlineButton("Read again", { sites = null; sitesCount++ })
                    }
                    for (s in list) OutlineButton(Inbox.short(s.label), { site = s })
                }
                !loaded -> Status(StatusKind.WAIT, "Reading the sheet.")
                read?.rows == null -> {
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
                else -> Sheet(chosen, read?.rows.orEmpty(), list, sending, trouble, seen, { seen = it }, { if (!busy) onOne(it) }) { approve(chosen, it) }
            }
            // b80 (cleanup 3.52 c): with several sites, another one is chosen here, not only by Back and opening again.
            if (got == null && chosen != null && list.orEmpty().size > 1 && !busy) OutlineButton("Choose another site", { site = null; read = null; loaded = false; trouble = null })
        }
    }
}

@Composable
private fun Sheet(
    site: TeamSite, rows: List<SheetReview.Row>, sites: List<TeamSite>, sending: Boolean, trouble: String?, seen: Boolean, onSeen: (Boolean) -> Unit,
    onOne: (String) -> Unit, onApprove: (List<SheetReview.Row>) -> Unit,
) {
    val clean = SheetReview.clean(rows, sites)
    val warned = SheetReview.oneByOne(rows, sites)
    val others = rows.filter { it !in clean && it !in warned }
    Text(Inbox.short(site.label), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    // S15 (R14): a full answer may not be the whole sheet: said, never a web pointer.
    if (SheetReview.mayHaveMore(rows)) Notice(StatusKind.INFO, SheetReview.MORE_WAIT)
    if (clean.isEmpty() && warned.isEmpty()) {
        Notice(StatusKind.OK, "Nothing at this site waits for your approval.")
        return
    }
    Text(
        listOfNotNull(
            "${clean.size} to approve together.".takeIf { clean.isNotEmpty() },
            "${warned.size} with a warning to decide one by one.".takeIf { warned.isNotEmpty() },
            "${others.size} you cannot decide here; they are left out.".takeIf { others.isNotEmpty() },
        ).joinToString(" "),
        style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
    )
    for (r in clean + others) Entry(r, sites, mine = r in clean)
    if (warned.isNotEmpty()) {
        SectionHeader("Decide these one by one")
        for (r in warned) Entry(r, sites, mine = true) { OutlineButton("Open ${Inbox.short(r.page.employeeName)}", { onOne(r.name) }) }
    }
    when {
        clean.isEmpty() -> Unit
        sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
        else -> {
            trouble?.let { Notice(StatusKind.WARN, it) }
            SwitchRow("I have looked at every entry above", "Needed before you can approve.", seen, onSeen)
            if (seen) MainButton("Approve all ${clean.size} with your fingerprint", { onApprove(clean) })
        }
    }
}

@Composable
private fun Entry(r: SheetReview.Row, sites: List<TeamSite>, mine: Boolean, below: @Composable () -> Unit = {}) = Panel {
    Text(Inbox.short(r.page.employeeName), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    Text(
        listOfNotNull(Format.date(r.page.attendanceDate), Approvals.shiftLabel(r.page, sites)?.let(Inbox::short), r.page.status?.lowercase()).joinToString(", "),
        style = MaterialTheme.typography.bodyLarge, color = Look.Ink,
    )
    // The entry page's own warnings (one list for both pages), and that some could not be read.
    for (c in SheetReview.warnings(r, sites)) Status(StatusKind.WARN, c)
    if (!mine) Status(StatusKind.NONE, "You cannot decide this one here.")
    below()
}
