package com.example.erp.app

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.erp.core.ApprovedDays
import com.example.erp.core.DayWords
import com.example.erp.core.DocList
import com.example.erp.core.DocLists
import com.example.erp.core.Format
import com.example.erp.core.HrAllocation
import com.example.erp.core.HrContact
import com.example.erp.core.HrKind
import com.example.erp.core.HrOutcome
import com.example.erp.core.HrRead
import com.example.erp.core.HrRequests
import com.example.erp.core.HrStep
import com.example.erp.core.HrWrites
import com.example.erp.core.Inbox
import com.example.erp.core.LeaveForm
import com.example.erp.core.ListPage
import com.example.erp.core.ListRow
import com.example.erp.core.MyHr
import com.example.erp.core.NewFaces
import com.example.erp.core.NumberCard
import com.example.erp.core.Part
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.TeamSite
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDate
import java.util.UUID

/*
 * Lists of documents in the app (R20, R29; rules in core DocLists): a Cockpit card's list and HR's people, each read live
 * as the person, a page at a time with "Show more", and nothing kept on the phone. Every page is kept off screenshots.
 */

/** One paged list as read so far: the rows, where the next page starts (null: none), and why the last read failed. */
internal class Paged(val read: (Int) -> Part<ListPage>) {
    var rows by mutableStateOf(emptyList<ListRow>())
    var next by mutableStateOf<Int?>(0)
    var asked by mutableIntStateOf(0)
    var reading by mutableStateOf(true)
    var trouble by mutableStateOf<Why?>(null)
}

/** [read]'s pages for [key]; held where it is called, so a document opened from a row comes back to the same rows. */
@Composable
internal fun rememberPaged(key: Any?, read: (Int) -> Part<ListPage>): Paged {
    val paged = remember(key) { Paged(read) }
    LaunchedEffect(paged, paged.asked) {
        val start = paged.next ?: return@LaunchedEffect
        paged.reading = true
        paged.trouble = null
        when (val got = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { paged.read(start) }) {
            is Part.Shown -> {
                paged.rows = paged.rows + got.value.rows
                paged.next = if (got.value.more) start + DocLists.PAGE else null
            }
            is Part.Missing -> paged.trouble = got.why
        }
        paged.reading = false
    }
    return paged
}

/** The rows read so far, then reading, why not, nothing found ([empty]) or "Show more". [onOpen] null: rows are not buttons. */
@Composable
internal fun PagedRows(paged: Paged, icon: Int, empty: String, onOpen: ((ListRow) -> Unit)? = null, pill: Pair<StatusKind, String>? = null) {
    for (row in paged.rows) RowCard(icon, row.title, row.line, pill = pill, chevron = onOpen != null, onClick = onOpen?.let { open -> { open(row) } })
    val why = paged.trouble
    when {
        paged.reading -> Status(StatusKind.WAIT, "Reading.")
        why != null -> MissingRead(why, again = { paged.asked++ })
        paged.rows.isEmpty() -> Notice(StatusKind.INFO, empty)
        paged.next != null -> OutlineButton("Show more", { paged.asked++ })
    }
}

/**
 * R20: the list behind a Cockpit card, in the app: the card's document type with the card's own filters, newest change
 * first; where its type has approval steps (core Cockpit K9) a row opens the whole document ([DocumentPage], read live as
 * the person), else the rows are plain text. [documents] null: rows only.
 */
@Composable
internal fun CardListScreen(
    server: ServerCockpit, card: NumberCard, documents: ServerApprovals?, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit,
) {
    NoErrorPicture() // any kind of document, a payslip too
    val list = remember(card) { DocLists.card(card) }
    val paged = rememberPaged(card) { start -> list?.let { server.list(it, start) } ?: Part.Missing(Why.NOT_THERE) }
    var opened by remember(card) { mutableStateOf<ListRow?>(null) }
    val row = opened
    val opens = documents?.takeIf { card.opensApproval }
    if (row != null && opens != null && list != null) return DocumentPage(opens, list.doctype, row.name, row.title, sign, onBack = { opened = null }, backLabel = null)
    AdminPage(onBack, Inbox.short(card.label)) {
        PagedRows(paged, R.drawable.ic_doc, "Nothing in this list now.", onOpen = opens?.let { { opened = it } })
    }
}

