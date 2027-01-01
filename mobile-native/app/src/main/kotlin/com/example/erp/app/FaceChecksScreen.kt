package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.runtime.movableContentOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.dp
import com.example.erp.core.FaceQueue
import com.example.erp.core.FaceRegistration
import com.example.erp.core.HrRead
import com.example.erp.core.Inbox
import com.example.erp.core.Outcome
import com.example.erp.core.Part
import com.example.erp.core.QueuedCapture
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingRegistration
import com.example.erp.core.Why
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** What Faces to check shows, as read: who reads ([me], never shown), the waiting registrations and photos, the sites' labels. */
class FaceChecks(val me: String?, val registrations: List<WaitingRegistration>, val captures: List<QueuedCapture>, val labels: Map<String, String>) {
    fun place(site: String?): String? = site?.let { labels[it] ?: it }

    /** P290: a registration's site by name: the server's `site_label`, else the person's own label; never the ID. */
    fun place(r: WaitingRegistration): String? = r.siteLabel ?: r.site?.let { labels[it] }

    /** The person is a project manager somewhere (has a team photo queue); the HR Head as such is not. */
    val approver: Boolean get() = labels.isNotEmpty()
}

/**
 * Faces to check (piece 2) against the server (rules in core `FaceRegistration` R16, R17 and `FaceQueue`): [reader]
 * for the lists (GET), [writer] for a decision through the one [Saver] with its trace and request ID. Blocks: off the
 * main thread. Nothing is kept; an S10 capture photo is read into memory only ([photo], Q9).
 */
class ServerFaceChecks(
    private val reader: Transport, writer: Transport, tracer: Tracer,
    /** Q9: one picture (GET) in memory only, its refusal handed to the third argument ([Account.picture]). */
    private val picture: (String, Map<String, String?>, (Reply.Answer) -> Unit) -> ByteArray? = { _, _, _ -> null },
) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /** Q9, Q11: the waiting [capture]'s photo, decoded in memory only (never a file), or the sentence why not and its code. */
    fun photo(capture: QueuedCapture): PhotoRead {
        var refusal: Reply.Answer? = null
        val bytes = picture(FaceQueue.PHOTO, FaceQueue.photoArgs(capture)) { refusal = it }
        val shown = bytes?.let(ServerAttendance::decoded)
        val code = refusal?.fields?.get("code")
        return if (shown != null) PhotoRead(shown, null, null) else PhotoRead(null, FaceQueue.photoRefusal(refusal?.status, code), code)
    }

    private fun fields(method: String, args: Map<String, String?> = emptyMap()): Pair<Map<String, String?>?, Why?> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        HrRead.why(reply)?.let { return null to it }
        return (reply as Reply.Answer).fields to null
    }

    fun read(): Part<FaceChecks> {
        val (boot, bootWhy) = fields(ServerAttendance.BOOTSTRAP)
        if (boot == null) return Part.Missing(bootWhy ?: Why.UNREADABLE)
        val me = boot["user"]?.trim()?.takeIf { it.isNotEmpty() } ?: return Part.Missing(Why.UNREADABLE)
        // The sites where the person is the project manager: each has its own queue (the server needs the site).
        val sites = FaceQueue.approverSites(ServerAttendance.nested(boot["sites"])) ?: return Part.Missing(Why.UNREADABLE)
        val (regs, regsWhy) = fields(FaceRegistration.PENDING)
        if (regs == null) return Part.Missing(regsWhy ?: Why.UNREADABLE)
        val registrations = FaceRegistration.pending(ServerAttendance.nested(regs["registrations"])) ?: return Part.Missing(Why.UNREADABLE)
        val captures = sites.keys.flatMap { site ->
            val (rows, why) = fields(FaceQueue.PENDING, FaceQueue.pendingArgs(site))
            if (rows == null) return Part.Missing(why ?: Why.UNREADABLE)
            FaceQueue.captures(ServerAttendance.nested(rows["value"])) ?: return Part.Missing(Why.UNREADABLE)
        }
        return Part.Shown(FaceChecks(me, registrations, captures, sites))
    }

    /** One decision under [id] (also the tracking number), and the refusal's `code` when the server gave one. */
    fun decide(id: String, action: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> {
        FaceCheckIds.sending = true
        try {
            return saver.save(id, action, method, args) to codes.take(id)
        } finally {
            FaceCheckIds.sending = false
        }
    }
}

/** Q9: a photo read for the page: the picture, or the sentence why not and the server's code. */
class PhotoRead(val image: ImageBitmap?, val sentence: String?, val code: String?)

