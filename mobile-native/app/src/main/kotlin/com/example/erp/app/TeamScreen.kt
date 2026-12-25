package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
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
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.AttendanceRefusal
import com.example.erp.core.Doing
import com.example.erp.core.EntryPage
import com.example.erp.core.Capture
import com.example.erp.core.EntryState
import com.example.erp.core.FaceIdentify
import com.example.erp.core.FaceMark
import com.example.erp.core.FacePerson
import com.example.erp.core.FaceRegistration
import com.example.erp.core.FacePicks
import com.example.erp.core.Format
import com.example.erp.core.HeldMatch
import com.example.erp.core.MarkForm
import com.example.erp.core.MarkRow
import com.example.erp.core.MarkState
import com.example.erp.core.TeamOffline
import com.example.erp.core.Outcome
import com.example.erp.core.PlaceRead
import com.example.erp.core.Recovery
import com.example.erp.core.SentRecord
import com.example.erp.core.TeamFacts
import com.example.erp.core.TeamSheet
import com.example.erp.core.TeamSite
import com.example.erp.core.TeamWorker
import com.example.erp.core.WorkerAction
import com.example.erp.core.WorkerFace

/** Reading one entry and its photo, asked for only when the person opens them. */
class EntryPages(
    /** `entry`: the page, or null when it could not be loaded (no connection, not allowed, unreadable). */
    val entry: (name: String, done: (EntryPage?) -> Unit) -> Unit,
    /** `entry_photo`: the picture, or null when it could not be loaded. It is never stored on the phone. */
    val photo: (name: String, done: (ImageBitmap?) -> Unit) -> Unit,
)

/**
 * Face marking for the person signed in (P155; production plan, rule 5): given only when their roles allow face work
 * (core `Access`: supervisors, engineers, HR, the admin; never a project manager) AND the face files are on this
 * phone; null otherwise, and then nobody is marked here. [face]: a worker's face on this phone.
 */
class TeamFaces(
    val face: (employee: String) -> WorkerFace,
    /** The saved hand marks of a worker, as times (K15). */
    val handMarks: (employee: String) -> List<Long> = { emptyList() },
    /** A hand mark was saved for this worker. */
    val handMarked: (employee: String) -> Unit = {},
    /** The workers' faces as `face_people` says, read-only, with `removed[]` (P159); empty until read. */
    val people: List<FacePerson> = emptyList(),
    /**
     * Asks `face_reregistration_request` for one worker with a reason (the worker's own supervisor or engineer, API.md);
     * [done] gets the sentence to show. Null: not wired here.
     */
    val reregister: ((employee: String, reason: String, done: (String) -> Unit) -> Unit)? = null,
    /** Marking without signal (X rows), where it is wired; null: without signal nobody is marked here. */
    val offline: OfflineMarks? = null,
)

/**
 * Team marking without signal (core `TeamOffline`, X rows; plan of 6 Dec 2026), as the phone's face part has it now:
 * read off the main thread by whoever wires it (`PhoneFaces`, `TeamMarks`), handed to My team as plain values.
 */
class OfflineMarks(
    /** X8: a complete sync within `days_without_sync_stop`, by true times (`PhoneFaces.syncFresh`). */
    val fresh: Boolean,
    /** X6, X7: why the faces cannot be used without signal now (the lock's sentence), or null. */
    val closed: String?,
    /** X1-X3: the faces held on this phone for the face check, with the server's limits; null: none held. */
    val phone: HeldMatch?,
    /** The person's marks saved on this phone (waiting, checking, told), newest last (`TeamMarks.shown`). */
    val rows: List<MarkRow>,
    /** X1, X9, X10: keeps one mark; [done] gets whether it was kept and the sentence to show. */
    val keep: (OfflineMark, done: (kept: Boolean, words: String) -> Unit) -> Unit,
    /** The person read a told row (OK). */
    val dismiss: (captureId: String) -> Unit,
    /** X8: when not [fresh], the true reason (`PhoneFaces.stopWords`); null: the days' sentence (FacePicks.stopWords). */
    val stop: String? = null,
)

/** One mark My team hands over to be kept without signal: who, where, the photo matched on, how and the session's failed checks. */
class OfflineMark(
    val worker: TeamWorker, val site: String, val shift: String, val photo: String, val place: PlaceRead.Fix, val mark: FaceMark,
    /** Each failed check of the session, on the phone's clock ([CaptureRun.failedAt]). */
    val failedAt: Map<String, java.time.LocalDateTime>,
)

private fun markKind(state: MarkState) = when (state) {
    MarkState.WAITING, MarkState.CHECKING -> StatusKind.WAIT
    MarkState.RECORDED -> StatusKind.OK
    MarkState.WITH_PM -> StatusKind.WARN
    MarkState.NOT_RECORDED -> StatusKind.BAD
}

private enum class TeamView { LIST, MARK, SEND, SENT, ENTRY, RECORDS }

/**
 * A rejected entry in one line (walk F4). No reason and no name: a rejection shows no reason (P155), and the server's
 * `entry` names nobody who rejected.
 */
private const val REJECTED_LINE = com.example.erp.core.Approvals.REJECTED

private fun stateLine(state: EntryState, halfDay: Boolean?) = when (state) {
    EntryState.NOT_RECORDED -> "Not marked yet."
    EntryState.DRAFT -> "Saved as a draft. Not sent yet."
    EntryState.WITH_ENGINEER -> "With the engineer, who checks it first."
    EntryState.SUBMITTED, EntryState.VERIFIED -> "Waiting for approval."
    EntryState.APPROVED -> "Approved."
    // No return for correction (P155): an older returned entry reads as rejected.
    EntryState.RETURNED, EntryState.REJECTED -> REJECTED_LINE
    EntryState.CANCELLED -> com.example.erp.core.ApprovedDays.teamLine(halfDay)
    EntryState.UNKNOWN -> "The answer has a state this app does not know. Nothing can be done with it here."
}