/**
 * R29: HR's reads as the signed-in person (core DocLists L4 to L6) and, on a server with them ([writesOn], core
 * HrWrites HW1; [requestsOn], core HrRequests HQ1), HR's writes and requests for other people through [writes] (the
 * admin lists' one signed path, core SignedDecision); [me]: who is signed in (the waiting lists leave out their own).
 * Blocks: off the main thread.
 */
class ServerHrPeople(
    private val reader: Transport, val writes: ServerAdminLists? = null, val writesOn: () -> Boolean = { false },
    /** HQ1: whether the server has HR's requests for other people. */
    val requestsOn: () -> Boolean = { false },
    /** HW13: the owner's `hr_attendance_on_phone` (B75): "Mark a day" and "Correct this day" only while yes. */
    val markOn: () -> Boolean = { false },
    /** HW18: `bootstrap` `hr_head` (HR Manager) and the signed-in user: who sees leave days waiting for a second approver. */
    val hrHead: () -> Boolean = { false },
    val me: () -> String? = { null },
    /** P290 (core NewFaces N1): the server has HR's list of new face registrations. */
    val newFacesOn: () -> Boolean = { false },
    /** P24 (core ApprovedDays CD1): the server lets HR open approved days to cancel one; [sites] where this person does HR's work. */
    val cancelDayOn: () -> Boolean = { false },
    val sites: () -> Part<List<TeamSite>> = { Part.Missing(Why.NOT_THERE) },
) {
    fun read(list: DocList, start: Int): Part<ListPage> = readList(reader, list, start)

    /** P290: one page of `face_registrations_list` from [start], read as HR (the server decides who sees what). */
    fun newFaces(start: Int): Part<ListPage> {
        val reply = reader.call(NewFaces.LIST, NewFaces.args(start), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val fields = (reply as Reply.Answer).fields
        return NewFaces.page(ServerAttendance.nested(fields["registrations"]), fields["more"])?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** P24: one page of `attendance_days_approved` of [site] on [day] from [start], read as HR (the server decides who sees what). */
    fun approvedDays(day: LocalDate, site: String, start: Int): Part<ListPage> {
        val reply = reader.call(ApprovedDays.LIST, ApprovedDays.args(day, site, start), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        val fields = (reply as Reply.Answer).fields
        return ApprovedDays.page(ServerAttendance.nested(fields["days"]), fields["more"])?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** HQ12: where a closed request stands and HR's reason, read as HR. */
    fun outcome(row: ListRow): Part<HrOutcome> {
        val reply = reader.call(HrRequests.OUTCOME, mapOf("doctype" to row.facts["doctype"], "name" to row.name), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return HrRequests.outcome((reply as Reply.Answer).fields)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** HW8: an employee's contact fields with their `modified`, read as HR. */
    fun contact(employee: String): Part<HrContact> {
        val reply = reader.call(HrWrites.CONTACT, mapOf("employee" to employee), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return HrWrites.contact((reply as Reply.Answer).fields)?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /** The kinds of leave, read as HR (Frappe HR's Leave Type list). */
    fun leaveTypes(): Part<List<String>> = names(HrWrites.LEAVE_TYPES)

    /** The names of a short list (the kinds of leave, the shifts), read as HR. */
    fun names(list: DocList): Part<List<String>> = when (val page = read(list, 0)) {
        is Part.Shown -> Part.Shown(page.value.rows.map { it.name })
        is Part.Missing -> page
    }
}

/** One read for [key], again when [key] changes; null while it runs. */
@Composable
private fun <T> rememberRead(key: Any?, read: () -> Part<T>): Part<T>? {
    var got by remember(key) { mutableStateOf<Part<T>?>(null) }
    LaunchedEffect(key) {
        got = null
        got = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { read() }
    }
    return got
}

/** What HR has open on a person's page. */
private sealed interface HrJob {
    data object Leave : HrJob
    data object Mark : HrJob
    data object Contact : HrJob
    data object Allocate : HrJob
    /** HW19 (#391): the HR Head sets the staff record's link to its user again. */
    data object Relink : HrJob
    data class OnLeave(val row: ListRow) : HrJob
    data class OnDay(val row: ListRow) : HrJob
}

/** What HR has open on a person's page for a request (Q6, core HrRequests): ask for one, or open one to withdraw or cancel. */
private sealed interface RequestJob {
    data class Ask(val kind: HrKind) : RequestJob
    data class Open(val row: ListRow) : RequestJob
}

/**
 * R29: HR's area (HR and the HR Head, core Access.hrArea): find a person (name or ID, paged), then their leave, their
 * attendance and their contact details, read as HR (ERPNext's permissions decide). HR's decisions are the approvals
 * already in Inbox ([onInbox]) and the attendance exceptions ([onExceptions]). Where the server has them (HW1), HR also
 * asks for leave for the person, withdraws or cancels it, marks or corrects an office employee's day and changes the
 * contact details, each a signed decision ([sign]) with a reason; never on HR's own record (HW12). Where it has HR's
 * requests (core HrRequests HQ1), HR also asks for a person's day off for holiday work, on-duty or work-from-home days
 * and shifts, withdraws or cancels them, and decides the ones waiting ([WaitingRequestsScreen]), each signed too.
 */
@Composable
internal fun HrPeopleScreen(
    server: ServerHrPeople, onLeave: () -> Unit, onInbox: (() -> Unit)?, onExceptions: (() -> Unit)?,
    sign: (String, (Boolean, String?) -> Unit) -> Unit = { _, done -> done(false, null) },
) {
    var search by remember { mutableStateOf("") }
    var asked by remember { mutableStateOf("") }
    var round by remember { mutableIntStateOf(0) }
    val people = rememberPaged(asked to round) { start -> server.read(DocLists.people(asked), start) }
    var person by remember { mutableStateOf<ListRow?>(null) }
    var allocation by remember { mutableStateOf<ListRow?>(null) }
    var newFaces by remember { mutableStateOf(false) }
    var approvedDays by remember { mutableStateOf(false) }
    var waitingRequests by remember { mutableStateOf(false) }
    val writes = server.writes?.takeIf { server.writesOn() }
    // Q6 (core HrRequests HQ1): HR's requests only where the server has them.
    val requests = server.writes?.takeIf { server.requestsOn() }
    val pending = rememberPaged(round to (writes != null)) { start -> if (writes != null) server.read(HrWrites.pendingAllocations(server.me()), start) else Part.Shown(ListPage(emptyList(), false)) }
    val chosen = person
    if (chosen != null) return HrPerson(server, chosen, sign, onBack = { person = null })
    if (newFaces) return NewFacesPage(server, onBack = { newFaces = false })
    val cancels = server.writes?.takeIf { server.cancelDayOn() }
    if (approvedDays && cancels != null) return ApprovedDaysPage(server, cancels, sign, onLeave = { approvedDays = false })
    if (waitingRequests && requests != null) return WaitingRequestsScreen(server, requests, sign, onBack = { waitingRequests = false })
    val waiting = allocation
    if (waiting != null && writes != null) return AllocationDecidePage(writes, sign, waiting, onBack = { allocation = null }, onFresh = { allocation = null; round++ })
    AdminPage(onLeave, "People in HR") {
        if (onInbox != null) OutlineButton("Approvals waiting for HR: Inbox", onInbox)
        if (onExceptions != null) OutlineButton("Attendance problems", onExceptions)
        if (cancels != null) OutlineButton(ApprovedDays.TITLE, { approvedDays = true })
        if (server.newFacesOn()) OutlineButton("New face registrations", { newFaces = true })
        if (requests != null) OutlineButton("Requests waiting for a decision", { waitingRequests = true })
        val waitingRows = HrWrites.waitingFor(pending.rows, server.hrHead(), server.me())
        if (writes != null && waitingRows.isNotEmpty()) {
            SectionHeader("Leave days waiting for a second HR manager")
            for (row in waitingRows) RowCard(R.drawable.ic_receipt, row.title, row.line, chevron = true, onClick = { allocation = row })
        }
        if (writes != null && server.hrHead() && pending.next != null && !pending.reading) {
            if (waitingRows.isEmpty()) SectionHeader("Leave days waiting for a second HR manager")
            OutlineButton("Show more", { pending.asked++ })
        }
        Field("Search by name or ID", search, { search = it.take(DocLists.SEARCH_MAX) })
        MainButton("Search", { asked = search; round++ })
        PagedRows(people, R.drawable.ic_person, "Nobody found.", onOpen = { person = it })
    }
}

/**
 * P290: every new face registration, newest first, read live as HR (core NewFaces): who, when, by whom, the closest
 * score against another person's face, and its state in a mark and words. Rows are not buttons; no photos.
 */
@Composable
private fun NewFacesPage(server: ServerHrPeople, onBack: () -> Unit) {
    val rows = rememberPaged("new-faces") { start -> server.newFaces(start) }
    AdminPage(onBack, "New face registrations") {
        Text("Every new face waits for the project manager of the worker's site. Read live; nothing is kept on this phone.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        PagedRows(rows, R.drawable.ic_person, "No new face registrations.")
    }
}

/** One person: their leave, attendance and contact details; HR's writes where the server has them. */
@Composable
private fun HrPerson(server: ServerHrPeople, chosen: ListRow, sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit) {
    var round by remember { mutableIntStateOf(0) }
    var job by remember { mutableStateOf<HrJob?>(null) }
    var requestJob by remember { mutableStateOf<RequestJob?>(null) }
    val writes = server.writes?.takeIf { server.writesOn() }
    val requests = server.writes?.takeIf { server.requestsOn() }
    val leave = rememberPaged(chosen.name to round) { start -> server.read(DocLists.leave(chosen.name), start) }
    val days = rememberPaged(chosen.name to round) { start -> server.read(DocLists.attendance(chosen.name), start) }
    val contact = if (writes != null) rememberRead(chosen.name to round) { server.contact(chosen.name) } else null
    val now = (contact as? Part.Shown)?.value
    val open = job
    // Q6: a request's own pages (core HrRequests); the server refuses one's own and the owner's record again.
    val asked = requestJob
    if (requests != null && asked != null) {
        val fresh: () -> Unit = { requestJob = null; round++ }
        return when (asked) {
            is RequestJob.Ask -> AskRequestPage(server, requests, sign, chosen, asked.kind, onBack = { requestJob = null }, onFresh = fresh)
            is RequestJob.Open -> RequestPage(server, requests, sign, asked.row, decide = false, onBack = { requestJob = null }, onFresh = fresh)
        }
    }
    if (writes != null && now != null && !now.closed && open != null) {
        val fresh: () -> Unit = { job = null; round++ }
        return HrJobPage(server, writes, sign, chosen, now, open, onBack = { job = null }, onFresh = fresh)
    }
    val may = writes != null && now != null && !now.closed
    val marks = may && server.markOn()
    AdminPage(onBack, chosen.title) {
        Text(chosen.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        if (writes != null) when {
            contact == null -> Status(StatusKind.WAIT, "Reading.")
            contact is Part.Missing -> MissingRead(contact.why, again = { round++ })
            now?.own == true -> Notice(StatusKind.INFO, HrWrites.OWN)
            now?.ownerRecord == true -> Notice(StatusKind.INFO, HrWrites.OWNER)
            else -> {
                OutlineButton("Ask for leave for them", { job = HrJob.Leave })
                OutlineButton("Give leave days", { job = HrJob.Allocate })
                if (marks) {
                    OutlineButton("Mark a day", { job = HrJob.Mark })
                    Text(HrWrites.FIELD_WORKERS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                }
            }
        }
        SectionHeader("Leave")
        PagedRows(leave, R.drawable.ic_receipt, "No leave requests.", onOpen = if (may) ({ job = HrJob.OnLeave(it) }) else null)
        SectionHeader("Attendance")
        PagedRows(days, R.drawable.ic_schedule, "No attendance days.", onOpen = if (marks) ({ job = HrJob.OnDay(it) }) else null)
        if (now != null) {
            SectionHeader("Contact details")
            for ((key, words) in HrWrites.CONTACT_FIELDS) RowCard(R.drawable.ic_person, words.first, now.values[key].orEmpty().ifEmpty { "Not given" })
            if (may) OutlineButton("Change contact details", { job = HrJob.Contact })
            if (may && now.link?.mayRelink == true) OutlineButton("Link to this user again", { job = HrJob.Relink })
        }
        if (requests != null && now?.own != true && now?.ownerRecord != true) PersonRequests(server, chosen, round, onAsk = { requestJob = RequestJob.Ask(it) }, onOpen = { requestJob = RequestJob.Open(it) })
    }
}

/** HW18: leave days waiting for a second HR manager: approve or reject, each a signed decision with a reason. */
@Composable
private fun AllocationDecidePage(writes: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit, row: ListRow, onBack: () -> Unit, onFresh: () -> Unit) {
    var reason by remember(row) { mutableStateOf("") }
    val method = HrWrites.DECIDE_ALLOCATION
    val heldAt = heldMadeAt(setOf(method)) { it["name"] == row.name }
    fun change(approve: Boolean) = HrWrites.decideArgs(row, approve, reason)?.let {
        val act = if (approve) "Approve" else "Reject"
        AdminChange(HrWrites.key(method, it), method, "Leave days", it, "$act ${row.title}. Reason: ${it["reason"]}")
    }
    ChangePage(
        writes, sign, "Leave days to approve", heldAt != null, onBack, onFresh,
        result = { HrWrites.result(method, it) }, refusal = { code, sentence -> HrWrites.decideRefusal(code) ?: sentence },
        keptWords = { HrWrites.kept(heldAt ?: System.currentTimeMillis()) },
    ) { submit ->
        Text(row.title, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        Text(row.line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        Text("The one who asked for them cannot approve them.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        HrReason(reason) { reason = it }
        MainButton("Approve with your fingerprint", { submit(change(true), Presence.reasonProblem(reason)) })
        OutlineButton("Reject with your fingerprint", { submit(change(false), Presence.reasonProblem(reason)) }, danger = true)
    }
}

/** HR's reason for a write (5 to 1,000 characters), with its problem under it. */
@Composable
internal fun HrReason(reason: String, onChange: (String) -> Unit) {
    ReasonField(reason, { onChange(Presence.limit(it)) }, "Your reason (5 to 1,000 characters)")
    if (reason.isNotEmpty()) Presence.reasonProblem(reason)?.let { Status(StatusKind.WARN, it) }
}

/** One write on its own signed page (the admin's ChangePage): the form, the fingerprint, the answer in words. */
@Composable
private fun HrJobPage(
    server: ServerHrPeople, writes: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit, person: ListRow, contact: HrContact,
    job: HrJob, onBack: () -> Unit, onFresh: () -> Unit,
) {
    var reason by remember(job) { mutableStateOf("") }
    val who = person.title
    fun change(method: String, label: String, args: Map<String, String?>?, says: String) =
        args?.let { AdminChange(HrWrites.key(method, it), method, label, it, "$says Reason: ${it["reason"]}") }
    @Composable
    fun page(title: String, method: String, held: (Map<String, String?>) -> Boolean, form: @Composable androidx.compose.foundation.layout.ColumnScope.(submit: (AdminChange?, String?) -> Unit) -> Unit) {
        // HW17: a kept write says when it was made offline (the held one's time; a new one: now).
        val heldAt = heldMadeAt(setOf(method), held)
        ChangePage(
            writes, sign, title, heldAt != null, onBack, onFresh,
            result = { HrWrites.result(method, it) }, refusal = { code, sentence -> HrWrites.refusal(code) ?: sentence },
            keptWords = { HrWrites.kept(heldAt ?: System.currentTimeMillis()) }, form = form,
        )
    }
    when (job) {
        HrJob.Leave -> {
            val today = remember { LocalDate.now() }
            var form by remember { mutableStateOf(LeaveForm(from = today, to = today)) }
            var typesRound by remember { mutableIntStateOf(0) }
            val types = rememberRead("types" to typesRound) { server.leaveTypes() }
            page("Leave for $who", HrWrites.LEAVE_APPLY, { it["employee"] == contact.employee }) { submit ->
                SectionHeader("Kind of leave")
                when (types) {
                    null -> Status(StatusKind.WAIT, "Reading.")
                    is Part.Missing -> MissingRead(types.why, again = { typesRound++ })
                    is Part.Shown -> for (type in types.value) Choice(type, form.type == type, { form = form.copy(type = type) })
                }
                val from = form.from ?: today
                val to = form.to ?: today
                // P314: HR also records leave that has already started, so no day is blocked here.
                DaysPick(from, to, today, DayWords.dueChips(today).take(2), { true }, null, emptyList(), { a, b ->
                    form = form.copy(from = a, to = b)
                }, "First day" to "Last day")
                SwitchRow("Half day", "One of the days is half a day.", form.halfDay, { form = form.copy(halfDay = it, halfDayDate = if (it) from else null) })
                if (form.halfDay && from != to) HalfDayPick(from, to, form.halfDayDate ?: from, today, { form = form.copy(halfDayDate = it) })
                ReasonField(form.reason, { form = form.copy(reason = it.take(MyHr.MAX_REASON)) }, "The leave's reason (optional)")
                Text("Their leave approver decides it, as any leave request.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                HrReason(reason) { reason = it }
                MainButton("Ask with your fingerprint", {
                    val args = HrWrites.leaveArgs(contact.employee, form, reason)
                    submit(change(HrWrites.LEAVE_APPLY, "Leave for someone", args, "Ask for ${form.type} for $who, ${MyHr.span(from, to, MyHr.halfDayOf(form).takeIf { form.halfDay })}."), HrWrites.leaveProblem(form, reason))
                })
            }
        }
        HrJob.Mark -> {
            val today = remember { LocalDate.now() }
            var day by remember { mutableStateOf(today) }
            var status by remember { mutableStateOf<String?>(null) }
            page("Mark a day for $who", HrWrites.MARK, { it["employee"] == contact.employee }) { submit ->
                DayPick("Day", day, today, DayWords.markChips(today), { !it.isAfter(today) }, DayWords.MARK_NOT_FUTURE, { day = it })
                SectionHeader("Status")
                for (each in HrWrites.STATUSES) Choice(each, status == each, { status = each })
                Text(HrWrites.FIELD_WORKERS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                HrReason(reason) { reason = it }
                MainButton("Mark with your fingerprint", {
                    val args = HrWrites.markArgs(contact.employee, day, status, reason, today)
                    submit(change(HrWrites.MARK, "Mark a day", args, "Mark ${Format.date(day)} as $status for $who."), HrWrites.markProblem(day, status, reason, today))
                })
            }
        }
        HrJob.Contact -> {
            var typed by remember { mutableStateOf(contact.values) }
            page("Contact details of $who", HrWrites.CONTACT_SAVE, { it["employee"] == contact.employee }) { submit ->
                for ((key, words) in HrWrites.CONTACT_FIELDS) Field(words.first, typed[key].orEmpty(), { typed = typed + (key to it.take(words.second + 1)) })
                Text("Bank and pay are not changed here. A new mobile number must be verified again by the person.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                HrReason(reason) { reason = it }
                MainButton("Save with your fingerprint", {
                    val args = HrWrites.contactArgs(contact, typed, reason)
                    submit(change(HrWrites.CONTACT_SAVE, "Contact details", args, "Change the contact details of $who."), HrWrites.contactProblem(contact, typed, reason))
                })
            }
        }
        HrJob.Relink -> {
            page("Link $who to their user again", HrWrites.RELINK, { it["employee"] == contact.employee }) { submit ->
                Text("A staff record counts for HR's requests only when the HR Head or the admin linked it to its user. Check that this is $who's own user, then link it again.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                contact.link?.let { link ->
                    RowCard(R.drawable.ic_person, "Linked user", link.userId)
                    Status(if (link.counts) StatusKind.OK else StatusKind.WARN, HrWrites.linkCounts(link))
                    RowCard(R.drawable.ic_person, "Linked by", link.linkedBy ?: "Not known")
                    HrWrites.linkEnabled(link)?.let { Status(if (link.enabled == true) StatusKind.OK else StatusKind.WARN, it) }
                    RowCard(R.drawable.ic_person, "Other staff records of this account", HrWrites.linkOthers(link))
                }
                HrReason(reason) { reason = it }
                MainButton("Link again with your fingerprint", {
                    submit(change(HrWrites.RELINK, "Link to the user", HrWrites.relinkArgs(contact, reason), "Link $who's staff record to their user again."), Presence.reasonProblem(reason))
                })
            }
        }
        HrJob.Allocate -> {
            val today = remember { LocalDate.now() }
            var form by remember { mutableStateOf(HrAllocation(from = today.withDayOfYear(1), to = today.withDayOfYear(today.lengthOfYear()))) }
            var typesRound by remember { mutableIntStateOf(0) }
            val types = rememberRead("types" to typesRound) { server.leaveTypes() }
            page("Leave days for $who", HrWrites.ALLOCATE, { it["employee"] == contact.employee }) { submit ->
                SectionHeader("Kind of leave")
                when (types) {
                    null -> Status(StatusKind.WAIT, "Reading.")
                    is Part.Missing -> MissingRead(types.why, again = { typesRound++ })
                    is Part.Shown -> for (type in types.value) Choice(type, form.type == type, { form = form.copy(type = type) })
                }
                val from = form.from ?: today
                val to = form.to ?: today
                DaysPick(from, to, today, emptyList(), { true }, null, emptyList(), { a, b -> form = form.copy(from = a, to = b) }, "Period from" to "Period to")
                Field("Days to give (whole or half days)", form.days, { form = form.copy(days = it.take(6)) })
                Text("The company system checks the kind's own limits and any days already given for this period.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                HrReason(reason) { reason = it }
                MainButton("Give with your fingerprint", {
                    val args = HrWrites.allocationArgs(contact.employee, form, reason)
                    submit(change(HrWrites.ALLOCATE, "Leave days", args, "Give ${form.days.trim()} days of ${form.type} to $who, ${MyHr.span(from, to)}."), HrWrites.allocationProblem(form, reason))
                })
            }
        }
        is HrJob.OnLeave -> {
            val step = HrWrites.leaveStep(job.row)
            if (step == null) {
                AdminPage(onBack, job.row.title) {
                    Text(job.row.line, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                    Notice(StatusKind.INFO, "Nothing can be changed on this request here.")
                }
                return
            }
            page("${step.button}: $who", HrWrites.LEAVE_CANCEL, { it["name"] == job.row.name }) { submit ->
                Text("${job.row.title}: ${job.row.line}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                if (step == HrStep.CANCEL) Notice(StatusKind.WARN, "This leave was decided. Cancelling it undoes it in the company system.")
                HrReason(reason) { reason = it }
                OutlineButton("${step.button} with your fingerprint", {
                    submit(change(HrWrites.LEAVE_CANCEL, step.button, HrWrites.cancelArgs(job.row, reason), "${step.button}: ${job.row.title} of $who, ${job.row.line}."), Presence.reasonProblem(reason))
                }, danger = true)
            }
        }
        is HrJob.OnDay -> {
            var status by remember(job) { mutableStateOf<String?>(null) }
            page("${HrStep.CORRECT.button}: $who", HrWrites.CORRECT, { it["name"] == job.row.name }) { submit ->
                Text("${job.row.title}: ${job.row.line}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                SectionHeader("The right status")
                for (each in HrWrites.corrections(job.row)) Choice(each, status == each, { status = each })
                Text(HrWrites.FIELD_WORKERS, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                HrReason(reason) { reason = it }
                MainButton("Correct with your fingerprint", {
                    val args = HrWrites.correctArgs(job.row, status, reason)
                    submit(
                        change(HrWrites.CORRECT, HrStep.CORRECT.button, args, "Correct ${job.row.title} of $who to $status."),
                        if (status == null) "Choose the right status." else Presence.reasonProblem(reason),
                    )
                })
            }
        }
    }
}
