package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import com.example.erp.core.After
import com.example.erp.core.Attendance
import com.example.erp.core.AttendanceRefusal
import com.example.erp.core.EntryPage
import com.example.erp.core.EntryState
import com.example.erp.core.Format
import com.example.erp.core.MarkForm
import com.example.erp.core.Outcome
import com.example.erp.core.PlaceRead
import com.example.erp.core.SentRecord
import com.example.erp.core.TeamFacts
import com.example.erp.core.TeamSheet
import com.example.erp.core.TeamSite
import com.example.erp.core.TeamWorker
import com.example.erp.core.WorkerAction

/** Reading one entry and its photo, asked for only when the person opens them. */
class EntryPages(
    /** `entry`: the page, or null when it could not be loaded (no connection, not allowed, unreadable). */
    val entry: (name: String, done: (EntryPage?) -> Unit) -> Unit,
    /** `entry_photo`: the picture, or null when it could not be loaded. It is never stored on the phone. */
    val photo: (name: String, done: (ImageBitmap?) -> Unit) -> Unit,
)

private enum class TeamView { LIST, MARK, SEND, SENT, ENTRY, RECORDS }

private fun stateLine(state: EntryState) = when (state) {
    EntryState.NOT_RECORDED -> "Not marked yet."
    EntryState.DRAFT -> "Saved as a draft. Not sent yet."
    EntryState.WITH_ENGINEER -> "With the engineer, who checks it first."
    EntryState.SUBMITTED, EntryState.VERIFIED -> "With the approver."
    EntryState.APPROVED -> "Approved."
    EntryState.RETURNED -> "Returned to correct."
    EntryState.REJECTED -> "Rejected."
    EntryState.UNKNOWN -> "The server gave a state this app does not know. Nothing can be done with it here."
}

/**
 * My team: the workers the server lists for the site and the shift it names, each marked by hand (present with a
 * photo where the site wants one, or absent with a reason; the work mode for a worker who needs a machine), the
 * counts, "Send for approval", my sent records and an entry's page with its photo on request. Workers without a
 * phone are simply workers of the team. Built in: a worker is offered only what the server's `can` fields allow
 * (a worker of another team, an entry another supervisor made and the person's own record are shown and cannot be
 * marked); a mark is a draft and is not signed; sending is for other people, so it is always signed with the
 * fingerprint, once for the whole sheet (A7), and where each entry went is the server's answer (the engineer where
 * the site has that check, otherwise the approver); a returned entry can be corrected while the server allows it,
 * a rejected one never. Every save carries its request ID; a mark that got no answer is locked to "Try again" and
 * "Discard". Without a connection nothing is marked or sent. Tablet (wide): the team on the left, the worker or the
 * entry on the right.
 */