/**
 * My team: the workers the server lists for the site and the shift it names, each marked by face (present with the
 * photo the face check accepted, or absent with a reason; the work mode for a worker who needs a machine), the
 * counts, "Send for approval", my sent records and an entry's page with its photo on request. Workers without a
 * phone are simply workers of the team. Built in: a worker is offered only what the server's `can` fields allow
 * (a worker of another team, an entry another supervisor made and the person's own record are shown and cannot be
 * marked); a mark is a draft and is not signed; sending is for other people, so it is always signed with the
 * fingerprint, once for the whole sheet (A7), and where each entry went is the server's answer (the engineer where
 * the site has that check, otherwise the approver); a rejected entry (and an older returned one) is final: there is
 * no return for correction (P155). Every save carries its request ID; a mark that got no answer, or that a pause or a
 * slow-down held, is kept in the outbox under its capture ID and sent by itself (b90, cleanup 3.55); only where the outbox
 * cannot take it is it locked to "Try again" and "Discard". Without a connection nothing is sent now. Tablet (wide): the team on the left, the worker or the
 * entry on the right.
 *
 * Always by face (P155): "Mark by face" and "Faces of the team" (which opens [openFaces], the server's Faces screen,
 * the same as under More; walk F1) only with [faces] and only at a site where the person
 * is the supervisor or the engineer; an unregistered worker, or one whose first registration waits for the PM, is never
 * marked; marking by hand (a pick included) only after the failed face checks of one capture session, and it waits
 * for the PM; a phone past `days_without_sync_stop` marks nobody. Every site is face-only for the team (MD, 1 Dec).
 */
