package com.example.erp.app

import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.erp.core.DayWords
import com.example.erp.core.Format
import com.example.erp.core.HrKind
import com.example.erp.core.HrOutcome
import com.example.erp.core.HrRequestForm
import com.example.erp.core.HrRequestState
import com.example.erp.core.HrRequests
import com.example.erp.core.ListRow
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.Why
import java.time.LocalDate

/*
 * Q6 on #383 (core HrRequests): HR's requests for other people in "People in HR": on a person's page, their days off
 * for holiday work, on-duty or work-from-home days and shifts, with "Ask" for each kind and, on a row, withdraw or
 * cancel; on the HR home, the requests waiting for a decision, approved or rejected by the person's approver on record
 * (HR for a shift or when they have none). Every write
 * is a signed decision with a reason (the admin's ChangePage: one fingerprint, the answer in words, a lost answer sent
 * again by itself). Each status is a pill: its mark and its words, never colour alone. Nothing is kept on the phone.
 */

private typealias RequestSign = (String, (Boolean, String?) -> Unit) -> Unit

/** HQ6, HQ12: a state as its mark and words. */
private fun look(state: HrRequestState): Pair<StatusKind, String> = when (state) {
    HrRequestState.WAITING -> StatusKind.WAIT
    HrRequestState.APPROVED -> StatusKind.OK
    HrRequestState.REJECTED -> StatusKind.BAD
    HrRequestState.CLOSED, HrRequestState.WITHDRAWN, HrRequestState.CANCELLED -> StatusKind.NONE
} to state.words

/** HQ6: a request's state as its pill. */
private fun pill(row: ListRow): Pair<StatusKind, String>? = HrRequests.state(row)?.let(::look)

private fun icon(kind: HrKind) = when (kind) {
    HrKind.COMP_OFF -> R.drawable.ic_receipt
    HrKind.ATTENDANCE -> R.drawable.ic_today
    HrKind.SHIFT -> R.drawable.ic_schedule
}

/** The rows read so far with their status pill, then reading, why not, nothing found or "Show more". */
@Composable
private fun RequestRows(paged: Paged, kind: HrKind, empty: String, onOpen: ((ListRow) -> Unit)?) {
    for (row in paged.rows) RowCard(icon(kind), row.title, row.line, pill = pill(row), chevron = onOpen != null, onClick = onOpen?.let { open -> { open(row) } })
    val why = paged.trouble
    when {
        paged.reading -> Status(StatusKind.WAIT, "Reading.")
        why != null -> MissingRead(why, again = { paged.asked++ })
        paged.rows.isEmpty() -> Notice(StatusKind.INFO, empty)
        paged.next != null -> OutlineButton("Show more", { paged.asked++ })
    }
}

private fun change(method: String, label: String, args: Map<String, String?>?, says: String) =
    args?.let { AdminChange(HrRequests.key(method, it), method, label, it, "$says Reason: ${it["reason"]}") }

@Composable
private fun RequestChange(
    writes: ServerAdminLists, sign: RequestSign, title: String, method: String, name: String?, onBack: () -> Unit, onFresh: () -> Unit,
    form: @Composable ColumnScope.(submit: (AdminChange?, String?) -> Unit) -> Unit,
) = ChangePage(
    writes, sign, title, name != null && heldDecision(setOf(method), name), onBack, onFresh,
    result = { HrRequests.result(method, it) }, refusal = { code, sentence -> HrRequests.refusal(code) ?: sentence }, form = form,
)

/** HQ6: one person's requests of each kind on their page, with "Ask" for each; a row opens its own page. */
@Composable
internal fun PersonRequests(server: ServerHrPeople, person: ListRow, round: Int, onAsk: (HrKind) -> Unit, onOpen: (ListRow) -> Unit) {
    for (kind in HrKind.values()) {
        val paged = rememberPaged(Triple(person.name, kind, round)) { start -> server.read(HrRequests.list(kind, person.name), start) }
        SectionHeader(kind.words)
        RequestRows(paged, kind, "None.", onOpen)
        OutlineButton(kind.ask, { onAsk(kind) })
    }
}