@Composable
fun TeamScreen(facts: TeamFacts, actions: AttendanceActions, pages: EntryPages, onLeave: () -> Unit, draft: AttendanceDraft = remember { AttendanceDraft() }) {
    var siteName by rememberSaveable { mutableStateOf<String?>(null) }
    var view by rememberSaveable { mutableStateOf(TeamView.LIST) }
    var openWorker by rememberSaveable { mutableStateOf<String?>(null) }
    var openEntry by rememberSaveable { mutableStateOf<String?>(null) }
    var entryFromRecords by rememberSaveable { mutableStateOf(false) }
    var onlyOpen by rememberSaveable { mutableStateOf(false) }
    // What the person types stays in memory only.
    var search by remember { mutableStateOf("") }
    var note by remember { mutableStateOf<String?>(null) }
    var sentLines by remember { mutableStateOf(emptyList<Pair<StatusKind, String>>()) }
    var refusal by remember { mutableStateOf<AttendanceRefusal?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    var place by remember { mutableStateOf<PlaceRead?>(null) }
    // What the person filled in for the open worker. In memory only; the photo too.
    var form by remember { mutableStateOf(MarkForm()) }
    var photo by remember { mutableStateOf<String?>(null) }

    val sites = facts.sites.orEmpty()
    val site = sites.firstOrNull { it.name == siteName } ?: sites.firstOrNull()
    val sheet = site?.let { facts.teams[it.name] }
    val worker = sheet?.workers?.firstOrNull { it.employee == openWorker }

    fun readPlace() {
        place = null
        actions.place.read { place = it }
    }

    fun list() {
        view = TeamView.LIST
        openWorker = null
        openEntry = null
        refusal = null
        trouble = null
    }

    fun openMark(target: TeamWorker) {
        openWorker = target.employee
        form = MarkForm()
        photo = null
        refusal = null
        trouble = null
        view = TeamView.MARK
        readPlace()
    }

    fun send(request: Unsent, done: () -> Unit) {
        refusal = null
        sendOnce(
            draft, actions, request, sign = false, { sending = it }, { trouble = it },
            onRefused = { answer, code ->
                // A refused attempt is over: the corrected one is a new attempt for the same entry.
                draft.forget("capture|${request.key}")
                refusal = Attendance.refusal(code, answer.sentence, site?.label).let { if (it.after == After.BACK) it.copy(after = After.REFRESH) else it }
            },
            onDone = {
                draft.forget("capture|${request.key}")
                done()
            },
        )
    }

    fun saveMark(at: TeamSite, shift: String, team: TeamSheet, target: TeamWorker) {
        val fix = place as? PlaceRead.Fix ?: return
        val key = "mark|${at.name}|$shift|${team.attendanceDate}|${target.employee}"
        val id = draft.id(key)
        val fields = Attendance.markFields(at.name, shift, target, form, fix, photo, id, draft.id("capture|$key"), facts.clockOffsetS)
        val what = "${target.employeeName}: ${if (form.present == true) "present" else "absent"}, ${at.label}"
        send(Unsent(key, id, "Mark attendance", Attendance.SAVE_CAPTURE, Attendance.payload(fields), what)) {
            note = "Saved for ${target.employeeName} as a draft. Not sent yet."
            val next = Attendance.nextToMark(team, target.employee, facts.employee)
            if (next != null) openMark(next) else list()
        }
    }

    /** Each draft is sent on its own, with its own request ID; one refusal does not stop the rest. */
    fun sendSheet(at: TeamSite, team: TeamSheet) {
        val drafts = Attendance.sendable(team)
        val shift = Attendance.shiftLine(at.shifts, at.shiftNow).orEmpty()
        trouble = null
        actions.sign("Send ${entries(drafts.size)} for approval: ${at.label}, $shift") answered@{ signed, why ->
            if (!signed) {
                trouble = why ?: "Not signed. Nothing was sent."
                return@answered
            }
            sending = true
            val lines = mutableListOf<Pair<StatusKind, String>>()
            fun step(index: Int) {
                val target = drafts.getOrNull(index)
                val entry = target?.entry
                if (target == null || entry == null) {
                    sending = false
                    sentLines = lines.toList()
                    view = TeamView.SENT
                    actions.refresh()
                    return
                }
                val key = "submit|$entry"
                val id = draft.id(key)
                actions.save(id, "Send attendance", Attendance.SUBMIT, Attendance.submitArgs(entry, id)) { answer, _ ->
                    lines += when (answer.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            draft.answered(key, accepted = true)
                            val (tone, words) = Attendance.sent(answer.fields["state"])
                            attendanceKind(tone) to "${target.employeeName}: $words."
                        }
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED ->
                            StatusKind.NONE to "${target.employeeName}: no answer came, so it may have been sent. Sending again is the same request and cannot send it twice."
                        Outcome.REFUSED, Outcome.NOT_ALLOWED, Outcome.NOT_SIGNED_IN -> {
                            draft.answered(key, accepted = false)
                            StatusKind.BAD to "${target.employeeName}: not sent. ${answer.sentence} It stays a draft."
                        }
                    }
                    step(index + 1)
                }
            }
            step(0)
        }
    }

    val unanswered = draft.unanswered
    if (unanswered != null) {
        BackHandler(onBack = onLeave)
        UnansweredView(
            unanswered, trouble, sending, facts.online, signed = false, checkWhere = "the team list", onBack = onLeave,
            onRetry = { send(unanswered) { note = "Saved as a draft. Not sent yet."; list() } },
            onDiscard = {
                draft.forget("capture|${unanswered.key}")
                draft.discard()
                note = "Discarded on this phone. The first save may already be on the server: the team list shows it after a refresh."
                actions.refresh()
                list()
            },
        )
        return
    }

    val listPage = @Composable { showNote: Boolean ->
        TeamList(
            facts, site, sheet, onlyOpen, search, note.takeIf { showNote }, onBack = onLeave, onSite = { siteName = it; note = null }, onOnlyOpen = { onlyOpen = it }, onSearch = { search = it },
            onRefresh = { note = null; actions.refresh() },
            onWorker = { target, action ->
                note = null
                if (action == WorkerAction.OPEN) {
                    openEntry = target.entry
                    entryFromRecords = false
                    view = TeamView.ENTRY
                } else openMark(target)
            },
            onSend = { trouble = null; view = TeamView.SEND }, onRecords = { view = TeamView.RECORDS },
        )
    }
    val shift = site?.shiftNow
    val entryName = openEntry

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val detail: (@Composable () -> Unit)? = when {
            view == TeamView.MARK && site != null && sheet != null && shift != null && worker != null -> ({
                MarkView(
                    worker, site, facts.records.orEmpty().firstOrNull { it.name == worker.entry }, form, photo, place, facts.online, note, wide, trouble, refusal, sending, actions,
                    onForm = { form = it }, onPhoto = { photo = it }, onRead = ::readPlace, onBack = ::list, onRefresh = { actions.refresh(); list() },
                    onSave = { saveMark(site, shift, sheet, worker) },
                )
            })
            view == TeamView.ENTRY && entryName != null -> ({
                val back = { if (entryFromRecords) { view = TeamView.RECORDS; openEntry = null } else list() }
                EntryView(entryName, pages, sites, sheet?.workers?.firstOrNull { it.entry == entryName && Attendance.workerAction(it, facts.employee).first == WorkerAction.CHANGE }, wide, onBack = back, onCorrect = ::openMark)
            })
            else -> null
        }
        when {
            detail != null && wide -> {
                BackHandler(onBack = ::list)
                Row(Modifier.fillMaxSize(), horizontalArrangement = Arrangement.spacedBy(Look.Gap)) {
                    Box(Modifier.weight(1f)) { listPage(false) }
                    Box(Modifier.weight(1f)) { detail() }
                }
            }
            detail != null -> {
                BackHandler(onBack = ::list)
                detail()
            }
            view == TeamView.SEND && site != null && sheet != null -> {
                BackHandler(onBack = ::list)
                SendView(site, sheet, facts.online, trouble, sending, onBack = ::list, onSend = { sendSheet(site, sheet) })
            }
            view == TeamView.SENT -> {
                BackHandler(onBack = ::list)
                AttendancePage {
                    TopBar(onBack = ::list)
                    Text("Sent for approval", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                    for ((kind, words) in sentLines) Notice(kind, words)
                    OutlineButton("Back to the team", ::list)
                }
            }
            view == TeamView.RECORDS -> {
                BackHandler(onBack = ::list)
                RecordsView(facts.records, sites, onBack = ::list, onOpen = { openEntry = it; entryFromRecords = true; view = TeamView.ENTRY })
            }
            else -> {
                BackHandler(onBack = onLeave)
                listPage(true)
            }
        }
    }
}