@Composable
fun TeamScreen(
    facts: TeamFacts, actions: AttendanceActions, pages: EntryPages, onLeave: () -> Unit, draft: AttendanceDraft = remember { AttendanceDraft() },
    faces: TeamFaces? = null, settings: AppSettings = SettingsInUse.now,
    /** Opens Faces of the team; null: not offered here. */
    openFaces: (() -> Unit)? = null,
    /** Start on "My sent records" (a Cockpit card, walk F5). */
    records: Boolean = false,
) {
    var siteName by rememberSaveable { mutableStateOf<String?>(null) }
    var view by rememberSaveable { mutableStateOf(if (records) TeamView.RECORDS else TeamView.LIST) }
    var openWorker by rememberSaveable { mutableStateOf<String?>(null) }
    var openEntry by rememberSaveable { mutableStateOf<String?>(null) }
    var entryFromRecords by rememberSaveable { mutableStateOf(false) }
    var onlyOpen by rememberSaveable { mutableStateOf(false) }
    // What the person types stays in memory only.
    var search by remember { mutableStateOf("") }
    var note by remember { mutableStateOf<String?>(null) }
    // How [note] is shown: WARN after a discard, else OK. Set with every note, never read from its words.
    var noteKind by remember { mutableStateOf(StatusKind.OK) }
    var sentLines by remember { mutableStateOf(emptyList<Pair<StatusKind, String>>()) }
    var refusal by remember { mutableStateOf<AttendanceRefusal?>(null) }
    var trouble by remember { mutableStateOf<String?>(null) }
    var sending by remember { mutableStateOf(false) }
    // b78: the app's fingerprint question for the sheet is open; a page left closes it.
    var asking by remember { mutableStateOf(false) }
    DisposableEffect(Unit) { onDispose { FingerprintQuestion.left(asking) } }
    var place by remember { mutableStateOf<PlaceRead?>(null) }
    // What the person filled in for the open worker. In memory only; the photo too.
    var form by remember { mutableStateOf(MarkForm()) }
    var photo by remember { mutableStateOf<String?>(null) }
    // How the face check chose the worker in [photo] (by face, or a hand mark with its failed attempt IDs).
    var faceMark by remember { mutableStateOf<FaceMark?>(null) }
    // The capture session (P155): one person, ended by a recognition or by moving to the next person.
    val run = remember { CaptureRun() }

    val sites = facts.sites.orEmpty()
    val site = sites.firstOrNull { it.name == siteName } ?: sites.firstOrNull()
    val sheet = site?.let { facts.teams[it.name] }
    val worker = sheet?.workers?.firstOrNull { it.employee == openWorker }
    // Face work at this site: the person supervises or checks it (never only a PM there), with the face files.
    val siteFaces = faces?.takeIf { facts.marks && site != null && (site.supervisor || site.verifier) }
    // Every site is face-only for the team (P155; MD, 1 Dec: no switch turns it off, T29).
    // Without signal (X rows): marking from the faces held on this phone, where it is wired and open.
    val offline = siteFaces?.offline?.takeIf { !facts.online }
    // T26, X8: past the sync limit nobody is marked without signal, by face or by hand, on true times only
    // (PhoneFaces.syncFresh). With signal the server decides: nothing is stopped by the phone.
    val stopped = offline != null && !offline.fresh
    val offlineOpen = offline != null && offline.fresh && offline.closed == null && offline.phone != null
    // I10: a present worker is marked only through the server's face check, or without signal the phone's (X1).
    val notConnected = if (facts.online) actions.identify == null else !offlineOpen
    run.site = site?.name
    run.server = actions.identify.takeIf { facts.online }
    run.phone = offline?.phone.takeIf { offlineOpen }
    // The person's marks saved on this phone (shown with and without signal).
    val saved = siteFaces?.offline?.rows.orEmpty()
    // b90: the online marks the outbox holds (a lost answer, a pause, a slow-down), by the screen's key of each.
    val keptKeys = actions.outbox?.waiting.orEmpty().filter { it.method == Attendance.SAVE_CAPTURE }.map { it.key }.toSet()
    // b90: once the outbox let one go (sent, or told otherwise), the team is read again, so the row shows the server's state.
    var keptBefore by remember { mutableStateOf(emptySet<String>()) }
    LaunchedEffect(keptKeys) {
        if (!keptKeys.containsAll(keptBefore)) actions.refresh()
        keptBefore = keptKeys
    }
    fun waitsHere(at: TeamSite, team: TeamSheet, target: TeamWorker) = markKey(at.name, at.shiftNow, team.attendanceDate, target.employee) in keptKeys
    val markAction = { target: TeamWorker ->
        // X10: a worker saved on this phone for this site and shift, waiting or checking, is not marked twice.
        saved.firstOrNull { it.open && it.employee == target.employee && it.site == site?.name && it.shift == site?.shiftNow }?.let { null to it.words }
            // b90: nor one whose online mark waits in the outbox: it is sent by itself under its own ID.
            ?: (null to WAITING_TO_SEND).takeIf { site != null && sheet != null && waitsHere(site, sheet, target) }
            ?: Attendance.markAction(target, facts.employee, siteFaces?.face?.invoke(target.employee), stopped, facts.marks)
    }
    // Why this worker cannot be marked present here (P155), or null: the face part first, then the server path.
    // Without signal the cause is the signal (or the faces' lock), never "not set up" (opus review, 8 Dec).
    val notConnectedWords = if (facts.online) FaceIdentify.NOT_CONNECTED else offline?.closed ?: NO_CONNECTION_NOW
    val presentBlocked = { target: TeamWorker -> Attendance.presentBlocked(siteFaces?.face?.invoke(target.employee)) ?: notConnectedWords.takeIf { notConnected } }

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
        faceMark = null
        run.session = run.session.next(target.employee)
        refusal = null
        trouble = null
        view = TeamView.MARK
        readPlace()
    }

    /** [onward]: where the screen goes once the outbox took the mark (b90); [done]: once the server saved it. */
    fun send(request: Unsent, onward: () -> Unit, done: () -> Unit) {
        refusal = null
        // b90 (cleanup 3.55): kept in the outbox under its capture ID and sent by itself; the screen says so and goes on.
        val kept = { words: String ->
            draft.forget("capture|${request.key}")
            // T31 (Opus, b90): a hand mark kept here counts for K15 only once the outbox says it was saved (ServerTeamScreen).
            trouble = null
            noteKind = StatusKind.WAIT
            note = "${request.what}. $words"
            onward()
        }
        sendOnce(
            draft, actions, request, sign = false, { sending = it }, { trouble = it },
            onlineLimitMs = com.example.erp.core.Outbox.onlineLimitMs(settings.locationMaxAgeMinutes),
            // Only a pause brings words of its own (a slow-down none); a team mark's own sentences say "goes", never "sent".
            onKept = { words -> kept(if (words == null) KEPT_TEAM else PAUSED_TEAM) },
            onLostKept = { kept(LOST_KEPT) },
            onRefused = { answer, code ->
                // A refused attempt is over: the corrected one is a new attempt for the same entry.
                draft.forget("capture|${request.key}")
                refusal = Attendance.refusal(code, answer.sentence, site?.label, doing = Doing.MARK).let { if (it.after == After.BACK) it.copy(after = After.REFRESH) else it }
            },
            onDone = {
                draft.forget("capture|${request.key}")
                // T31: a new hand mark counts once for K15 when it is saved, also through "Try again".
                Attendance.handMarkedEmployee(request.args)?.let { siteFaces?.handMarked?.invoke(it) }
                done()
            },
        )
    }

    fun saveMark(at: TeamSite, shift: String, team: TeamSheet, target: TeamWorker) {
        val fix = place as? PlaceRead.Fix ?: return
        // O28 (S2), X9: a place older than `location_max_age_minutes` is read again before the mark is saved.
        if (Attendance.placeTooOld(fix, actions.now(), settings.locationMaxAgeMinutes)) { trouble = Attendance.PLACE_TOO_OLD; readPlace(); return }
        // T26: never past the sync limit, also for a mark opened before; said, never a silent tap.
        if (stopped) { trouble = offline?.stop ?: FacePicks.stopWords(settings.daysWithoutSyncStop); return }
        if (!facts.online) {
            // X1, X3: kept sealed on this phone, frozen, and sent by itself when there is signal. Present only (X11).
            val keep = offline?.keep?.takeIf { offlineOpen } ?: return
            val shot = photo ?: return
            val mark = faceMark ?: return
            sending = true
            keep(OfflineMark(target, at.name, shift, shot, fix, mark, run.failedAt.toMap())) { kept, words ->
                sending = false
                if (!kept) trouble = words
                else {
                    note = words
                    val next = Attendance.nextToMark(team, target.employee, facts.employee)?.takeIf { markAction(it).first == WorkerAction.MARK }
                    if (next != null) openMark(next) else list()
                }
            }
            return
        }
        val key = markKey(at.name, shift, team.attendanceDate, target.employee)
        val id = draft.id(key)
        val fields = Attendance.markFields(at.name, shift, target, form, fix, photo, id, draft.id("capture|$key"), facts.clockOffsetS, faceMark)
        val what = "${target.employeeName}: ${if (form.present == true) "present" else "absent"}, ${at.label}"
        val byHand = form.present == true && faceMark?.handMark == true
        // b90: the document (I7) is the worker's day here; the outbox keeps it under its capture ID.
        val onward = {
            val next = Attendance.nextToMark(team, target.employee, facts.employee)?.takeIf { markAction(it).first == WorkerAction.MARK }
            if (next != null) openMark(next) else list()
        }
        send(Unsent(key, id, "Mark attendance", Attendance.SAVE_CAPTURE, Attendance.payload(fields), what, doc = key, captureId = draft.id("capture|$key")), onward) {
            // K15 counts saved hand marks only (counted in send(), T31).
            val reregister = byHand && siteFaces != null && FacePicks.reregistrationDue(siteFaces.handMarks(target.employee), System.currentTimeMillis(), settings.handMarksBeforeReregistration, settings.faceCountWindowDays)
            noteKind = StatusKind.OK
            note = "Saved for ${target.employeeName} as a draft." + (if (byHand) " Marked by hand: waiting for the project manager." else "") + " Not sent yet." +
                (if (reregister) " " + reregisterWords(target.employeeName, settings.handMarksBeforeReregistration, settings.faceCountWindowDays) else "")
            onward()
        }
    }

    /** Each draft is sent on its own, with its own request ID; one refusal does not stop the rest. */
    fun sendSheet(at: TeamSite, team: TeamSheet) {
        // b90 (Opus, decided): an entry whose newer mark waits in the outbox is not sent, so older content never goes first.
        val (held, drafts) = Attendance.sendable(team).partition { waitsHere(at, team, it) }
        if (drafts.isEmpty()) { trouble = held.joinToString(" ") { heldForSend(it.employeeName) }; return }
        val shift = Attendance.shiftLine(at.shifts, at.shiftNow).orEmpty()
        trouble = null
        if (asking) return
        asking = true
        actions.sign("Send ${entries(drafts.size)} for approval: ${at.label}, $shift") answered@{ signed, why ->
            asking = false
            if (!signed) {
                trouble = why ?: "Not signed. Nothing was sent."
                return@answered
            }
            sending = true
            val lines = held.map { StatusKind.WAIT to heldForSend(it.employeeName) }.toMutableList()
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
                actions.save(id, "Send attendance", Attendance.SUBMIT, Attendance.submitArgs(entry, id)) { answer, code ->
                    lines += when (answer.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            draft.answered(key, accepted = true)
                            val (tone, words) = Attendance.sent(answer.fields["state"])
                            attendanceKind(tone) to "${target.employeeName}: $words."
                        }
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (answer.unsafe || answer.paused) StatusKind.NONE to "${target.employeeName}: ${answer.sentence}" else
                            StatusKind.NONE to "${target.employeeName}: no answer came, so it may have been sent. Sending again is the same request and cannot send it twice."
                        // P157: still being carried out: the ID is kept, so sending again is the same request.
                        Outcome.REFUSED, Outcome.NOT_ALLOWED, Outcome.NOT_SIGNED_IN -> if (code == "in_progress") {
                            StatusKind.NONE to "${target.employeeName}: ${com.example.erp.core.Requests.sentence(code)}"
                        } else {
                            draft.answered(key, accepted = false)
                            // An ID used for other content, or by someone else, is spent: the next send is a new request.
                            if (com.example.erp.core.Requests.newIdNeeded(code)) draft.forget(key)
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
    // b42: the place kept fresh by itself while a worker's mark is open.
    val placeNext = keepFindingPlace(place, site?.fence, site?.label.orEmpty(), actions.place, active = unanswered == null && view == TeamView.MARK && site != null) { place = it }
    if (unanswered != null) {
        BackHandler(onBack = onLeave)
        // b42: `request_status` asked by itself (a capture by its capture ID); once it arrived, it is settled, never sent twice.
        // Opus S3: a capture is asked by the `capture_id` it was sent with (its payload), else the draft's.
        val captureId = unanswered.args["payload"]?.let { runCatching { org.json.JSONObject(it).optString("capture_id").ifEmpty { null } }.getOrNull() }
        val lost = resolveLost(if (unanswered.method == Attendance.SAVE_CAPTURE) captureId ?: draft.id("capture|${unanswered.key}") else unanswered.id, sending, actions.status) {
            if (draft.unanswered === unanswered) {
                draft.forget("capture|${unanswered.key}")
                draft.answered(unanswered.key, accepted = true)
                // T31: a hand mark that arrived counts once, as through "Try again".
                Attendance.handMarkedEmployee(unanswered.args)?.let { siteFaces?.handMarked?.invoke(it) }
                trouble = null
                noteKind = StatusKind.OK
                note = Recovery.arrived("the team list")
                actions.refresh()
                list()
            }
        }
        UnansweredView(
            unanswered, trouble, sending, facts.online, signed = false, checkWhere = "the team list", onBack = onLeave, lost = lost,
            onRetry = { send(unanswered, ::list) { noteKind = StatusKind.OK; note = "Saved as a draft. Not sent yet."; list() } },
            onDiscard = {
                draft.forget("capture|${unanswered.key}")
                draft.discard()
                noteKind = StatusKind.WARN
                note = "Discarded on this phone. The first save may already have arrived: the team list shows it after a refresh."
                actions.refresh()
                list()
            },
        )
        return
    }

    // The workers the face check may find or the supervisor may pick: only those who may be marked present now.
    val team = sheet?.workers.orEmpty().filter { markAction(it).first == WorkerAction.MARK && presentBlocked(it) == null }.map { FaceWho(it.employee, it.employeeName) }
    val listPage = @Composable { showNote: Boolean ->
        TeamList(
            facts, site, sheet, onlyOpen, search, note.takeIf { showNote }, noteKind, markAction,
            if (stopped) offline?.stop ?: FacePicks.stopWords(settings.daysWithoutSyncStop) else offline?.closed, onBack = onLeave, onSite = { siteName = it; note = null }, onOnlyOpen = { onlyOpen = it }, onSearch = { search = it },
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
            onFace = if (siteFaces != null && !stopped && !notConnected && sheet != null && team.isNotEmpty()) ({
                note = null
                // Marking by face (MD, 30 Nov; P155): the phone recognises the worker, or, after the failed checks of
                // this capture session, the supervisor picks the name and the phone checks it (a hand mark, for the PM).
                // Accepted: that worker opens as present, with the photo. A new person: a new capture session.
                run.session = Capture()
                actions.photo.face(false, null, team, run) { shot ->
                    val verdict = shot?.verdict
                    val target = sheet.workers.firstOrNull { it.employee == verdict?.employee }
                    if (shot != null && verdict != null && verdict.accepted && target != null && markAction(target).first == WorkerAction.MARK && presentBlocked(target) == null) {
                        openMark(target)
                        form = MarkForm(present = true)
                        photo = shot.photo
                        faceMark = verdict.mark
                        noteKind = StatusKind.OK
                        note = verdict.words
                    } else if (verdict != null) {
                        // Nothing was recorded, so each of these is a warning, never OK.
                        noteKind = StatusKind.WARN
                        note = when {
                            // Recognised, but not one to mark here now (already marked, or oneself): nothing opens.
                            verdict.accepted && target != null -> "${target.employeeName} cannot be marked here now: already marked, or not yours to mark."
                            verdict.accepted -> "The person recognised is not on this team's list for this shift. Nothing was marked."
                            else -> verdict.words
                        }
                    }
                }
            }) else null,
            // P159: only where the person also registers faces (the site's HR Exec); supervisors and engineers mark.
            onFaces = if (siteFaces != null && sheet != null && openFaces != null && site.mayRegister) ({ note = null; openFaces() }) else null,
            notConnected = facts.online && notConnected && siteFaces != null,
            facePeople = siteFaces?.people.orEmpty(),
            offlineOpen = offlineOpen,
            saved = saved.filter { it.site == site?.name || it.site == TeamOffline.ANY_SITE },
            onDismiss = { siteFaces?.offline?.dismiss?.invoke(it) },
            onMore = actions.more,
        )
    }
    val shift = site?.shiftNow
    val entryName = openEntry

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val detail: (@Composable () -> Unit)? = when {
            view == TeamView.MARK && site != null && sheet != null && shift != null && worker != null -> ({
                MarkView(
                    worker, site, form, photo, place, facts.online, note, noteKind, wide, trouble, refusal, sending, actions, team, run, presentBlocked(worker), offlineOpen,
                    reregister = siteFaces?.reregister?.takeIf { siteFaces.face(worker.employee) == WorkerFace.REGISTERED && Attendance.mayAskReregistration(worker, facts.user, site) },
                    // A late answer for a worker no longer open (a tablet, Back) is dropped.
                    onForm = { form = it }, onPhoto = { who, shot, mark -> if (who == openWorker) { photo = shot; faceMark = mark } }, onRead = ::readPlace, onBack = ::list, onRefresh = { actions.refresh(); list() },
                    onSave = { saveMark(site, shift, sheet, worker) }, placeNext = placeNext,
                )
            })
            view == TeamView.ENTRY && entryName != null -> ({
                val back = { if (entryFromRecords) { view = TeamView.RECORDS; openEntry = null } else list() }
                EntryView(entryName, pages, sites, sheet?.workers?.firstOrNull { it.entry == entryName && markAction(it).first == WorkerAction.CHANGE }, wide, onBack = back, onChange = ::openMark)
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
                SendView(site, sheet, facts.online, trouble, sending, held = { waitsHere(site, sheet, it) }, onBack = ::list, onSend = { sendSheet(site, sheet) })
            }
            view == TeamView.SENT -> {
                BackHandler(onBack = ::list)
                AttendancePage {
                    TopBar(onBack = ::list)
                    Text("Sent for approval", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                    RefusalBuzz(sentLines.filter { it.first == StatusKind.BAD }.joinToString("\n") { it.second }.ifEmpty { null })
                    for ((kind, words) in sentLines) Notice(kind, words)
                    OutlineButton("Back to the team", ::list)
                }
            }
            view == TeamView.RECORDS -> {
                BackHandler(onBack = ::list)
                // Walk R9: the team's records only (the person's own are in My attendance), the newest day first.
                RecordsView(Attendance.sentRecords(facts.records, facts.employee), sites, onBack = ::list, onOpen = { openEntry = it; entryFromRecords = true; view = TeamView.ENTRY })
            }
            else -> {
                BackHandler(onBack = onLeave)
                listPage(true)
            }
        }
    }
}

/** The draft's key of one worker's mark for a site, a shift and a day (also the outbox's key and document, b90). */
internal fun markKey(site: String, shift: String?, day: java.time.LocalDate?, employee: String) = "mark|$site|$shift|$day|$employee"

/** b90: a worker whose online mark waits in the outbox (a draft: never "sent", Opus). */
internal const val WAITING_TO_SEND = "saved on this phone, not yet with the company system"

private const val GOES = "It goes to the company system by itself in the next few minutes while the app is open, only once."

/** b90 (cleanup 3.55): a team mark whose answer was lost, kept in the outbox; asked first, then it goes by itself. */
internal const val LOST_KEPT = "No answer came, so it is saved on this phone. $GOES"

/** b90: held by a slow-down. */
internal const val KEPT_TEAM = "Saved on this phone. $GOES"

/** b90, P216: tapped during a pause; only its place's minutes, so no more is promised. */
internal const val PAUSED_TEAM = "The company has paused this app for now. It is saved on this phone and goes to the company system by itself if the pause ends in the next few minutes, only once."

/** b90 (Opus, decided): "Send for approval" never sends an entry whose newer mark still waits on this phone. */
internal fun heldForSend(name: String) = "$name: waiting for a saved change of this worker. It can be sent for approval after it arrives."

/** K15: the line once a worker reached the hand marks before re-registration. */
/** [days]: the server's `face_count_window_days` (P310). */
internal fun reregisterWords(who: String, limit: Int, days: Int = SettingsInUse.now.faceCountWindowDays) = "$who has had $limit or more hand marks in $days days: the face must be registered again."

/** Walk R11: a search that finds nobody says so, with what was typed. */
internal fun noMatch(search: String) = "No worker matches \"${search.trim()}\"."

/** R6 (T33): "Show next 500" of a site's team, and what the search says while more pages are left. */
internal const val SHOW_NEXT = "Show next 500"
internal const val LOOK_FURTHER = "Not all workers are shown yet: tap \"$SHOW_NEXT\" to look further."
/** R6: the same without a connection (the button needs one): no pointer to a button that is not there. */
internal const val NOT_ALL_SHOWN = "Not all workers are shown yet; the rest can be read with a connection."

/** R6 (T33, T34): how many of the site's workers the list holds; an older server sends only its first 500. */
internal fun shownOf(sheet: TeamSheet) = "Showing ${sheet.workers.size} of ${sheet.total} workers."


/** One worker of the team list. */
@Composable
private fun TeamRow(row: TeamWorker, online: Boolean, offlineOpen: Boolean, markAction: (TeamWorker) -> Pair<WorkerAction?, String?>, facePeople: List<FacePerson>, onWorker: (TeamWorker, WorkerAction) -> Unit) {
    val state = EntryState.of(row.state)
    val (action, why) = markAction(row)
    // The face as the server says it (P159), read-only; a face that is not usable says so in [why] already.
    val face = facePeople.firstOrNull { it.employee == row.employee }?.takeIf { it.face == WorkerFace.REGISTERED }?.let { if (it.event == FaceRegistration.REPLACED) FaceRegistration.stateWords(it) else "face registered" }
    // Walk R13: the designation and the department each only when the server sends it; never a blank part.
    val line = listOfNotNull(row.designation, row.department?.takeIf { it != row.designation }, "needs a machine".takeIf { row.machineRequired }, "a team change waits for approval".takeIf { row.teamRequestPending }, face, why).joinToString(" · ")
    // Marking and changing need a connection, or without signal a new mark where that is open (X1); looking at an
    // entry is tried in any case.
    val tap = action?.takeIf { online || it == WorkerAction.OPEN || (offlineOpen && it == WorkerAction.MARK) }
    RowCard(R.drawable.ic_person, row.employeeName, line, pill = attendanceKind(state.tone) to state.word, onClick = tap?.let { { onWorker(row, it) } })
}

/** Why a project manager sees drafts and no "Send" (T30). */
internal const val PM_SENDS_NOTHING = "A project manager approves in Inbox and sends nothing from here."

private fun entries(count: Int) = if (count == 1) "1 entry" else "$count entries"

@Composable
private fun TeamList(
    facts: TeamFacts, site: TeamSite?, sheet: TeamSheet?, onlyOpen: Boolean, search: String, note: String?, noteKind: StatusKind,
    markAction: (TeamWorker) -> Pair<WorkerAction?, String?>, stopped: String?, onBack: () -> Unit, onSite: (String) -> Unit, onSearch: (String) -> Unit,
    onOnlyOpen: (Boolean) -> Unit, onRefresh: () -> Unit, onWorker: (TeamWorker, WorkerAction) -> Unit, onSend: () -> Unit, onRecords: () -> Unit,
    onFace: (() -> Unit)? = null,
    onFaces: (() -> Unit)? = null,
    notConnected: Boolean = false,
    facePeople: List<FacePerson> = emptyList(),
    offlineOpen: Boolean = false,
    saved: List<MarkRow> = emptyList(),
    onDismiss: (String) -> Unit = {},
    /** R6 (core T33): reads the next 500 of this site's team; null: no paging here. */
    onMore: ((String) -> Unit)? = null,
) = AttendancePage {
    TopBar(onBack = onBack)
    Text("My team", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    if (!facts.online) Notice(StatusKind.NONE, NO_CONNECTION_NOW)
    if (note != null) Notice(noteKind, note)
    if (stopped != null) Notice(StatusKind.BAD, stopped)
    val sites = facts.sites
    when {
        sites == null -> {
            Status(StatusKind.BAD, "Your sites could not be loaded.", report = true)
            OutlineButton("Refresh", onRefresh)
        }
        site == null -> Notice(StatusKind.INFO, "You have no team to mark. Your site and your team appear here when the admin adds you.")
        else -> {
            if (sites.size > 1) {
                Eyebrow("Site")
                for (choice in sites) Choice(choice.label, choice.name == site.name, { onSite(choice.name) })
            }
            val shift = Attendance.shiftLine(site.shifts, site.shiftNow)
            when {
                shift == null -> Notice(StatusKind.WARN, "${site.label} has no shift running now, so nobody can be marked. Ask the admin.")
                sheet == null -> {
                    Status(StatusKind.BAD, "The team could not be loaded.", report = true)
                    OutlineButton("Refresh", onRefresh)
                }
                else -> {
                    val counts = Attendance.counts(sheet)
                    Panel {
                        Text(site.label, style = MaterialTheme.typography.titleMedium)
                        Text(shift, style = MaterialTheme.typography.bodyLarge)
                        Text("Marked ${counts.marked} of ${counts.total}" + sheet.attendanceDate?.let { " for ${Format.date(it)}" }.orEmpty() + ". Sent: ${counts.sent}.", style = MaterialTheme.typography.bodyLarge)
                        if (sheet.workers.size < sheet.total) Text(shownOf(sheet), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                        TeamOffline.countWords(saved)?.let { Text(it, style = MaterialTheme.typography.bodyLarge) }
                    }
                    SavedMarks(saved, onDismiss)
                    if (onFace != null) MainButton("Mark by face", onFace)
                    if (notConnected) Notice(StatusKind.WARN, FaceIdentify.NOT_CONNECTED)
                    if (onFaces != null) OutlineButton("Faces of the team", onFaces)
                    SwitchRow("Only those still to mark", "Hides the workers who are marked already.", onlyOpen, onOnlyOpen)
                    val rows = Attendance.find(sheet.workers, search).filter { !onlyOpen || EntryState.of(it.state) == EntryState.NOT_RECORDED }
                    // Walk R11: while typing, the field and what it found (the first row, or the no-match line) are
                    // scrolled above the keyboard; the page itself already ends at the keyboard (imePadding).
                    val found = remember { BringIntoViewRequester() }
                    LaunchedEffect(search) { if (search.isNotEmpty()) found.bringIntoView() }
                    Column(Modifier.bringIntoViewRequester(found), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        OutlinedTextField(search, onSearch, Modifier.fillMaxWidth(), label = { Text("Find a worker by name or ID") }, singleLine = true, textStyle = MaterialTheme.typography.bodyLarge, shape = RoundedCornerShape(Look.Corner))
                        // R6: while pages are left, nothing is said of the whole team; the button is named only where it shows.
                        val more = sheet.nextOffset != null
                        val canMore = more && onMore != null && facts.online
                        if (rows.isEmpty()) Text(
                            when {
                                sheet.workers.isEmpty() && !more -> "Nobody is on your team for this shift."
                                search.isNotBlank() && canMore -> noMatch(search) + " " + LOOK_FURTHER
                                search.isNotBlank() && more -> noMatch(search) + " " + NOT_ALL_SHOWN
                                search.isNotBlank() -> noMatch(search)
                                canMore -> "Everyone shown here is marked. $LOOK_FURTHER"
                                more -> "Everyone shown here is marked. $NOT_ALL_SHOWN"
                                else -> "Everyone is marked."
                            },
                            style = MaterialTheme.typography.bodyLarge, color = Look.Muted,
                        )
                        rows.firstOrNull()?.let { TeamRow(it, facts.online, offlineOpen, markAction, facePeople, onWorker) }
                    }
                    for (row in rows.drop(1)) TeamRow(row, facts.online, offlineOpen, markAction, facePeople, onWorker)
                    // R6 (T33): the next 500 of the site, added to the list and its search; only with a connection.
                    if (sheet.nextOffset != null && onMore != null && facts.online) OutlineButton(SHOW_NEXT, { onMore(site.name) })
                    // Workers who left the company, their face removed (P159, `removed[]`).
                    for (gone in facePeople.filter { it.event == FaceRegistration.REMOVED && it.site == site.name }) Text("${gone.name ?: gone.employee} · ${FaceRegistration.stateWords(gone)}", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                    when {
                        counts.toSend == 0 -> Text("Nothing to send: none of your drafts is waiting.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                        // Nothing is offered that cannot be sent now; a PM anywhere sends nothing (T30), and is told so.
                        !facts.marks -> Notice(StatusKind.INFO, PM_SENDS_NOTHING)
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

/**
 * The marks saved on this phone (X rows): each in its own words, with icon and words; a told one has OK, after which it
 * goes. Waiting and checking ones stay until the server decided.
 */
@Composable
private fun SavedMarks(saved: List<MarkRow>, onDismiss: (String) -> Unit) {
    if (saved.isEmpty()) return
    Eyebrow("Saved on this phone")
    for (row in saved) {
        if (row.open) Status(markKind(row.state), "${row.name}: ${row.words}")
        else {
            Status(markKind(row.state), row.words, report = true)
            OutlineButton("OK", { onDismiss(row.captureId) })
        }
    }
}

@Composable
private fun MarkView(
    worker: TeamWorker, site: TeamSite, form: MarkForm, photo: String?, place: PlaceRead?, online: Boolean, note: String?, noteKind: StatusKind, wide: Boolean, trouble: String?, refusal: AttendanceRefusal?, sending: Boolean,
    actions: AttendanceActions, team: List<FaceWho>, run: CaptureRun, noPresent: String?,
    /** X1: without signal, kept on this phone (present only, X11; no machine or remarks: `face_sync` takes neither). */
    offline: Boolean,
    reregister: ((employee: String, reason: String, done: (String) -> Unit) -> Unit)?, onForm: (MarkForm) -> Unit, onPhoto: (worker: String, photo: String?, mark: FaceMark?) -> Unit, onRead: () -> Unit, onBack: () -> Unit, onRefresh: () -> Unit, onSave: () -> Unit,
    placeNext: com.example.erp.core.PlaceNext = com.example.erp.core.PlaceNext.DONE,
) = AttendancePage {
    var noPhoto by remember(worker.employee) { mutableStateOf(false) }
    // What the phone's face check said about the photo (plan of 1 Dec); null: no face check on this phone.
    var faceNote by remember(worker.employee) { mutableStateOf<FaceVerdict?>(null) }
    val state = EntryState.of(worker.state)
    // Beside the list (tablet) the way back is the list's; here "Do not save" closes the worker.
    TopBar(onBack = onBack.takeIf { !wide })
    // b90: a mark kept in the outbox is a wait, never OK.
    if (note != null) Notice(noteKind, note)
    Text(worker.employeeName, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text(listOfNotNull(worker.designation, worker.department?.takeIf { it != worker.designation }, site.label).joinToString(", "), style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    if (worker.entry != null) Status(attendanceKind(state.tone), stateLine(state, worker.halfDay))

    Eyebrow("Today")
    // Absent stays as before (MD, 1 Dec); Present only where the face allows it (P155).
    if (noPresent != null) Status(StatusKind.INFO, noPresent)
    else Choice("Present", form.present == true, { onForm(form.copy(present = true)) })
    if (offline) Status(StatusKind.INFO, TeamOffline.ABSENT_NEEDS_SIGNAL) else Choice("Absent", form.present == false, { onForm(form.copy(present = false)) })
    if (form.present == true) {
        if (worker.machineRequired && !offline) {
            Eyebrow("Machine")
            Choice("Operating a machine", form.operating == true, { onForm(form.copy(operating = true)) })
            Choice("Standby", form.operating == false, { onForm(form.copy(operating = false, asset = null)) })
            if (form.operating == true) {
                if (site.assets.isEmpty()) Status(StatusKind.WARN, "This site has no machines listed. Ask the admin.")
                for (asset in site.assets) Choice(asset.label, form.asset == asset.name, { onForm(form.copy(asset = asset.name)) })
            }
        }
        Eyebrow("Photo")
        Status(
            if (photo != null) StatusKind.OK else StatusKind.INFO,
            when {
                photo != null -> "Photo taken. It goes with the save."
                else -> "A present worker is marked by face: the photo is the face check."
            },
        )
        // The photo is the face check of this worker (plan of 1 Dec; P155): it goes with the save only when the server's
        // check accepted it, by face or, after the session's failed checks, as a hand mark. A failed check counts in [run].
        OutlineButton(if (photo == null) "Take the worker's photo" else "Take the photo again", {
            // A session is one person: another worker opened (beside the list on a tablet, or after Back) starts anew.
            if (run.session.person != worker.employee) run.session = Capture(worker.employee)
            actions.photo.face(false, FaceWho(worker.employee, worker.employeeName), team, run) { shot ->
                val verdict = shot?.verdict
                when {
                    shot == null -> noPhoto = true
                    verdict == null || !verdict.accepted -> { faceNote = verdict ?: FaceVerdict(false, null, "No face check answered: the photo is not kept.", false); noPhoto = false }
                    else -> { onPhoto(worker.employee, shot.photo, verdict.mark); faceNote = verdict; noPhoto = false }
                }
            }
        })
        if (noPhoto) Status(StatusKind.WARN, "No photo was taken.")
        faceNote?.let { if (!it.accepted) RefusalNotice(it.words) else Notice(if (it.toPm) StatusKind.WARN else StatusKind.OK, it.words) }
    }
    if (form.present != null && !offline) ReasonField(form.remarks, { onForm(form.copy(remarks = it.take(Attendance.MAX_REMARKS))) }, if (form.present == false) "Reason for the absence (needed)" else "Remarks (optional)")
    if (reregister != null) Reregistration(worker, online, reregister)
    PlacePart(site.fence, site.label, place, actions, onRead, next = placeNext)
    if (place is PlaceRead.Fix && !place.mock && site.fence == null) Text("The company system checks the place against the site.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

    val problem = Attendance.markProblem(form, if (offline) worker.copy(machineRequired = false) else worker, site, place, photo != null, presentOffered = noPresent == null)
    if (trouble != null) RefusalNotice(trouble)
    if (refusal != null) {
        RefusalNotice(refusal.sentence)
        if (refusal.after == After.REFRESH) OutlineButton("Refresh the team", onRefresh)
        if (refusal.after == After.PHONE_SETTINGS && actions.phoneSettings != null) OutlineButton("Phone settings", actions.phoneSettings)
    }
    when {
        sending -> Status(StatusKind.WAIT, SENDING)
        !online && !offline -> Notice(StatusKind.NONE, NO_CONNECTION_NOW)
        problem != null -> Status(StatusKind.INFO, problem)
        // X1: without signal the mark is kept on this phone and sent by itself; nothing is sent now.
        offline -> MainButton("Save on this phone", onSave)
        // Save exists only when the mark may be sent. It is a draft: sending the sheet is the signed step.
        else -> MainButton("Save as a draft", onSave)
    }
    OutlineButton("Do not save", onBack)
}

/**
 * Asking for a worker's face to be registered again (`face_reregistration_request`; the worker's own supervisor or
 * engineer, API.md): a reason of 10 to 300 characters, then the server's answer. The server decides whether it is open.
 */
@Composable
private fun Reregistration(worker: TeamWorker, online: Boolean, reregister: (employee: String, reason: String, done: (String) -> Unit) -> Unit) {
    var asking by remember(worker.employee) { mutableStateOf(false) }
    var reason by remember(worker.employee) { mutableStateOf("") }
    var said by remember(worker.employee) { mutableStateOf<String?>(null) }
    var busy by remember(worker.employee) { mutableStateOf(false) }
    Eyebrow("Face")
    said?.let { Notice(StatusKind.INFO, it) }
    if (!asking) OutlineButton("Ask for re-registration", { asking = true; said = null })
    else {
        ReasonField(reason, { reason = it.take(300) }, "Why the face must be registered again (10 to 300 characters)")
        when {
            busy -> Status(StatusKind.WAIT, SENDING)
            !online -> Notice(StatusKind.NONE, NO_CONNECTION_NOW)
            else -> MainButton("Send the request", { busy = true; reregister(worker.employee, reason) { busy = false; said = it } }, enabled = reason.trim().length in 10..300)
        }
        OutlineButton("Do not ask", { asking = false })
    }
}

@Composable
private fun SendView(site: TeamSite, sheet: TeamSheet, online: Boolean, trouble: String?, sending: Boolean, held: (TeamWorker) -> Boolean, onBack: () -> Unit, onSend: () -> Unit) = AttendancePage {
    val (waiting, drafts) = Attendance.sendable(sheet).partition(held)
    val open = sheet.workers.count { EntryState.of(it.state) == EntryState.NOT_RECORDED }
    TopBar(onBack = onBack)
    Text("Send for approval", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
    Text("${entries(drafts.size)}: ${site.label}, ${Attendance.shiftLine(site.shifts, site.shiftNow).orEmpty()}", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
    Panel { for (worker in drafts) Text(worker.employeeName, style = MaterialTheme.typography.bodyLarge) }
    for (worker in waiting) Status(StatusKind.WAIT, heldForSend(worker.employeeName))
    if (open > 0) Notice(StatusKind.INFO, (if (open == 1) "1 worker is" else "$open workers are") + " not marked yet. They can be sent later.")
    Notice(StatusKind.INFO, "The company system decides where each entry goes: to the engineer where the site has that check, otherwise to the approver. A sent entry can no longer be changed here.")
    if (trouble != null) RefusalNotice(trouble)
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
        records == null -> Status(StatusKind.BAD, "Your records could not be loaded.", report = true)
        records.isEmpty() -> Text("You have sent nobody of your team yet.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        else -> for (record in records) {
            val state = EntryState.of(record.state)
            val line = listOfNotNull(
                Format.date(record.attendanceDate), sites.firstOrNull { it.name == record.site }?.label ?: record.site,
            ).joinToString(" · ")
            RowCard(R.drawable.ic_person, record.employeeName, line, pill = attendanceKind(state.tone) to state.word, onClick = { onOpen(record.name) })
        }
    }
}

/** One entry as the server has it. [editable]: today's team row of this entry, when the server lets the person change it. */
@Composable
private fun EntryView(name: String, pages: EntryPages, sites: List<TeamSite>, editable: TeamWorker?, wide: Boolean, onBack: () -> Unit, onChange: (TeamWorker) -> Unit) = AttendancePage {
    var page by remember(name) { mutableStateOf<EntryPage?>(null) }
    var loaded by remember(name) { mutableStateOf(false) }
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
            Status(StatusKind.BAD, "This entry could not be loaded.", report = true)
            OutlineButton("Back", onBack)
        }
        else -> {
            val state = EntryState.of(entry.state)
            Text(entry.employeeName, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Text("${Format.date(entry.attendanceDate)}, ${sites.firstOrNull { it.name == entry.site }?.label ?: entry.site}", style = MaterialTheme.typography.titleMedium, color = Look.Ink)
            val rejected = state == EntryState.REJECTED || state == EntryState.RETURNED
            Status(attendanceKind(state.tone), stateLine(state, entry.halfDay))
            Panel {
                for (line in listOfNotNull(
                    entry.status?.let { "Marked: ${it.lowercase()}" },
                    entry.workMode?.takeIf { it != Attendance.NOT_APPLICABLE }?.let { "Machine: ${it.lowercase()}" + entry.asset?.let { asset -> ", $asset" }.orEmpty() },
                    entry.capturedAt?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" },
                    entry.checkInTime?.let { "In: ${Attendance.clock(it)}" },
                    entry.checkOutTime?.let { "Out: ${Attendance.clock(it)}" },
                    "No location was recorded.".takeIf { entry.locationMissing },
                    Attendance.OUTSIDE_ZONES.takeIf { entry.outsideZones },
                    Attendance.OTHER_TEAM.takeIf { entry.otherTeamMark },
                    entry.remarks?.let { "Remarks: $it" },
                )) Text(line, style = MaterialTheme.typography.bodyLarge)
            }
            if (!rejected && editable != null) OutlineButton("Change this entry", { onChange(editable) })
            EntryPhoto(name, entry.hasPhoto, pages.photo)
        }
    }
    if (wide) OutlineButton("Close", onBack)
}

/**
 * An entry's photo on request (cleanup 2.40): [load] (`entry_photo`) decodes it in memory only, never a file or the
 * gallery; it lives only while this page is open, kept off screenshots while it shows. A failed load says so in words.
 * Shared by My team's entry page and the approver's entry page in Inbox (b128).
 */
@Composable
internal fun EntryPhoto(name: String, hasPhoto: Boolean, load: (name: String, done: (ImageBitmap?) -> Unit) -> Unit) {
    var picture by remember(name) { mutableStateOf<ImageBitmap?>(null) }
    var pictureAsked by remember(name) { mutableStateOf(false) }
    var pictureFailed by remember(name) { mutableStateOf(false) }
    Eyebrow("Photo")
    val shown = picture
    when {
        !hasPhoto -> Text("No photo was kept.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        shown != null -> {
            // A person's photo: kept off screenshots and the recent-apps picture while it shows, in every build.
            KeepOffScreenshots()
            Image(shown, contentDescription = "The photo of this entry", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
            OutlineButton("Hide the photo", { picture = null; pictureAsked = false })
        }
        else -> {
            if (pictureFailed) Status(StatusKind.BAD, "The photo could not be loaded.", report = true)
            if (pictureAsked && !pictureFailed) Status(StatusKind.WAIT, "Loading the photo.")
            else OutlineButton("Show the photo", {
                pictureAsked = true
                pictureFailed = false
                load(name) { loadedPicture ->
                    picture = loadedPicture
                    pictureFailed = loadedPicture == null
                }
            })
        }
    }
}