/** The request ID of each decision not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object FaceCheckIds {
    private val ids = HashMap<String, String>()

    /** A decision is on its way (set in the background call itself): no page offers another meanwhile. */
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

/** A decision to send, or sent without a final answer: exactly these fields go (again) under the request ID of [key]. */
private class Decision(val method: String, val action: String, val key: String, val args: Map<String, String?>, val done: String, val signWords: String)

/** What a page shows: one of [reg] and [cap], with the list it came from. */
private class Opened(val checks: FaceChecks, val reg: WaitingRegistration?, val cap: QueuedCapture?) {
    val key: String = reg?.let(::regKey) ?: capKey(cap!!)
}

private fun regKey(r: WaitingRegistration) = "r:${r.employee}"
private fun capKey(c: QueuedCapture) = "c:${c.name}"
private fun regTitle(r: WaitingRegistration) = r.employeeName ?: r.employee

/**
 * Faces to check under More, for a site's project manager only (core `Access.faceChecks`): the face registrations to
 * confirm and the team photos the face match was not sure about. A tap opens one; each decision is signed with the
 * fingerprint. From 840 dp the list stays at the left (40 %) and the open one at the right (60 %). No screenshot.
 */
@Composable
fun FaceChecksScreen(
    server: ServerFaceChecks, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit,
    /** The admin's `face_approve_on_phone` (B69, core `FaceQueue` Q8); the server still decides each approval. */
    approveOnPhone: Boolean = false,
    /** Q8: the server said `approve_off`: the settings are read again (the start answer), so the switch follows the admin's. */
    onSwitchedOff: () -> Unit = {},
) {
    KeepOffScreenshots()
    var version by remember { mutableIntStateOf(0) }
    var read by remember { mutableStateOf<Part<FaceChecks>?>(null) }
    // The open registration or photo, as it was when it was opened: a list read again meanwhile does not change it.
    var open by remember { mutableStateOf<Opened?>(null) }
    // A refusal sent the person back to the list: its sentence stays on top of the list read again.
    var said by remember { mutableStateOf<String?>(null) }
    // Q8: the server refused an approval with `approve_off`: Approve stays hidden here until the settings say on again.
    var switchedOff by remember(approveOnPhone) { mutableStateOf(false) }
    val currentSwitchedOff by rememberUpdatedState(onSwitchedOff)
    val currentSign by rememberUpdatedState(sign)
    // Ends after OfflineReads.LIMIT_MS with the no-connection words. `within`, never `read`: nothing of it is kept on the phone.
    LaunchedEffect(version) { read = OfflineReads.within({ Part.Missing(Why.NO_CONNECTION) }) { server.read() } }
    val again: () -> Unit = { read = null; version++ }
    // Whenever a decision ends, the list is read again; an open page keeps what it showed (its own copy) and its answer.
    var wasSending by remember { mutableStateOf(FaceCheckIds.sending) }
    LaunchedEffect(FaceCheckIds.sending) {
        if (wasSending && !FaceCheckIds.sending) again()
        wasSending = FaceCheckIds.sending
    }
    val wide = with(LocalDensity.current) { LocalWindowInfo.current.containerSize.width.toDp() } >= 840.dp
    val key = open?.key
    // One page for both widths: a rotation or split screen during a send keeps it (its scope, its answer).
    val page = remember(key) {
        val o = open ?: return@remember null
        movableContentOf {
            DecisionPage(
                server, o.checks, o.reg, o.cap, approveOnPhone && !switchedOff, { what, done -> currentSign(what, done) },
                onBack = { open = null },
                // SD13 (Opus review 4): the outbox finished this page's held decision: back to the list, read again.
                onHeldEnded = { open = null; again() },
                // Q11 (Opus review 5): the photo refused `approve_off`: as a refused approval, the switch is read again.
                onSwitchedOff = { switchedOff = true; currentSwitchedOff() },
                onRefused = { sentence, code ->
                    if (code == FaceQueue.APPROVE_OFF_CODE) { switchedOff = true; currentSwitchedOff() }
                    said = sentence; open = null; again()
                },
            )
        }
    }
    val list = @Composable {
        Page(onBack = { if (!FaceCheckIds.sending) onLeave() }, "Faces to check", padding = if (wide) 20.dp else Look.Gap) {
            said?.let { Notice(StatusKind.BAD, it) }
            when (val now = read) {
                null -> Status(StatusKind.WAIT, "Reading what waits for you.")
                // The list alone reads again by itself (an open page keeps its own copy and what was typed), never while a decision is on its way.
                // [said], or on a tablet the open one's answer, may stand beside the list.
                is Part.Missing -> MissingRead(now.why, again = { if (!FaceCheckIds.sending) again() }, sent = said != null || open != null, tap = again)
                is Part.Shown -> FaceLists(now.value, key, onOpen = { if (!FaceCheckIds.sending) { said = null; open = it } }, again)
            }
        }
    }
    if (wide) {
        Row(Modifier.fillMaxSize()) {
            Box(Modifier.weight(0.4f).fillMaxHeight()) { list() }
            VerticalDivider(color = Look.Line, thickness = Look.LineWidth)
            Box(Modifier.weight(0.6f).fillMaxHeight()) {
                if (page != null) page() else Panel(Modifier.widthIn(max = 420.dp).padding(20.dp)) {
                    IconTile(R.drawable.ic_person)
                    Text("What you open is shown here.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                }
            }
        }
    } else if (page != null) {
        page()
    } else {
        list()
    }
}

@Composable
private fun Page(onBack: () -> Unit, title: String, padding: androidx.compose.ui.unit.Dp = Look.Gap, content: @Composable () -> Unit) {
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding().verticalScroll(rememberScrollState()).padding(padding)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            TopBar(onBack = onBack)
            Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            content()
        }
    }
}

