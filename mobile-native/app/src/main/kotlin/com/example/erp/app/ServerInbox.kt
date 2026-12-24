package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.referentialEqualityPolicy
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.unit.dp
import com.example.erp.core.About
import com.example.erp.core.Alerts
import com.example.erp.core.Approvals
import com.example.erp.core.Exceptions
import com.example.erp.core.Attendance
import com.example.erp.core.EntryPage
import com.example.erp.core.EntryState
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.Part
import com.example.erp.core.PendingTeamRequest
import com.example.erp.core.FaceWork
import com.example.erp.core.InfoNotice
import com.example.erp.core.Lead
import com.example.erp.core.Notices
import com.example.erp.core.OfflineCopies
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Outcome
import com.example.erp.core.PhonePending
import com.example.erp.core.Recovery
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.TeamSite
import com.example.erp.core.ThenStep
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.SheetReview
import com.example.erp.core.Verdict
import com.example.erp.core.WaitingItem
import com.example.erp.core.Why
import com.example.erp.core.Zones
import com.example.erp.core.SignedDecision
import com.example.erp.core.TeamDecisions
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray

/**
 * Inbox against the real server (Release 1, MD 1 Dec 2026; rules and path table in core `Approvals`): [reader] for
 * what waits and for one entry (GET), [writer] for a decision, through the one [Saver] with its trace. Every function
 * blocks: call it off the main thread. Nothing it reads is kept beyond the screen that shows it.
 */