private fun entries(count: Int) = if (count == 1) "1 entry" else "$count entries"

@Composable
private fun TeamList(
    facts: TeamFacts, site: TeamSite?, sheet: TeamSheet?, onlyOpen: Boolean, search: String, note: String?, onBack: () -> Unit, onSite: (String) -> Unit, onSearch: (String) -> Unit,
    onOnlyOpen: (Boolean) -> Unit, onRefresh: () -> Unit, onWorker: (TeamWorker, WorkerAction) -> Unit, onSend: () -> Unit, onRecords: () -> Unit,
) = AttendancePage {
    TopBar(onBack = onBack)
    Text("My team", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!facts.online) Notice(StatusKind.NONE, NO_CONNECTION_NOW)
    if (note != null) Notice(if (note.startsWith("Discarded")) StatusKind.WARN else StatusKind.OK, note)
    val sites = facts.sites
    when {
        sites == null -> {
            Status(StatusKind.BAD, "Your sites could not be loaded.")
            OutlineButton("Refresh", onRefresh)
        }
        site == null -> Notice(StatusKind.INFO, "You have no team to mark. Your site and your team appear here when the attendance manager adds you.")
        else -> {
            if (sites.size > 1) {
                Eyebrow("Site")
                for (choice in sites) Choice(choice.label, choice.name == site.name, { onSite(choice.name) })
            }
            val shift = Attendance.shiftLine(site.shifts, site.shiftNow)
            when {
                shift == null -> Notice(StatusKind.WARN, "${site.label} has no shift running now, so nobody can be marked. Ask the attendance manager.")
                sheet == null -> {
                    Status(StatusKind.BAD, "The team could not be loaded.")
                    OutlineButton("Refresh", onRefresh)
                }
                else -> {
                    val counts = Attendance.counts(sheet)
                    Panel {
                        Text(site.label, style = MaterialTheme.typography.titleMedium)
                        Text(shift, style = MaterialTheme.typography.bodyLarge)
                        Text("Marked ${counts.marked} of ${counts.total}" + sheet.attendanceDate?.let { " for ${Format.date(it)}" }.orEmpty() + ". Sent: ${counts.sent}.", style = MaterialTheme.typography.bodyLarge)
                        if (sheet.truncated) Text("Only the first ${sheet.workers.size} of ${sheet.total} workers are shown here. The others are marked on the web desk.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    }
                    SwitchRow("Only those still to mark", "Hides the workers who are marked already.", onlyOpen, onOnlyOpen)
                    OutlinedTextField(search, onSearch, Modifier.fillMaxWidth(), label = { Text("Find a worker by name or ID") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
                    val rows = Attendance.find(sheet.workers, search).filter { !onlyOpen || EntryState.of(it.state) == EntryState.NOT_RECORDED }
                    if (rows.isEmpty()) Text(
                        when {
                            sheet.workers.isEmpty() -> "Nobody is on your team for this shift."
                            search.isNotBlank() -> "Nobody on this list matches \"${search.trim()}\"."
                            else -> "Everyone is marked."
                        },
                        style = MaterialTheme.typography.bodyLarge, color = Look.Muted,
                    )
                    for (row in rows) {
                        val state = EntryState.of(row.state)
                        val (action, why) = Attendance.workerAction(row, facts.employee)
                        val line = listOfNotNull(row.designation, "needs a machine".takeIf { row.machineRequired }, why).joinToString(" · ")
                        // Marking and changing need a connection; looking at an entry is tried in any case.
                        val tap = action?.takeIf { facts.online || it == WorkerAction.OPEN }
                        RowCard(R.drawable.ic_person, row.employeeName, line, pill = attendanceKind(state.tone) to state.word, onClick = tap?.let { { onWorker(row, it) } })
                    }
                    when {
                        counts.toSend == 0 -> Text("Nothing to send: none of your drafts is waiting.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                        // Nothing is offered that cannot be sent now.
                        !facts.online -> Unit
                        else -> MainButton("Send ${counts.toSend} for approval", onSend, forward = true)
                    }
                    OutlineButton("Refresh", onRefresh)
                }
            }
        }
    }
    OutlineButton("My sent records", onRecords)
}

@Composable
private fun MarkView(
    worker: TeamWorker, site: TeamSite, record: SentRecord?, form: MarkForm, photo: String?, place: PlaceRead?, online: Boolean, note: String?, wide: Boolean, trouble: String?, refusal: AttendanceRefusal?, sending: Boolean,
    actions: AttendanceActions, onForm: (MarkForm) -> Unit, onPhoto: (String?) -> Unit, onRead: () -> Unit, onBack: () -> Unit, onRefresh: () -> Unit, onSave: () -> Unit,
) = AttendancePage {
    var noPhoto by remember(worker.employee) { mutableStateOf(false) }
    val state = EntryState.of(worker.state)
    // Beside the list (tablet) the way back is the list's; here "Do not save" closes the worker.
    TopBar(onBack = onBack.takeIf { !wide })
    if (note != null) Notice(StatusKind.OK, note)
    Text(worker.employeeName, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text(listOfNotNull(worker.designation, site.label).joinToString(", "), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    if (worker.entry != null) Status(attendanceKind(state.tone), stateLine(state))
    if (state == EntryState.RETURNED) record?.reviewRemarks?.let { Notice(StatusKind.WARN, "Returned to correct. Reason: $it") }

    Eyebrow("Today")
    Choice("Present", form.present == true, { onForm(form.copy(present = true)) })
    Choice("Absent", form.present == false, { onForm(form.copy(present = false)) })
    if (form.present == true) {
        if (worker.machineRequired) {
            Eyebrow("Machine")
            Choice("Operating a machine", form.operating == true, { onForm(form.copy(operating = true)) })
            Choice("Standby", form.operating == false, { onForm(form.copy(operating = false, asset = null)) })
            if (form.operating == true) {
                if (site.assets.isEmpty()) Status(StatusKind.WARN, "This site has no machines listed. Ask the attendance manager.")
                for (asset in site.assets) Choice(asset.label, form.asset == asset.name, { onForm(form.copy(asset = asset.name)) })
            }
        }
        Eyebrow("Photo")
        Status(
            if (photo != null) StatusKind.OK else StatusKind.INFO,
            when {
                photo != null -> "Photo taken. It goes with the save."
                worker.entry != null -> "The entry keeps its photo unless a new one is taken."
                site.photoForPresent -> "This site wants a photo of a present worker."
                else -> "A photo is not needed at this site."
            },
        )
        OutlineButton(if (photo == null) "Take the worker's photo" else "Take the photo again", { actions.photo.take(false) { taken -> if (taken == null) noPhoto = true else { onPhoto(taken); noPhoto = false } } })
        if (noPhoto) Status(StatusKind.WARN, "No photo was taken.")
    }
    if (form.present != null) ReasonField(form.remarks, { onForm(form.copy(remarks = it.take(Attendance.MAX_REMARKS))) }, if (form.present == false) "Reason for the absence (needed)" else "Remarks (optional)")
    PlacePart(site.fence, site.label, place, actions, onRead)
    if (place is PlaceRead.Fix && !place.mock && site.fence == null) Text("The server checks the place against the site.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

    val problem = Attendance.markProblem(form, worker, site, place, photo != null)
    if (trouble != null) Notice(StatusKind.BAD, trouble)
    if (refusal != null) {
        Notice(StatusKind.BAD, refusal.sentence)
        if (refusal.after == After.REFRESH) OutlineButton("Refresh the team", onRefresh)
        if (refusal.after == After.PHONE_SETTINGS && actions.phoneSettings != null) OutlineButton("Phone settings", actions.phoneSettings)
    }
    when {
        sending -> Status(StatusKind.WAIT, SENDING)
        !online -> Notice(StatusKind.NONE, NO_CONNECTION_NOW)
        problem != null -> Status(StatusKind.INFO, problem)
        // Save exists only when the mark may be sent. It is a draft: sending the sheet is the signed step.
        else -> MainButton("Save as a draft", onSave)
    }
    OutlineButton("Do not save", onBack)
}

@Composable
private fun SendView(site: TeamSite, sheet: TeamSheet, online: Boolean, trouble: String?, sending: Boolean, onBack: () -> Unit, onSend: () -> Unit) = AttendancePage {
    val drafts = Attendance.sendable(sheet)
    val open = sheet.workers.count { EntryState.of(it.state) == EntryState.NOT_RECORDED }
    TopBar(onBack = onBack)
    Text("Send for approval", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text("${entries(drafts.size)}: ${site.label}, ${Attendance.shiftLine(site.shifts, site.shiftNow).orEmpty()}", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    Panel { for (worker in drafts) Text(worker.employeeName, style = MaterialTheme.typography.bodyLarge) }
    if (open > 0) Notice(StatusKind.INFO, (if (open == 1) "1 worker is" else "$open workers are") + " not marked yet. They can be sent later.")
    Notice(StatusKind.INFO, "The server decides where each entry goes: to the engineer where the site has that check, otherwise to the approver. A sent entry can no longer be changed here.")
    if (trouble != null) Notice(StatusKind.BAD, trouble)
    when {
        sending -> Status(StatusKind.WAIT, SENDING)
        // Nothing is signed that cannot be sent now.
        !online -> Notice(StatusKind.NONE, NO_CONNECTION_NOW)
        drafts.isEmpty() -> Status(StatusKind.INFO, "None of your drafts is waiting any more.")
        else -> MainButton("Send with your fingerprint", onSend)
    }
    OutlineButton("Do not send", onBack)
}

@Composable
private fun RecordsView(records: List<SentRecord>?, sites: List<TeamSite>, onBack: () -> Unit, onOpen: (String) -> Unit) = AttendancePage {
    TopBar(onBack = onBack)
    Text("My sent records", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    when {
        records == null -> Status(StatusKind.BAD, "Your records could not be loaded.")
        records.isEmpty() -> Text("You have recorded nobody yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> for (record in records) {
            val state = EntryState.of(record.state)
            val line = listOfNotNull(
                Format.date(record.attendanceDate), sites.firstOrNull { it.name == record.site }?.label ?: record.site,
                record.reviewRemarks?.takeIf { state == EntryState.RETURNED || state == EntryState.REJECTED }?.let { "reason: ${Format.short(it, 120)}" },
            ).joinToString(" · ")
            RowCard(R.drawable.ic_person, record.employeeName, line, pill = attendanceKind(state.tone) to state.word, onClick = { onOpen(record.name) })
        }
    }
}

/** One entry as the server has it. [editable]: today's team row of this entry, when the server lets the person change it. */
@Composable
private fun EntryView(name: String, pages: EntryPages, sites: List<TeamSite>, editable: TeamWorker?, wide: Boolean, onBack: () -> Unit, onCorrect: (TeamWorker) -> Unit) = AttendancePage {
    var page by remember(name) { mutableStateOf<EntryPage?>(null) }
    var loaded by remember(name) { mutableStateOf(false) }
    // The picture lives only while this page is open.
    var picture by remember(name) { mutableStateOf<ImageBitmap?>(null) }
    var pictureAsked by remember(name) { mutableStateOf(false) }
    var pictureFailed by remember(name) { mutableStateOf(false) }
    LaunchedEffect(name) {
        pages.entry(name) {
            page = it
            loaded = true
        }
    }
    TopBar(onBack = onBack.takeIf { !wide })
    val entry = page
    when {
        !loaded -> Status(StatusKind.WAIT, "Loading the entry.")
        entry == null -> {
            Text("Entry", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Status(StatusKind.BAD, "This entry could not be loaded.")
            OutlineButton("Back", onBack)
        }
        else -> {
            val state = EntryState.of(entry.state)
            Text(entry.employeeName, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text("${Format.date(entry.attendanceDate)}, ${sites.firstOrNull { it.name == entry.site }?.label ?: entry.site}", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            Status(attendanceKind(state.tone), stateLine(state))
            Panel {
                for (line in listOfNotNull(
                    entry.status?.let { "Marked: ${it.lowercase()}" },
                    entry.workMode?.takeIf { it != Attendance.NOT_APPLICABLE }?.let { "Machine: ${it.lowercase()}" + entry.asset?.let { asset -> ", $asset" }.orEmpty() },
                    entry.capturedAt?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" },
                    entry.checkInTime?.let { "In: ${Attendance.clock(it)}" },
                    entry.checkOutTime?.let { "Out: ${Attendance.clock(it)}" },
                    "No location was recorded.".takeIf { entry.locationMissing },
                    entry.remarks?.let { "Remarks: $it" },
                )) Text(line, style = MaterialTheme.typography.bodyLarge)
            }
            entry.reviewRemarks?.takeIf { state == EntryState.RETURNED || state == EntryState.REJECTED }?.let {
                Eyebrow("Reason given")
                Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
            }
            when {
                state == EntryState.REJECTED -> Text("A rejection is final. The day is not counted for this worker, and nothing can be changed here.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                editable != null -> OutlineButton(if (state == EntryState.RETURNED) "Correct this entry" else "Change this entry", { onCorrect(editable) })
                state == EntryState.RETURNED -> Text("This entry is not in today's team list, so it cannot be corrected from here.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                else -> Unit
            }
            Eyebrow("Photo")
            val shown = picture
            when {
                !entry.hasPhoto -> Text("This entry has no photo.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                shown != null -> Image(shown, contentDescription = "The photo of this entry", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
                else -> {
                    if (pictureFailed) Status(StatusKind.BAD, "The photo could not be loaded.")
                    if (pictureAsked && !pictureFailed) Status(StatusKind.WAIT, "Loading the photo.")
                    else OutlineButton("Show the photo", {
                        pictureAsked = true
                        pictureFailed = false
                        pages.photo(name) { loadedPicture ->
                            picture = loadedPicture
                            pictureFailed = loadedPicture == null
                        }
                    })
                }
            }
        }
    }
    if (wide) OutlineButton("Close", onBack)
}