@Composable
private fun FaceLists(checks: FaceChecks, selected: String?, onOpen: (Opened) -> Unit, again: () -> Unit) {
    Text(if (checks.approver) "Confirm new face registrations, and check team photos the face match was not sure about. Each decision needs your fingerprint."
        else "Confirm new face registrations. Each decision needs your fingerprint.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
    SectionHeader("Registrations to confirm")
    if (checks.registrations.isEmpty()) Notice(StatusKind.OK, "No face registrations wait for you.")
    for (r in checks.registrations) {
        val line = listOfNotNull(checks.place(r), FaceRegistration.kindWords(r.kind)).joinToString(", ")
        RowCard(R.drawable.ic_person, regTitle(r), line, pill = StatusKind.WAIT to "Waiting", selected = selected == regKey(r), chevron = true, onClick = { onOpen(Opened(checks, r, null)) })
    }
    // P290: the HR Head (no site as project manager) has no team photos; that part is not shown at all.
    if (checks.approver) SectionHeader("Team photos to check")
    if (checks.approver && checks.captures.isEmpty()) Notice(StatusKind.OK, "No team photos wait for you.")
    for (c in checks.captures) {
        val pill = if (c.suggested != null) StatusKind.INFO to "Face match" else StatusKind.WARN to "No face match"
        RowCard(R.drawable.ic_groups, "Team photo, ${checks.place(c.site) ?: "no site"}", FaceQueue.taken(c), pill = pill, selected = selected == capKey(c), chevron = true, onClick = { onOpen(Opened(checks, null, c)) })
    }
    ReadAgain(null, again)
}

/**
 * One registration ([reg]) or one team photo ([cap]) and its decisions. [onBack] leads to the list; [onRefused] goes
 * back to it with the refusal's sentence and reads it again (whatever the refusal, what is on screen may be out of date).
 */
@Composable
private fun DecisionPage(
    server: ServerFaceChecks, checks: FaceChecks, reg: WaitingRegistration?, cap: QueuedCapture?, approveOnPhone: Boolean,
    sign: (String, (Boolean, String?) -> Unit) -> Unit, onBack: () -> Unit, onRefused: (String, String?) -> Unit,
    onHeldEnded: () -> Unit = onBack, onSwitchedOff: () -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    var reason by remember { mutableStateOf("") }
    var answer by remember { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    var onWay by remember { mutableStateOf(false) }
    var kept by remember { mutableStateOf<Decision?>(null) }
    // Read when asked, not when drawn: two taps in one frame open one fingerprint question.
    fun busy() = asking || onWay || FaceCheckIds.sending
    // Q9: the capture's photo, in memory only and for this page only: gone with the page (back, lock, sign-out).
    var photo by remember { mutableStateOf<ImageBitmap?>(null) }
    // Q10: the photo was opened on this page, so Approve may be pressed (the server checks it too: `photo_not_seen`).
    var photoSeen by remember { mutableStateOf(false) }
    var photoSaid by remember { mutableStateOf<String?>(null) }
    var opening by remember { mutableStateOf(false) }
    val onScreen = remember { AtomicBoolean(true) }
    DisposableEffect(Unit) { onDispose { onScreen.set(false); photo = null; FingerprintQuestion.left(asking) } } // b77: its open question is closed
    // SD13 (cleanup 3.62 a): the outbox still keeps this one's signed decision: said so, no button.
    val held = if (reg != null) heldDecision(setOf(FaceRegistration.DECIDE), reg.employee, "employee") else heldDecision(setOf(FaceQueue.RESOLVE, FaceQueue.REJECT), cap?.name)
    WhenHeldEnds(held, onWay, kept = answer?.second == SignedDecision.KEPT, onHeldEnded)

    fun openPhoto(c: QueuedCapture) {
        if (opening) return
        opening = true
        photoSaid = null
        scope.launch {
            try {
                val read = withContext(Dispatchers.IO) { server.photo(c) }
                photo = read.image
                if (read.image != null) photoSeen = true
                photoSaid = read.sentence
                if (read.code == FaceQueue.APPROVE_OFF_CODE) onSwitchedOff()
            } finally {
                opening = false
            }
        }
    }
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!(onWay || FaceCheckIds.sending)) onBack() }

    fun send(what: Decision) {
        if (busy()) return
        asking = true
        sign(what.signWords) { signed, trouble ->
            if (!onScreen.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            // The request ID only now (signed): a decision never sent leaves none behind. A retry finds the same one.
            val id = FaceCheckIds.of(what.key)
            val args = what.args + ("request_id" to id)
            onWay = true
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.decide(id, what.action, what.method, args) }
                    when {
                        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> {
                            FaceCheckIds.forget(what.key)
                            kept = null
                            done = true
                            answer = StatusKind.OK to if (Requests.repeated(result.fields)) SAVED_BEFORE else what.done
                        }
                        // SD6 (S10): kept on the phone with its signature; it sends by itself, so no Try again.
                        result.kept -> {
                            kept = null
                            answer = StatusKind.WAIT to result.sentence
                        }
                        // No final answer: "Try again" sends exactly this again, under the same request ID.
                        result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED || code == "in_progress" -> {
                            kept = what
                            answer = StatusKind.NONE to (Requests.sentence(code) ?: result.sentence)
                        }
                        else -> {
                            FaceCheckIds.forget(what.key)
                            // The key phone's guard (`away_today`, `key_suspended` come as 401) before "signed out".
                            val sentence = if (code !in FaceRegistration.KEY_PHONE && result.outcome == Outcome.NOT_SIGNED_IN) result.sentence
                                else if (reg != null) FaceRegistration.decideRefusal(code, result.sentence) else FaceQueue.refusal(code, result.sentence)
                            onRefused(sentence, code)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    val title = reg?.let(::regTitle) ?: "Team photo, ${checks.place(cap?.site) ?: "no site"}"
    Page(back, title) {
        if (reg != null) RegistrationFacts(checks, reg) else if (cap != null) CaptureFacts(cap)
        if (cap != null && FaceQueue.photoOffered(cap, checks.me, approveOnPhone)) {
            val shown = photo
            if (shown != null) {
                Image(shown, contentDescription = "The photo of this team photo", modifier = Modifier.fillMaxWidth(), contentScale = ContentScale.FillWidth)
            } else {
                OutlineButton(if (opening) "Opening the photo." else FaceQueue.SEE_PHOTO, { openPhoto(cap) })
            }
            photoSaid?.let { Status(StatusKind.WARN, it) }
        }
        answer?.takeIf { !(held && it.second == SignedDecision.KEPT) }?.let { (kind, words) -> Notice(kind, words) }
        val retry = kept
        when {
            onWay || FaceCheckIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            held -> Notice(StatusKind.WAIT, SignedDecision.KEPT)
            retry != null -> {
                retry.args["reason"]?.let { Text("Reason: $it", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
                MainButton("Try again", { send(retry) })
            }
            reg != null -> RegistrationButtons(reg, checks.me, reason, { reason = it }) { confirm ->
                val args = FaceRegistration.decideArgs(reg.employee, confirm, reason, reg.version, "")
                if (args == null) {
                    answer = StatusKind.WARN to (FaceRegistration.reasonProblem(reason) ?: "Nothing to decide.")
                } else {
                    val word = if (confirm) "Confirm" else "Reject"
                    val key = listOf(FaceRegistration.DECIDE, reg.employee, reg.version, word, args["reason"]).joinToString("\n")
                    send(Decision(FaceRegistration.DECIDE, "$word face registration", key, args - "request_id", if (confirm) FaceRegistration.CONFIRMED else FaceRegistration.REJECTED,
                        "$word the face of ${regTitle(reg)}" + args["reason"]?.let { ". Reason: ${Inbox.short(it)}" }.orEmpty()))
                }
            }
            cap != null -> CaptureButtons(cap, checks.me, approveOnPhone, photoSeen, reason, { reason = it }, onApprove = {
                FaceQueue.resolveArgs(cap, checks.me, "")?.takeIf { FaceQueue.approveReady(cap, photoSeen) }?.let { args ->
                    send(Decision(FaceQueue.RESOLVE, "Approve team photo", listOf(FaceQueue.RESOLVE, cap.name, args["employee"]).joinToString("\n"), args - "request_id",
                        FaceQueue.approved(cap), "${FaceQueue.approveWords(cap)}: team photo, ${FaceQueue.taken(cap)}"))
                }
            }, onReject = {
                val args = FaceQueue.rejectArgs(cap, checks.me, reason, "")
                if (args == null) answer = StatusKind.WARN to (FaceQueue.reasonProblem(reason) ?: "Nothing to decide.")
                else send(Decision(FaceQueue.REJECT, "Reject team photo", listOf(FaceQueue.REJECT, cap.name, args["reason"]).joinToString("\n"), args - "request_id",
                    FaceQueue.REJECTED, "Reject the team photo. Reason: ${Inbox.short(args["reason"].orEmpty())}"))
            })
        }
    }
}

@Composable
private fun RegistrationFacts(checks: FaceChecks, r: WaitingRegistration) {
    checks.place(r)?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    FaceRegistration.kindWords(r.kind)?.let { Text("$it.", style = MaterialTheme.typography.bodyLarge, color = Look.Ink) }
    FaceRegistration.registeredWords(r)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    FaceRegistration.requestedWords(r)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    r.requestReason?.let { Text("Reason given: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    if (r.replacesAFace) Notice(StatusKind.INFO, FaceRegistration.REPLACES)
}

@Composable
private fun RegistrationButtons(r: WaitingRegistration, me: String?, reason: String, onReason: (String) -> Unit, onDecide: (confirm: Boolean) -> Unit) {
    if (!r.mayDecide) {
        Notice(StatusKind.INFO, FaceRegistration.cannotDecide(r, me))
        return
    }
    MainButton("Confirm with your fingerprint", { onDecide(true) })
    ReasonField(reason, onReason, "Reason to reject (up to 500 characters)")
    OutlineButton("Reject with your fingerprint", { onDecide(false) }, danger = true)
}

@Composable
private fun CaptureFacts(c: QueuedCapture) {
    Text(FaceQueue.taken(c), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
    if (c.capturedOffline) Status(StatusKind.INFO, "Taken without signal.")
    FaceQueue.placeWords(c)?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    c.note?.let { Text("Note: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
    Status(if (c.suggested != null) StatusKind.INFO else StatusKind.WARN, FaceQueue.matchWords(c))
}

@Composable
private fun CaptureButtons(c: QueuedCapture, me: String?, approveOnPhone: Boolean, photoSeen: Boolean, reason: String, onReason: (String) -> Unit, onApprove: () -> Unit, onReject: () -> Unit) {
    if (!FaceQueue.open(c, me)) {
        Notice(StatusKind.INFO, if (me != null && c.capturedBy == me) FaceQueue.OWN else "Nothing to decide.")
        return
    }
    if (FaceQueue.approveShown(c, me, approveOnPhone)) {
        val ready = FaceQueue.approveReady(c, photoSeen)
        // Q10 (R19): every row's photo is opened above first; none kept: only Reject.
        when {
            !c.hasPhoto -> Notice(StatusKind.INFO, FaceQueue.NO_PHOTO)
            !ready -> Notice(StatusKind.INFO, FaceQueue.PHOTO_FIRST)
        }
        MainButton(FaceQueue.approveWords(c), onApprove, enabled = ready)
    } else if (FaceQueue.anotherDecides(c, approveOnPhone)) {
        Notice(StatusKind.INFO, FaceQueue.ANOTHER_DECIDES)
    } else if (!approveOnPhone && c.suggested != null) {
        Notice(StatusKind.INFO, FaceQueue.APPROVE_OFF)
    }
    ReasonField(reason, onReason, "Reason to reject (up to 500 characters)")
    OutlineButton("Reject", onReject, danger = true)
}