/** HQ3 to HQ5: ask for one kind of request for [person], signed. */
@Composable
internal fun AskRequestPage(server: ServerHrPeople, writes: ServerAdminLists, sign: RequestSign, person: ListRow, kind: HrKind, onBack: () -> Unit, onFresh: () -> Unit) {
    val today = remember { LocalDate.now() }
    var form by remember(kind) { mutableStateOf(HrRequestForm(kind, from = today, to = if (kind == HrKind.SHIFT) null else today)) }
    var reason by remember(kind) { mutableStateOf("") }
    var round by remember { mutableIntStateOf(0) }
    var choices by remember(kind) { mutableStateOf<Part<List<String>>?>(null) }
    LaunchedEffect(kind, round) {
        choices = null
        choices = when (kind) {
            HrKind.ATTENDANCE -> Part.Shown(HrRequests.ATTENDANCE_CHOICES.keys.toList())
            else -> OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.names(if (kind == HrKind.COMP_OFF) HrRequests.LEAVE_TYPES else HrRequests.SHIFT_TYPES) }
        }
    }
    val who = person.title
    RequestChange(writes, sign, "${kind.words}: $who", HrRequests.MAKE, null, onBack, onFresh) { submit ->
        SectionHeader(if (kind == HrKind.COMP_OFF) "Kind of leave" else if (kind == HrKind.SHIFT) "Shift" else "What kind of days")
        when (val got = choices) {
            null -> Status(StatusKind.WAIT, "Reading.")
            is Part.Missing -> MissingRead(got.why, again = { round++ })
            is Part.Shown -> if (got.value.isEmpty()) Notice(StatusKind.INFO, "None set up in the company system yet.") else
                for (each in got.value) Choice(HrRequests.ATTENDANCE_CHOICES[each] ?: each, form.choice == each, { form = form.copy(choice = each) })
        }
        if (kind == HrKind.ATTENDANCE) Text(HrRequests.FIELD_WORKERS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        val from = form.from ?: today
        val past = kind != HrKind.SHIFT
        val to = form.to
        // P314: the days worked are in the past (HQ3, HQ4); a shift may start on any day and may have no last day (HQ5).
        val chips = if (past) DayWords.markChips(today) else DayWords.dueChips(today).take(2)
        val allowed = { day: LocalDate -> !past || !day.isAfter(today) }
        val why = HrRequests.NOT_FUTURE.takeIf { past }
        if (to == null) DayPick("First day", from, today, chips, allowed, why, { form = form.copy(from = it) })
        else DaysPick(from, to, today, chips, allowed, why, emptyList(), { a, b -> form = form.copy(from = a, to = b) }, "First day" to "Last day")
        if (!past) {
            SwitchRow("Has a last day", "Off: the shift runs on until it is changed.", to != null, { form = form.copy(to = if (it) from else null) })
        } else {
            SwitchRow("Half day", "One of the days is half a day.", form.halfDay, { form = form.copy(halfDay = it, halfDayDate = if (it) from else null) })
            if (form.halfDay && to != null && from != to) HalfDayPick(from, to, form.halfDayDate ?: from, today, { form = form.copy(halfDayDate = it) }, HrRequests.HALF_DAY)
        }
        Text(HrRequests.whoDecides(kind), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        HrReason(reason) { reason = it }
        MainButton("Ask with your fingerprint", {
            val args = HrRequests.makeArgs(person.name, form, reason, today)
            val days = form.to?.let { com.example.erp.core.MyHr.span(from, it, HrRequests.halfDayOf(form).takeIf { form.halfDay }) } ?: "from ${Format.date(from)}"
            submit(change(HrRequests.MAKE, kind.words, args, "${kind.ask} for $who: ${form.choice}, $days."), HrRequests.problem(form, reason, today))
        })
    }
}

/** HQ8, HQ9: one request: its state as icon and words; withdraw or cancel it ([decide] false), or approve or reject a waiting one ([decide] true). */
@Composable
internal fun RequestPage(server: ServerHrPeople, writes: ServerAdminLists, sign: RequestSign, row: ListRow, decide: Boolean, onBack: () -> Unit, onFresh: () -> Unit) {
    var reason by remember(row) { mutableStateOf("") }
    val step = HrRequests.step(row)
    val method = if (decide) HrRequests.DECIDE else HrRequests.CANCEL
    if (!decide && step == null || decide && HrRequests.state(row) != HrRequestState.WAITING) {
        // HQ12: a closed request says whether it was rejected, withdrawn or cancelled, with HR's reason.
        var round by remember(row) { mutableIntStateOf(0) }
        var outcome by remember(row) { mutableStateOf<Part<HrOutcome>?>(null) }
        LaunchedEffect(row, round) {
            outcome = null
            outcome = if (HrRequests.state(row) == HrRequestState.CLOSED) OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.outcome(row) } else null
        }
        AdminPage(onBack, row.title) {
            Text(row.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            when (val got = outcome) {
                is Part.Shown -> {
                    val (kind, words) = look(got.value.state)
                    Status(kind, words)
                    got.value.reason?.let { Text("Reason: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                }
                is Part.Missing -> {
                    pill(row)?.let { (kind, words) -> Status(kind, words) }
                    MissingRead(got.why, again = { round++ })
                }
                null -> pill(row)?.let { (kind, words) -> Status(kind, words) }
            }
            Notice(StatusKind.INFO, "Nothing can be changed on this request here.")
        }
        return
    }
    // HQ13 (#391 (a)): who decides a waiting request is read first, so nobody is asked for a fingerprint the server
    // then refuses (the person's approver on record decides; HR only when there is none).
    var asked by remember(row) { mutableIntStateOf(0) }
    var who by remember(row) { mutableStateOf<Part<HrOutcome>?>(null) }
    if (decide) LaunchedEffect(row, asked) {
        who = null
        who = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.outcome(row) }
    }
    RequestChange(writes, sign, row.title, method, row.name, onBack, onFresh) { submit ->
        Text(row.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        pill(row)?.let { (kind, words) -> Status(kind, words) }
        if (decide) {
            Text(HrRequests.NOT_MINE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
            val got = who
            when {
                got == null -> Status(StatusKind.WAIT, "Reading.")
                got is Part.Missing -> MissingRead(got.why, again = { asked++ })
                got is Part.Shown && got.value.notYours != null -> Notice(StatusKind.INFO, got.value.notYours!!)
                else -> {
                    HrReason(reason) { reason = it }
                    MainButton("Approve with your fingerprint", { submit(change(method, "Approve", HrRequests.decideArgs(row, true, reason), "Approve ${row.title}, ${row.line}."), Presence.reasonProblem(reason)) })
                    OutlineButton("Reject with your fingerprint", { submit(change(method, "Reject", HrRequests.decideArgs(row, false, reason), "Reject ${row.title}, ${row.line}."), Presence.reasonProblem(reason)) }, danger = true)
                }
            }
        } else {
            val button = step!!.button
            if (step == HrRequests.Step.CANCEL) Notice(StatusKind.WARN, "This request was approved. Cancelling it takes back what it gave in the company system.")
            HrReason(reason) { reason = it }
            OutlineButton("$button with your fingerprint", { submit(change(method, button, HrRequests.cancelArgs(row, reason), "$button: ${row.title}, ${row.line}."), Presence.reasonProblem(reason)) }, danger = true)
        }
    }
}

/** HQ7: the requests of each kind waiting for a decision, never the ones this person asked for; a row opens its decision. */
@Composable
internal fun WaitingRequestsScreen(server: ServerHrPeople, writes: ServerAdminLists, sign: RequestSign, onBack: () -> Unit) {
    var round by remember { mutableIntStateOf(0) }
    var opened by remember { mutableStateOf<ListRow?>(null) }
    val row = opened
    if (row != null) return RequestPage(server, writes, sign, row, decide = true, onBack = { opened = null }, onFresh = { opened = null; round++ })
    AdminPage(onBack, "Requests waiting for a decision") {
        Text(HrRequests.NOT_MINE, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        for (kind in HrKind.values()) {
            val paged = rememberPaged(kind to round) { start -> server.read(HrRequests.waiting(kind, server.me()), start) }
            SectionHeader(kind.words)
            RequestRows(paged, kind, "Nothing waiting.", onOpen = { opened = it })
        }
    }
}