class ServerInbox(
    private val reader: Transport, private val writer: Transport, tracer: Tracer, fetcher: FileFetch? = null,
    /** b128: one picture the server answers as an image (`Account.picture`), in memory only; null: none. */
    private val picture: (method: String, args: Map<String, String?>) -> ByteArray? = { _, _ -> null },
    /** P315: the signed-in server's contract (no call of its own); null: not known, the one-step sheet is not offered. */
    private val contract: () -> String? = { null },
    user: () -> String?,
) {
    /** The phone sign-up's requests (P82): their own page, not the web; [user] the signed-in user, for SC17. */
    val signups = ServerSignups(reader, writer, tracer, user)
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /** The other approvals (P118): payment, purchase, leave, petty cash, store. */
    val other = ServerApprovals(reader, writer, tracer, fetcher)

    private fun read(method: String, args: Map<String, String?> = emptyMap()): Map<String, String?>? {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        return if (reply is Reply.Answer && reply.status in 200..299) reply.fields else null
    }

    /** b128: the entry's photo (`entry_photo`, which the server gives whoever may view the entry), decoded in memory only; null: none. */
    fun photo(name: String): ImageBitmap? = picture(ServerAttendance.ENTRY_PHOTO, mapOf("name" to name))?.let { ServerAttendance.decoded(it) }

    /** P325: the notices of "For my information"; null when they could not be read. */
    fun notices(): List<InfoNotice>? = read(Notices.ITEMS)?.let { Notices.parse(ServerAttendance.nested(it["inform"])) }

    /** P325: the worked day of one attendance problem, for its notice's line; null when it could not be read. */
    fun problemDay(name: String): LocalDate? = read(Exceptions.DETAIL, mapOf("name" to name))?.let { Attendance.day(it["attendance_date"]) }

    /** P325: notices read (Outbox C47: nothing kept; a mark lost on the way leaves them unread, and they show again). */
    fun markRead(keys: List<String>) {
        if (keys.isNotEmpty()) writer.call(Notices.READ, mapOf("keys" to JSONArray(keys).toString()), UUID.randomUUID().toString())
    }

    /** What waits for the person; null when it could not be read (no connection, refused, damaged). */
    fun waiting(): List<WaitingItem>? = (waitingPart() as? Part.Shown)?.value

    /** [waiting], with why when it could not be read. */
    fun waitingPart(): Part<List<WaitingItem>> {
        val reply = reader.call(Approvals.WAITING, emptyMap(), UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return Part.Missing(it) }
        return Approvals.waiting(mapOf("items" to ServerAttendance.nested((reply as Reply.Answer).fields["items"])))?.let { Part.Shown(it) } ?: Part.Missing(Why.UNREADABLE)
    }

    /**
     * H1: the PMs' own days waiting for the confirmation of whom the approval screen names (P159: the HR Head by default);
     * null when they could not be read. A project manager it does not name gets an empty list; an HR user who is not
     * the HR Head is refused (403 `not_allowed`): none wait for them either. The person's own day (`can_confirm` false)
     * is never "waiting for me" (walk F6; second review).
     */
    fun hrConfirmations(): List<WaitingItem>? {
        val reply = reader.call(Approvals.HR_CONFIRMATIONS, emptyMap(), UUID.randomUUID().toString())
        if (reply is Reply.Answer && reply.status == 403 && reply.fields["code"] == "not_allowed") return emptyList()
        return (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.let { Approvals.hrRows(ServerAttendance.nested(it["value"])) }?.filter { it.hr?.canConfirm == true }
    }

    /**
     * The list Inbox shows (H1, H5): the waiting rows; null when they could not be read. H1 (4.5, ead47fb): `waiting`
     * lists each day for HR once (reason `hr_confirm`), and `hr_confirmations` only gives those items their row (never
     * a second listing), for whoever the server gave such an item (Q2: no guess of who confirms). The second value: HR's rows could not be read while the
     * rest could. The bar's number is this list's size (walk R2).
     */
    fun list(): Pair<List<WaitingItem>?, Boolean> {
        val read = waiting()
        // Q2 (second review of 19c7660): not the app's guess of who confirms; whoever the server gave such an item.
        val hr = if (read != null && read.any { it.reason == Approvals.HR_REASON }) hrConfirmations() else emptyList()
        // R8 (T3): `waiting` does not list team requests: those this person decides are added; unreadable, the whole
        // list is unreadable (W1: never shorter).
        val team = read?.let { teamRequests() }
        val items = read?.let { r -> team?.let { TeamDecisions.merge(r, TeamDecisions.waiting(it)) } }
        return items?.let { Approvals.withHr(it, hr) } to (items != null && hr == null)
    }

    /**
     * R8 (T1, T2, T9): the team requests waiting that this person may see (`team_requests`, Pending); null when they could
     * not be read. Only Frappe itself saying the call does not exist (a framed 417 "Failed to get method" without a code,
     * or a framed 404) means none; a bare 404 or a 403 may come from something in between: unreadable.
     */
    fun teamRequests(): List<PendingTeamRequest>? {
        val reply = reader.call(TeamDecisions.LIST, emptyMap(), UUID.randomUUID().toString())
        // S4: only a full answer read now says more may wait; none, or unreadable, says nothing of the kind.
        teamsMayHaveMore = false
        if (reply is Reply.Answer && TeamDecisions.noCall(reply)) return emptyList()
        return (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.let { TeamDecisions.rows(ServerAttendance.nested(it["value"])) }
            ?.also { teamsMayHaveMore = TeamDecisions.mayHaveMore(it) }
    }

    /** S4 (T10): the last `team_requests` answer was full (200): more may wait. */
    @Volatile
    var teamsMayHaveMore = false
        private set

    /** R8 (T6): one team request decision (signed, SD1), and the refusal's `code` when the server gave one. */
    fun teamDecide(id: String, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, "Team request", TeamDecisions.DECIDE, args) to codes.take(id)

    /**
     * PP1 (P183): the approvals pressed on a computer and sent to this phone; null when the answer could not be read.
     * A server without the call (404) or a refusal (403): no rows, and nothing is said. The second value: the server
     * itself said that none waits (a read answer with no rows, or 403 with the code `phone_only`). A bare 404 or
     * another 403 may come from something in between (a proxy during a redeploy, a gateway): never "none waits".
     */
    fun phonePending(): Pair<List<PhonePending>?, Boolean> {
        val reply = reader.call(Approvals.PHONE_PENDING, emptyMap(), UUID.randomUUID().toString())
        if (reply is Reply.Answer && (reply.status == 403 || reply.status == 404)) return emptyList<PhonePending>() to (reply.status == 403 && reply.fields["code"] == "phone_only")
        val rows = (reply as? Reply.Answer)?.takeIf { it.status in 200..299 }?.fields?.let { Approvals.phonePending(mapOf("items" to ServerAttendance.nested(it["items"]))) }
        return rows to (rows != null && rows.isEmpty())
    }

    fun entry(name: String): EntryPage? = read(Approvals.ENTRY, mapOf("name" to name))?.let(Attendance::entryPage)

    /**
     * The person's sites with their names and shifts (`bootstrap` `sites[]`), for the words of the detail and the
     * fingerprint question. Unreadable: none, and the site's and the shift's IDs are said instead.
     */
    fun sites(): List<TeamSite> = read(ServerAttendance.BOOTSTRAP)?.also { bootContract = it["contract"] }?.let { boot -> Attendance.teamSites(mapOf("sites" to ServerAttendance.nested(boot["sites"]))) }.orEmpty()

    /** The contract of the last live `bootstrap` read by [sites]: no extra call. */
    @Volatile private var bootContract: String? = null

    /** F5 (P316): this server takes the optional Why with a Reject; false until a live read said so. */
    fun takesCause(): Boolean = Exceptions.takesCause(bootContract)

    /** b137 (G5): `request_status` of a decision whose answer is not known; null when it cannot be read. */
    fun status(id: String): com.example.erp.core.RequestStatus? = com.example.erp.core.Requests.status(reader.call(com.example.erp.core.Requests.STATUS, com.example.erp.core.Requests.statusArgs(id), UUID.randomUUID().toString()))

    /** S17 (P319): the results per entry of the sheet sent with [id], from `request_status`; null: none that can be read. */
    fun sheetAnswer(id: String): List<*>? =
        SheetReview.firstAnswer(ServerAttendance.nested((reader.call(com.example.erp.core.Requests.STATUS, com.example.erp.core.Requests.statusArgs(id), UUID.randomUUID().toString()) as? Reply.Answer)?.fields?.get("found")))

    /** One decision, and the refusal's `code` when the server gave one. */
    fun decide(id: String, verdict: Verdict, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, "${verdict.word} attendance", verdict.method, args) to codes.take(id)

    /** b72: one site's sheet, read live (`approvals`), or why not. Never kept on the phone. */
    fun sheet(site: String): SheetReview.Read = reader.call(SheetReview.APPROVALS, mapOf("site" to site), UUID.randomUUID().toString())
        .let { SheetReview.read(it, (it as? Reply.Answer)?.let { a -> ServerAttendance.nested(a.fields["value"]) }, Zones.zonesServer(read(ServerAttendance.BOOTSTRAP)?.get("contract"))) }

    /** P315: the one-step sheet only for a server that takes it (the contract of the sign-in; not known: not offered). */
    fun sheetServed(): Boolean = SheetReview.served(contract())

    /** b72: the whole sheet in one call (`review_many`), and the top refusal's `code` when the server gave one. */
    fun reviewMany(id: String, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, "Approve a sheet", SheetReview.METHOD, args) to codes.take(id)
}

/**
 * The request ID of each decision not yet answered for good, in memory only: a retry after a lost answer, or after
 * "still being carried out", is the same request, so the server does it once. Wiped at sign-out.
 */
internal object InboxIds {
    private val ids = HashMap<String, String>()

    /** PP3: the `phone_pending` version of each item when it was last opened here, by its mark; in memory only. */
    private val shownVersions = HashMap<String, String>()

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun noteShown(mark: String, version: String) {
        shownVersions[mark] = version
    }

    @Synchronized
    fun shownVersion(mark: String): String? = shownVersions[mark]

    /** The decisions kept under keys starting with [prefix] (key, request ID): still unanswered for good. */
    @Synchronized
    fun under(prefix: String): List<Pair<String, String>> = ids.filterKeys { it.startsWith(prefix) }.toList()

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    @Synchronized
    fun clear() {
        ids.clear()
        shownVersions.clear()
    }
}

@Composable
internal fun InboxPage(content: @Composable ColumnScope.() -> Unit) = CockpitType {
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

/**
 * Inbox in a real build: the list from the server, one item's detail, and its decision signed with the fingerprint.
 * An alert's [jump] (the mark it carried) opens that item's detail after a reading of the list that began after the
 * tap: an approval that rang just now is not in an older list (second review, 1 Dec). No item opens on the web (MD, 13 Dec).
 */
@Composable
fun ServerInboxScreen(
    server: ServerInbox, sign: (String, (Boolean, String?) -> Unit) -> Unit, jump: InboxJump? = null, onJumped: () -> Unit = {},
    now: () -> LocalDateTime = LocalDateTime::now,
    /** The bar's Inbox number (walk R2): each reading of the list answers the frame with it, in the frame's order; null: not here. */
    count: ReadOrder<List<WaitingItem>>? = null,
    /** The marks the phone has alerts for, and what to do with those the list no longer has (AlertCenter; blocking). */
    alertMarks: () -> KnownAlerts = { KnownAlerts() },
    noLongerWaiting: (KnownAlerts) -> Unit = {},
    /** The frame's `inboxChanged`: Inbox may have changed while the app is open; the list is read again (b11). */
    refresh: Int = 0,
    /** Opens the Away-day incidents tool on one incident (P173); null when this person has no such tool. */
    onPresence: ((String) -> Unit)? = null,
    /** Opens the Verify my number tool, whose list has the number checks waiting (P184); null when this person has no such tool. */
    onNumber: (() -> Unit)? = null,
    /** Opens the Attendance exceptions tool on one exception (AD3); null when this person has no such tool. */
    onException: ((String) -> Unit)? = null,
    /** P215 (S8): opens Site zones, where a waiting zone is decided; null when this person has no such tool. */
    onZones: (() -> Unit)? = null,
    /** P290: Faces to check, where a waiting first face registration is confirmed; null when this person has no such tool. */
    onFaceChecks: (() -> Unit)? = null,
    /**
     * b128: what waits in Faces to check (counts only), read by the frame; null: not read or not this person's. Shown as
     * its own rows leading to [onFaceChecks]; a face registration's row of the list is then not shown again.
     */
    faces: FaceWork? = null,
    /** P173 (other approvals): My attendance to check in, and signing out. */
    onCheckIn: (() -> Unit)? = null, onSignOut: (() -> Unit)? = null,
) {
    var version by remember { mutableIntStateOf(0) }
    var loaded by remember { mutableStateOf(false) }
    // b42: a reading is on its way, so a recovery pass does not start a second one beside it.
    var reading by remember { mutableStateOf(false) }
    var list by remember { mutableStateOf<List<WaitingItem>?>(null) }
    var other by remember { mutableStateOf<OtherList?>(OtherList.PENDING) }
    // PP1 (P183): what the person's computer sent to this phone; null: could not be read with this list.
    var pending by remember { mutableStateOf<List<PhonePending>?>(emptyList()) }
    // H5: the HR rows could not be read while the rest could: said, with its own "Try again".
    var hrFailed by remember { mutableStateOf(false) }
    // A reading after the first failed: the list on screen stays as it was read, and a notice says so (poor signal).
    var stale by remember { mutableStateOf(false) }
    // b34: the list on screen came from the copy kept on the phone (no connection): its time.
    var listAsOf by remember { mutableStateOf<Long?>(null) }
    var open by remember { mutableStateOf<WaitingItem?>(null) }
    // b34 (second review of ff253f9a): the open row came from the kept copy: the list's time. Nothing is decided on it
    // until a live reading of the list gives the row as the server says it now.
    var openFrom by remember { mutableStateOf<Long?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    // P325: "For my information", the worked days of single closed days and the folded rows opened. Unreadable (or a
    // server without the call): the notices as last read stay; they are information only and read again with the list.
    var notices by remember { mutableStateOf<List<InfoNotice>>(emptyList()) }
    var noticeDays by remember { mutableStateOf<Map<String, LocalDate>>(emptyMap()) }
    var unfolded by remember { mutableStateOf<Set<String>>(emptySet()) }
    val noticeScope = rememberCoroutineScope()
    fun readNotices(keys: List<String>) {
        notices = notices.filter { it.key !in keys }
        // ATOMIC: the same tap may open the problem and take Inbox off the screen before an IO thread is free; it goes all the same.
        noticeScope.launch(Dispatchers.IO, CoroutineStart.ATOMIC) { server.markRead(keys) }
    }
    // A decision of the open item is on its way: a new alert's tap waits for its answer before it opens anything.
    var sending by remember { mutableStateOf(false) }
    // The tap the reading in progress began after, and the one the list on screen was read after.
    val tap by rememberUpdatedState(jump)
    // Compared by identity: the same alert tapped again (a reminder twice, or after Back) is an equal jump, and a state
    // that compares by value would keep the older one, so the new tap would never count as read after it (b13).
    var startedFor by remember { mutableStateOf<InboxJump?>(null, referentialEqualityPolicy()) }
    var readFor by remember { mutableStateOf<InboxJump?>(null, referentialEqualityPolicy()) }
    // Goes up with every reading: the list read for an equal tap is equal to the last one, so it is no key by itself.
    var readings by remember { mutableIntStateOf(0) }
    LaunchedEffect(version) {
        reading = true
        val after = tap
        startedFor = after
        // H1, H5: the waiting rows and HR's; HR's missing part is said, never left out silently (W1).
        val ticket = count?.start()
        val known = withContext(Dispatchers.IO) { alertMarks() }
        val read = OfflineReads.read({ (items, failed) -> items != null && !failed }) { server.list() }
        val (items, failed) = read.value
        // b34: from the copy kept on the phone (no connection): shown read-only, and nothing follows from it below.
        val copied = read.asOf
        // An alert the phone had before this reading began, for a mark the list no longer has, was decided and its
        // removal lost: it goes (cleanup 2.33c). One that arrives during the reading is kept, also for
        // a mark known before: it may be newer.
        // Only on this whole `waiting` reading: a paged or partial list (b13's approvals) would take away alerts
        // of things that still wait on another page; never on a kept copy.
        if (items != null && copied == null) withContext(Dispatchers.IO) { noLongerWaiting(known.copy(marks = known.marks - items.map { it.mark }.toSet(), listed = items.associate { it.mark to it.since?.let(Alerts::seqOf) })) }
        // A list is on screen and this reading failed: it stays, with HR's part and the details as they were read.
        val kept = items == null && list != null
        stale = kept
        if (!kept) {
            hrFailed = failed
            listAsOf = copied
            // PP2: the list shows at once, in the order last known; `phone_pending` is read beside it (below).
            list = items?.let { Approvals.fromComputer(it, pending.orEmpty()) }
            // A row opened from the copy: now its live row (its decisions as the server says them now), or it closes.
            // Only from a whole list: with HR's part missing the row stays open and decides nothing (it says why).
            val was = open
            if (copied == null && !failed && openFrom != null && was != null) {
                open = items?.firstOrNull { it.mark == was.mark }
                if (open == null) note = "That ${was.about?.noun?.lowercase() ?: "one"} is already decided, or no longer waits for you."
            }
            if (copied == null && !failed) openFrom = null
        }
        // The bar says the list's number only when all of it was read now (review of e1bcfd5); otherwise none.
        // b120: from the kept copy (no connection) the bar keeps its last number, drawn "as last read".
        if (ticket != null) count.answer(ticket, items?.takeIf { !failed && copied == null }, noConnection = copied != null)
        loaded = true
        reading = false
        // b34: what the computer sent and the other approvals' details are not read for a kept copy: not known now.
        if (copied != null) {
            pending = null
            other = null
        }
        // Not read after the tap either: an alert's item opens after "Read it again", never from the older list (nor a copy).
        if (kept || copied != null) return@LaunchedEffect
        readFor = after
        readings++
        // PP1, PP2 (review of a86903af): what the computer sent is read after the list shows, and reorders it; a slow
        // or hanging answer never holds Inbox.
        if (items != null) launch {
            val (sent, noneWaits) = withContext(Dispatchers.IO) { server.phonePending() }
            pending = sent
            list = Approvals.fromComputer(items, sent.orEmpty())
            // P183: nothing sent from a computer waits: the "Several approvals" alert the phone had before this
            // reading goes, as its removal would. Unreadable, a bare 404 or a refusal without `phone_only`: it stays.
            val several = known.several
            if (several != null && noneWaits) withContext(Dispatchers.IO) { noLongerWaiting(known.copy(marks = setOf(several))) }
        }
        // P325: the notices, read after the list shows; a single closed day's line reads its worked day.
        launch {
            val read = withContext(Dispatchers.IO) { server.notices() }
            if (read == null) return@launch
            notices = read
            val single = Notices.fold(read).filter { it.size == 1 && Notices.opens(it[0]) == Lead.EXCEPTIONS && it[0].reason == Notices.SUPERVISOR_MISTAKE }.mapNotNull { it[0].name }
            noticeDays = withContext(Dispatchers.IO) { single.mapNotNull { name -> (noticeDays[name] ?: server.problemDay(name))?.let { name to it } }.toMap() }
        }
        // P118: the other approvals' details for their rows, read after the list shows.
        other = OtherList.PENDING
        if (items?.any(OtherApprovals::opensHere) == true) other = withContext(Dispatchers.IO) { server.other.list() }
    }
    // Inbox may have changed while it is on screen (an arrival, a removal, a return to the app): the list is read again,
    // with the bar's number, so the two agree. After the frame's short wait, so a burst of signals is one reading; and
    // not for a change from before Inbox was opened: its first reading is already after that.
    val initial = remember { refresh }
    LaunchedEffect(refresh) {
        if (refresh != initial) {
            delay(INBOX_BURST_MS)
            version++
        }
    }
    // A new tap: the list is read again, unless the reading under way already began after it.
    LaunchedEffect(jump) {
        if (jump != null && startedFor !== jump) {
            loaded = false
            version++
        }
    }
    // Once a reading that began after the tap is in: the row with its mark opens; a mark no longer listed is said.
    LaunchedEffect(jump, readings, sending) {
        val asked = jump ?: return@LaunchedEffect
        if (readFor !== asked || sending) return@LaunchedEffect
        val items = list ?: return@LaunchedEffect // no connection: it opens after "Try again"
        val found = Approvals.find(items, asked.id)
        if (found != null && Approvals.lead(found.doctype) == Lead.PRESENCE && onPresence != null) {
            onJumped()
            onPresence(found.name)
            return@LaunchedEffect
        }
        if (found != null && Approvals.lead(found.doctype) == Lead.NUMBER && onNumber != null) {
            onJumped()
            onNumber()
            return@LaunchedEffect
        }
        if (found != null && Approvals.lead(found.doctype) == Lead.FACE_CHECKS && onFaceChecks != null) {
            onJumped()
            onFaceChecks()
            return@LaunchedEffect
        }
        if (found != null && Approvals.lead(found.doctype) == Lead.ZONES && onZones != null) {
            onJumped()
            onZones()
            return@LaunchedEffect
        }
        if (found != null && Approvals.lead(found.doctype) == Lead.EXCEPTIONS && onException != null) {
            onJumped()
            onException(found.name)
            return@LaunchedEffect
        }
        open = found
        openFrom = null
        note = if (found == null) "That ${asked.about?.noun?.lowercase() ?: "one"} is already decided, or no longer waits for you." else null
        onJumped()
    }
    // b72: a whole site's sheet, approved in one signed step. A warned entry opens on its own page (MD, option A);
    // Back from it comes to the sheet again, read anew, with its site and every Reject still chosen: they are held here,
    // because the sheet is off the screen meanwhile. Null: no sheet open.
    var sheet by remember { mutableStateOf<SheetHeld?>(null) }
    val item = open
    if (item != null) {
        // PP3 (review of a86903af): said on the item's own page, above its buttons, whichever way it was opened (a
        // row's tap, an alert's tap). Each page draws this only once it has loaded, and only then does the version
        // count as shown; `phone_pending` may answer after the page: the notice comes then.
        val sent = pending?.firstOrNull { it.mark == item.mark }
        val changed = remember(item.mark, sent?.version) { sent != null && Approvals.changedSince(sent, InboxIds.shownVersion(item.mark)) }
        val above: @Composable () -> Unit = {
            LaunchedEffect(item.mark, sent?.version) { if (sent != null) InboxIds.noteShown(item.mark, sent.version) }
            if (changed) Notice(StatusKind.WARN, Approvals.CHANGED_SINCE)
        }
        if (OtherApprovals.opensHere(item)) ApprovalPage(server.other, item, sign, now(), sending, onSending = { sending = it }, onBack = { open = null }, onDecided = { version++ }, onCheckIn = onCheckIn, onSignOut = onSignOut, above = above, sentVersion = sent?.version)
        // S20: a decision made on the worker's own page is told there; the sheet never calls it someone else's.
        else ItemView(server, item, sign, now(), sending, onSending = { sending = it }, onMine = { sheet?.onOwnPage(item.name) }, onBack = { open = null }, onDecided = { version++ }, above = above, sentVersion = sent?.version, onCheckIn = onCheckIn, onSignOut = onSignOut, rowAsOf = openFrom,
            hrNotRead = openFrom != null && listAsOf == null && hrFailed)
        return
    }
    sheet?.let { held ->
        SheetPage(server, held, sign, onBack = { sheet = null }, onDecided = { version++ }, onOne = { name ->
            // Its row of the list when the list has it (its alert's mark); otherwise the entry by its name alone.
            open = list?.firstOrNull { it.doctype == Approvals.ATTENDANCE && it.reason == "approval" && it.name == name }
                ?: WaitingItem("sheet:$name", "approval", About.ATTENDANCE, Approvals.ATTENDANCE, name, null, null)
            openFrom = null
        })
        return
    }
    InboxPage {
        Text("Inbox", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        SectionHeader("Waiting for me", bucket = true)
        note?.let { Notice(StatusKind.INFO, it) }
        if (loaded && stale) Notice(StatusKind.NONE, "The list could not be read again: no connection, or no answer came. This is the list as it was last read.")
        val faceRows = faces?.takeIf { onFaceChecks != null }
        if (faceRows != null && onFaceChecks != null) FaceRows(faceRows, onFaceChecks)
        val items = if (faceRows != null) list?.filter { it.doctype != Approvals.FACE } else list
        // b42: nothing read, the list as last read, or HR's part missing: read again by itself.
        AutoRecover(loaded && !reading && (items == null || stale || hrFailed)) { version++ }
        // b34: from the copy kept on the phone: its time on top; hidden past the offline hours.
        KeptCopy(listAsOf.takeIf { loaded && items != null }, { loaded = false; version++ }) {
            when {
                !loaded -> Status(StatusKind.WAIT, "Reading what waits for you.")
                items == null -> {
                    Notice(StatusKind.NONE, "No connection, or no answer came. Nothing could be read. ${Recovery.BY_ITSELF}")
                    QuietRetry { loaded = false; version++ }
                }
                items.isEmpty() -> if (!hrFailed && (faceRows?.total ?: 0) == 0) Notice(StatusKind.OK, "Nothing is waiting for you.")
                else -> for (row in items) {
                    // PP2: a row the computer sent carries its chip.
                    val sent = pending?.firstOrNull { it.mark == row.mark }
                    // R9 (b125): an entry returned before 1 December is information: its own icon and its state word,
                    // never "Needs fix" (nothing is asked of the person; HR closes it) and not in the bar's number.
                    val back = !Approvals.counted(row)
                    RowCard(
                        if (back) R.drawable.ic_return else R.drawable.ic_inbox, Approvals.heading(row, presenceTool = onPresence != null, numberTool = onNumber != null, zonesTool = onZones != null, faceTool = onFaceChecks != null), other.line(row, now()) ?: Approvals.rowLine(row, now()),
                        pill = sent?.let { StatusKind.INFO to Approvals.FROM_COMPUTER } ?: if (back) StatusKind.INFO to Approvals.RETURNED_WORD else null,
                        chevron = true, minHeight = 84.dp,
                        onClick = {
                            note = null
                            val lead = Approvals.lead(row.doctype)
                            when {
                                lead == Lead.PRESENCE && onPresence != null -> onPresence(row.name)
                                lead == Lead.NUMBER && onNumber != null -> onNumber()
                                lead == Lead.EXCEPTIONS && onException != null -> onException(row.name)
                                lead == Lead.ZONES && onZones != null -> onZones()
                                lead == Lead.FACE_CHECKS && onFaceChecks != null -> onFaceChecks()
                                else -> {
                                    open = row
                                    openFrom = listAsOf
                                }
                            }
                        },
                    )
                    // PP3: its version moved on since its page was last shown on this phone (said again on that page).
                    if (sent != null && Approvals.changedSince(sent, InboxIds.shownVersion(row.mark))) Status(StatusKind.WARN, Approvals.CHANGED_SINCE)
                }
            }
            // b72: offered on a live list with an attendance entry to approve; the sheet itself is read live.
            if (loaded && listAsOf == null && server.sheetServed() && items.orEmpty().any { it.doctype == Approvals.ATTENDANCE && it.reason == "approval" }) OutlineButton("Approve a site's attendance", { sheet = SheetHeld() })
            // b120: not without a connection (the kept copy, or the list as last read): the line on top says it already.
            if (loaded && items != null && pending == null && listAsOf == null && !stale) Notice(StatusKind.NONE, "Which approvals were sent from your computer could not be read. Each one still waits here.")
            if (loaded && hrFailed) {
                Notice(StatusKind.NONE, "Check-ins waiting for HR could not be read. ${Recovery.BY_ITSELF}")
                QuietRetry { loaded = false; version++ }
            }
            // S4 (T10): `team_requests` came full: more may wait.
            if (loaded && items != null && listAsOf == null && server.teamsMayHaveMore) Notice(StatusKind.INFO, TeamDecisions.MORE_WAIT)
            if (loaded && items != null) OtherListNote(items, other)
            // "No other requests" only when the whole list is known to be as shown: read now, with HR's part, and shorter than a list that is not promised whole.
            if (loaded && items != null) ReadAgain("No other requests need you right now.".takeIf { items.isNotEmpty() && items.size < Approvals.WAITING_LIMIT && !stale && !hrFailed && listAsOf == null }, { version++ })
        }
        if (notices.isNotEmpty()) SectionHeader(Notices.HEADING, count = Notices.count(notices).toString(), bucket = true)
        for (row in Notices.fold(notices)) {
            val first = row.first()
            val folded = row.size > 1
            val lead = if (folded) null else Notices.opens(first)
            val problem = first.name?.takeIf { lead == Lead.EXCEPTIONS }?.let { name -> onException?.let { go -> { readNotices(listOf(first.key)); go(name) } } }
            val zones = onZones?.takeIf { lead == Lead.ZONES }?.let { go -> { readNotices(listOf(first.key)); go() } }
            RowCard(R.drawable.ic_bell, Notices.title(row), Notices.line(row, first.name?.let { noticeDays[it] }, now()), chevron = folded || zones != null, minHeight = 84.dp,
                onClick = if (folded) ({ unfolded = unfolded + first.key }) else zones)
            if (problem != null) OutlineButton(Notices.OPEN, problem)
            if (folded && first.key in unfolded) for (one in row) {
                RowCard(R.drawable.ic_bell, Notices.title(listOf(one)), Notices.line(listOf(one), null, now()), minHeight = 84.dp)
                one.name?.let { name -> onException?.let { go -> OutlineButton(Notices.OPEN, { readNotices(listOf(one.key)); go(name) }) } }
            }
        }
        if (notices.isNotEmpty()) OutlineButton(Notices.READ_ALL, { readNotices(notices.map { it.key }) })
    }
}

@Composable
private fun ItemView(
    server: ServerInbox, item: WaitingItem, sign: (String, (Boolean, String?) -> Unit) -> Unit, now: LocalDateTime,
    sending: Boolean, onSending: (Boolean) -> Unit, onBack: () -> Unit, onDecided: () -> Unit,
    /** PP3: drawn above the decisions once the item has loaded. */
    above: @Composable () -> Unit = {},
    /** PP3: the `phone_pending` version of this item; each new one (v2, then v3) switches "I have looked" off again. */
    sentVersion: String? = null,
    /** A11 (N26): after `no_check_in`, My attendance; after `away_today` or `key_suspended`, signing out. */
    onCheckIn: (() -> Unit)? = null, onSignOut: (() -> Unit)? = null,
    /** b34: the row came from the kept copy of the list (its time): nothing is decided; "Try again" reads the list too. */
    rowAsOf: Long? = null,
    /** The row is still the copy's because HR's part of the live list could not be read (not for want of a connection). */
    hrNotRead: Boolean = false,
    /** S20: this person's decision settled the entry, or may have: gone from the list, that is not someone else's work. */
    onMine: () -> Unit = {},
) {
    // P82: a phone sign-up to check or approve has its own page (core SignupChecks).
    if (com.example.erp.core.SignupChecks.isSignup(item)) return SignupCheckPage(server.signups, item, sign, onBack, onDecided, above, onSending)
    // R8: a team request has its own page (core TeamDecisions).
    if (TeamDecisions.isTeam(item)) return TeamRequestPage(server, item, sign, sending, onSending, onBack, onDecided, onCheckIn, onSignOut)
    val scope = rememberCoroutineScope()
    var pageVersion by remember(item.mark) { mutableIntStateOf(0) }
    var page by remember(item.mark) { mutableStateOf<EntryPage?>(null) }
    var sites by remember(item.mark) { mutableStateOf(emptyList<TeamSite>()) }
    var pageLoaded by remember(item.mark) { mutableStateOf(false) }
    // b34: the entry came from the copy kept on the phone: its time, and nothing can be decided from it.
    var pageAsOf by remember(item.mark) { mutableStateOf<Long?>(null) }
    // b34 (second review of ff253f9a): the sites' names from the copy decide nothing either.
    var sitesAsOf by remember(item.mark) { mutableStateOf<Long?>(null) }
    val asOf = listOfNotNull(pageAsOf, sitesAsOf, rowAsOf).minOrNull()
    // HR's part is the reason only while the page's own reads are live; any copy among them: no connection.
    val hrReason = hrNotRead && rowAsOf != null && pageAsOf == null && sitesAsOf == null
    // A fingerprint question is open ([asking]) or the decision is on its way ([sending], the screen's, so a new
    // alert waits for it): a second tap sends nothing. Back waits only for [sending] (b77).
    var asking by remember(item.mark) { mutableStateOf(false) }
    val busy = asking || sending
    var trouble by remember(item.mark) { mutableStateOf<String?>(null) }
    var flagging by remember(item.mark) { mutableStateOf(false) }
    // N26: the server asked a reason for this rejection: the field shows, and the rejection goes again with it.
    var rejecting by remember(item.mark) { mutableStateOf<Verdict?>(null) }
    // F5 (P316): Reject was tapped and the optional Why shows; [why] the server cause chosen, none at first.
    var whyStep by remember(item.mark) { mutableStateOf(false) }
    var whyCause by remember(item.mark) { mutableStateOf<String?>(null) }
    // In memory only, like everything a person types.
    var remark by remember(item.mark) { mutableStateOf("") }
    var said by remember(item.mark) { mutableStateOf<Pair<Verdict, Said>?>(null) }
    // P319: the decision last sent, for its `request_status` and the page's own resend of a `busy` one.
    var sent by remember(item.mark) { mutableStateOf<SentDecision?>(null) }
    // A11 (N26): the one way on after a refusal, as the approval pages offer it (OtherApprovals.next).
    var step by remember(item.mark) { mutableStateOf<ThenStep?>(null) }
    var confirm by remember(item.mark) { mutableStateOf(false) }
    // Whether this view is still on screen: a fingerprint answer that comes after it went sends nothing.
    val shown = remember(item.mark) { java.util.concurrent.atomic.AtomicBoolean(true) }
    DisposableEffect(item.mark) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!sending) onBack() }
    BackHandler(onBack = back)
    // The entry and the sites' names are read side by side; the entry shows first, the names fill in when they come.
    if (Approvals.opensHere(item)) {
        LaunchedEffect(item.mark, pageVersion) {
            pageLoaded = false
            val kept = OfflineReads.read({ it != null }) { server.entry(item.name) }
            page = kept.value
            pageAsOf = kept.asOf
            pageLoaded = true
        }
        LaunchedEffect(item.mark, pageVersion) {
            val kept = OfflineReads.read({ it.isNotEmpty() }) { server.sites() }
            sites = kept.value
            sitesAsOf = kept.asOf
        }
    }
    // "I have looked" belongs to one version of one entry.
    var seen by remember(item.mark, page?.revision, sentVersion) { mutableStateOf(false) }

    /** [verdict] sent under [id] with [args]: the first send, and the page's own resend of a `busy` one (SD5: the same request). */
    fun send(verdict: Verdict, key: String, id: String, args: Map<String, String?>, cause: String?) {
        onSending(true)
        scope.launch {
            try {
                val (result, code) = withContext(Dispatchers.IO) { server.decide(id, verdict, args) }
                val answer = Approvals.said(verdict, result, code, cause)
                if (!answer.keepId) InboxIds.forget(key)
                if (perhapsDone(answer, result, code)) onMine()
                // N26: the reason is typed on this page, then the rejection goes again (a new request: it carries the reason).
                if (answer.reason) {
                    whyStep = false
                    rejecting = verdict
                    trouble = answer.sentence
                } else {
                    step = OtherApprovals.next(code).takeIf { !answer.done }
                    said = verdict to answer
                }
                // H4: no longer waiting for this person: the list is read again, and only "Back to the list" stays.
                if (answer.done || answer.reread) onDecided()
            } finally {
                onSending(false) // also when the screen went meanwhile: a waiting alert is never held for ever
            }
        }
    }

    fun decide(verdict: Verdict) {
        val entry = page ?: return
        if (busy || asOf != null || !Approvals.decidable(entry)) return
        val reasonAsked = rejecting == verdict
        Approvals.remarkProblem(verdict, remark, reasonAsked)?.let { trouble = it; return }
        trouble = null
        asking = true
        // A remark goes only with a flag, or with a rejection the server asked a reason for.
        val words = if (verdict == Verdict.FLAG || reasonAsked) remark else ""
        val cause = whyCause.takeIf { verdict == Verdict.REJECT && server.takesCause() }
        sign(Approvals.question(verdict, entry, sites, words, item.hr?.checkoutOnly == true, cause)) { signed, why ->
            // The view went while the question was open: nothing is sent.
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                trouble = why
                return@sign
            }
            val key = Approvals.idKey(verdict, entry, words, cause)
            val id = InboxIds.of(key)
            val args = Approvals.args(verdict, entry, words, id, cause)
            sent = SentDecision(key, id) { send(verdict, key, id, args, cause) }
            send(verdict, key, id, args, cause)
        }
    }

    if (confirm && onSignOut != null) SignOutDialog(onSignOut = { confirm = false; onSignOut() }, onCancel = { confirm = false })
    InboxPage {
        TopBar(onBack = back)
        Text(Approvals.heading(item), style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        Text(Approvals.rowLine(item, now), style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
        val answer = said
        val entry = page
        when {
            answer != null -> {
                val (verdict, words) = answer
                DecisionAnswer(words)
                when (step) {
                    ThenStep.CHECK_IN -> if (onCheckIn != null) MainButton("Check in", onCheckIn) else Notice(StatusKind.INFO, OtherApprovals.CHECK_IN_WHERE)
                    ThenStep.SIGN_OUT -> if (onSignOut != null) MainButton("Sign out", { confirm = true })
                    null -> Unit
                }
                NotSettled(words, sent, sending, server::status, arrived = { said = verdict to Approvals.HAS_ARRIVED; onDecided() }) { said = null; decide(verdict) }
                // A new look at a new version: no flag or reason page left open from before; "I have looked" again.
                if (words.lookAgain) MainButton("Look at it again", { said = null; seen = false; flagging = false; rejecting = null; whyStep = false; whyCause = null; trouble = null; pageVersion++ })
                OutlineButton("Back to the list", back)
            }
            !Approvals.opensHere(item) -> {
                // What it is in plain words, never the bare record name (walk R1).
                Notice(StatusKind.INFO, Approvals.notHere(item, null)!!)
                // MD, 13 Dec: never a web pointer; it stays in the list.
                OutlineButton("Back to the list", back)
            }
            !pageLoaded -> Status(StatusKind.WAIT, "Reading the entry.")
            entry == null -> {
                AutoRecover(true) { pageVersion++ }
                Notice(StatusKind.NONE, "This could not be read: no connection, or it no longer waits for you. ${Recovery.BY_ITSELF}")
                QuietRetry { pageVersion++ }
            }
            else -> KeptCopy(asOf, {
                pageVersion++
                if (rowAsOf != null) onDecided() // the list read again: the row as the server says it now
            }, why = if (hrReason) OfflineCopies.Why.HR_NOT_READ else OfflineCopies.Why.NO_CONNECTION) {
                Text(entry.employeeName, style = MaterialTheme.typography.titleMedium, color = Look.Ink)
                Text(listOfNotNull(Format.date(entry.attendanceDate), Approvals.siteLabel(entry, sites), Approvals.shiftLabel(entry, sites)).joinToString(", "), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                val state = EntryState.of(entry.state)
                Status(attendanceKind(state.tone), state.word)
                Panel { for (line in Approvals.lines(entry)) Text(line, style = MaterialTheme.typography.bodyLarge) }
                for (caution in Approvals.cautions(entry, sites)) Status(StatusKind.WARN, caution)
                // b128: the entry's photo on request, before any decision (as My team's entry page shows it).
                EntryPhoto(entry.name, entry.hasPhoto, { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.photo(name) }) } })
                above()
                val choices = Approvals.choices(item, entry)
                val why = Approvals.notHere(item, entry)
                val asked = rejecting
                // SD13 (cleanup 3.62 a): the outbox still keeps this entry's signed decision: said so, no button.
                val held = heldDecision(ENTRY_DECISIONS, entry.name)
                when {
                    // The decision is on its way: no button, and the line says why Back waits.
                    sending -> Status(StatusKind.WAIT, "Sending your decision. Wait for the answer.")
                    held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
                    why != null -> {
                        Notice(StatusKind.INFO, why)
                        // R10 (MD, 13 Dec): never the web: read again. HR's row comes with the list: back to it, read anew.
                        MainButton("Read it again", {
                            if (item.reason == Approvals.HR_REASON) {
                                onDecided()
                                onBack()
                            } else {
                                pageVersion++
                            }
                        })
                    }
                    // b34: shown from the kept copy: decisions need a connection; nothing is sent.
                    asOf != null -> Notice(StatusKind.NONE, if (hrReason) HR_NOT_READ_DECIDE else NEEDS_CONNECTION_DECIDE)
                    // Without the version seen, a decision could land on a newer one: only reading again is offered.
                    !Approvals.decidable(entry) -> {
                        Notice(StatusKind.WARN, Approvals.NO_VERSION)
                        MainButton("Read it again", { pageVersion++ })
                    }
                    flagging -> {
                        Text("What is wrong? The project manager reads this.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                        ReasonField(remark, { remark = it.take(Attendance.MAX_REMARKS + 1) }, "Your remark (needed)")
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        MainButton("Flag with your fingerprint", { decide(Verdict.FLAG) })
                        OutlineButton("Do not flag", { flagging = false; trouble = null })
                    }
                    // F5 (P316): after Reject, the optional Why (one row of four, nothing chosen at first), then the fingerprint.
                    whyStep && seen && Verdict.REJECT in choices -> {
                        Text(Exceptions.WHY_OPTIONAL, style = MaterialTheme.typography.labelLarge, color = Look.Ink)
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            for (cause in Exceptions.REJECT_CAUSES) ChoiceChip(Exceptions.causeWord(cause), cause == whyCause, { whyCause = if (cause == whyCause) null else cause })
                        }
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        OutlineButton("Reject with your fingerprint", { decide(Verdict.REJECT) }, danger = true)
                        OutlineButton("Do not reject", { whyStep = false; whyCause = null; trouble = null })
                    }
                    // Only after "I have looked", and only for a decision the server still offers here.
                    asked != null && seen && asked in choices -> {
                        Text("Why do you reject it? The reason is sent with the rejection.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                        ReasonField(remark, { remark = it.take(Attendance.MAX_REMARKS + 1) }, "Your reason (needed)")
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        OutlineButton("Reject with your fingerprint", { decide(asked) }, danger = true)
                        OutlineButton("Do not reject", { rejecting = null; trouble = null })
                    }
                    else -> {
                        trouble?.let { Notice(StatusKind.WARN, it) }
                        // Every decision is offered only after the person says they looked: each moves the entry on,
                        // and a rejection is final.
                        SwitchRow("I have looked at everything above", "Needed before you can decide.", seen, { seen = it })
                        if (seen) for (verdict in choices) when (verdict) {
                            Verdict.APPROVE, Verdict.VERIFY, Verdict.HR_APPROVE -> MainButton("${verdict.word} with your fingerprint", { decide(verdict) })
                            // F5 (P316): a server that takes the Why shows it first; any other rejects at once, as before.
                            Verdict.REJECT -> if (server.takesCause()) OutlineButton("Reject", { trouble = null; whyStep = true }, danger = true)
                                else OutlineButton("Reject with your fingerprint", { decide(verdict) }, danger = true)
                            Verdict.HR_REJECT -> OutlineButton("Reject with your fingerprint", { decide(verdict) }, danger = true)
                            Verdict.FLAG -> OutlineButton("Flag", { trouble = null; flagging = true }, danger = true)
                        }
                    }
                }
            }
        }
    }
}

/** b34: an Inbox row from the copy while HR's part of the live list could not be read: nothing is decided on it. */
internal const val HR_NOT_READ_DECIDE = "Nothing can be decided until HR's part of the list is read again."

/** b128: Inbox's rows for Faces to check, one per kind with something waiting (counts only); each opens Faces to check. */
@Composable
internal fun FaceRows(faces: FaceWork, onOpen: () -> Unit) {
    if (faces.toConfirm > 0) RowCard(R.drawable.ic_person, "$FACES_TO_CONFIRM: ${faces.toConfirm}", "New face registrations wait for your fingerprint.", pill = StatusKind.WAIT to "Waiting", chevron = true, minHeight = 84.dp, onClick = onOpen)
    if (faces.photos > 0) RowCard(R.drawable.ic_groups, "$PHOTOS_TO_CHECK: ${faces.photos}", "The face match was not sure. Check them in Faces to check.", pill = StatusKind.WAIT to "Waiting", chevron = true, minHeight = 84.dp, onClick = onOpen)
}

internal const val FACES_TO_CONFIRM = "Faces to confirm"
internal const val PHOTOS_TO_CHECK = "Team photos to check"
