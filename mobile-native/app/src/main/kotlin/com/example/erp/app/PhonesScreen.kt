package com.example.erp.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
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
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.AdminUsers
import com.example.erp.core.ComputerChange
import com.example.erp.core.ComputerChanges
import com.example.erp.core.SettingsPage
import com.example.erp.core.SetupOptions
import com.example.erp.core.SiteForm
import com.example.erp.core.SiteRow
import com.example.erp.core.BlockResult
import com.example.erp.core.Presence
import com.example.erp.core.FacePhoneRow
import com.example.erp.core.Format
import com.example.erp.core.Outcome
import com.example.erp.core.PhoneStep
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Receivers
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.TestMessage
import com.example.erp.core.Tone
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** A list as read: [value] with the time it was read, or [problem] in words ([offline]: no connection) and [why] the server gave none. [waits]: why it can be read again by itself (core `Recovery.waits`), null: only by a tap. [keeps]: the list read before may be shown again later (core `Recovery.keeps`); not after a refusal. */
class Listed<out T>(
    val value: T?, val problem: String?, val offline: Boolean = false, val at: LocalDateTime = LocalDateTime.now(), val why: com.example.erp.core.Why? = null,
    val waits: com.example.erp.core.Why? = if (offline) com.example.erp.core.Why.NO_CONNECTION else null,
    val keeps: Boolean = waits != null,
)

/**
 * The admin's lists against the server (rules in core `AdminLists`): [reader] for the lists and the receiver's test
 * message (GET), [writer] for Remove, Lift and Block through the one [Saver] with its trace and request ID. [openSms]
 * opens the phone's messaging app with the number and the text filled in (`ACTION_SENDTO` `smsto:`, no SMS
 * permission). [user]: who is signed in (never shown), so nobody is offered to block themself. Blocks: off the main
 * thread. Nothing is kept.
 */
class ServerAdminLists(
    private val reader: Transport, writer: Transport, tracer: Tracer,
    val openSms: (to: String, text: String) -> Boolean, val user: () -> String? = { null },
) {
    // The HTTP status of each step's last answer, by its tracking number: a bare 404 has no code (review M1).
    private val statuses = java.util.concurrent.ConcurrentHashMap<String, Int>()
    private val codes = RefusalCodes { method, args, id ->
        com.example.erp.core.ApprovedDays.clockAhead(method, writer.call(method, args, id)).also { reply -> if (reply is Reply.Answer) statuses[id] = reply.status else statuses.remove(id) }
    }
    private val saver = Saver(tracer, codes)

    private fun <T> read(method: String, args: Map<String, String?> = emptyMap(), parse: (Map<String, String?>) -> T?): Listed<T> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        AdminLists.listProblem(reply)?.let { return Listed(null, it, offline = reply is Reply.NoConnection, why = com.example.erp.core.HrRead.why(reply), waits = com.example.erp.core.Recovery.waits(reply), keeps = com.example.erp.core.Recovery.keeps(reply)) }
        return parse((reply as Reply.Answer).fields)?.let { Listed(it, null) } ?: Listed(null, com.example.erp.core.Why.UNREADABLE.sentence)
    }

    fun phones(): Listed<List<FacePhoneRow>> = read(AdminLists.PHONES) { AdminLists.phones(ServerAttendance.nested(it["items"])) }

    fun receivers(): Listed<Receivers> = read(AdminLists.RECEIVERS) { AdminLists.receivers(ServerAttendance.nested(it["items"]), it["limit"], it["silent_after_s"]) }

    /** The test message for [receiver], or why there is none (its refusal in words). */
    fun testMessage(receiver: String): Pair<TestMessage?, String?> {
        val reply = reader.call(AdminLists.RECEIVER_TEST, mapOf("receiver" to receiver), UUID.randomUUID().toString())
        if (reply is Reply.Answer && reply.status !in 200..299) AdminLists.testRefusal(reply.fields["code"])?.let { return null to it }
        // Something was asked for, not only read: a 429 keeps a save's words.
        com.example.erp.core.HrRead.why(reply)?.let { return null to if (it == com.example.erp.core.Why.SLOW_DOWN) com.example.erp.core.SlowDown.SLOW_DOWN else it.sentence }
        return AdminLists.testMessage((reply as Reply.Answer).fields)?.let { it to null } ?: (null to com.example.erp.core.NumberCheck.BAD_NUMBER)
    }

    /** One step under [id] (also the tracking number), and the refusal's `code` (a bare 404: `not_found`). */
    fun send(id: String, step: PhoneStep, args: Map<String, String?>): Pair<SaveResult, String?> = save(
        id, step.button,
        when (step) {
            PhoneStep.REMOVE -> AdminLists.REMOVE
            PhoneStep.LIFT -> AdminLists.LIFT
            PhoneStep.BLOCK -> AdminLists.BLOCK
        },
        args,
    )

    /** b113 (core AdminPhone): the desk users and the roles the admin may give or take; [search] matches a name. */
    fun users(search: String): Listed<AdminUsers> = read(AdminPhone.USERS, search.trim().takeIf { it.isNotEmpty() }?.let { mapOf("search" to it) } ?: emptyMap()) {
        AdminPhone.users(ServerAttendance.nested(it["items"]), it["count"], it["limit"], ServerAttendance.nested(it["assignable"]))
    }

    /** b113: every settings page the phone shows. */
    fun settings(): Listed<List<SettingsPage>> = read(AdminPhone.SETTINGS) { AdminPhone.settings(ServerAttendance.nested(it["pages"])) }

    /**
     * P364: the change the admin started on a computer, under the ID of its QR code; or why there is none, in words.
     * [Listed.why] only where reading again by itself can help (core Recovery R13): never after a refusal.
     */
    fun computerChange(id: String): Listed<ComputerChange> {
        val reply = reader.call(ComputerChanges.READ, mapOf("change" to id), UUID.randomUUID().toString())
        ComputerChanges.problem(reply)?.let { return Listed(null, it, offline = reply is Reply.NoConnection, why = com.example.erp.core.HrRead.why(reply)?.takeIf { com.example.erp.core.Recovery.retries(reply) }, keeps = com.example.erp.core.Recovery.keeps(reply)) }
        val fields = (reply as Reply.Answer).fields
        return ComputerChanges.read(id, fields, ServerAttendance.nested(fields["default"]))?.let { Listed(it, null) } ?: Listed(null, com.example.erp.core.Why.UNREADABLE.sentence)
    }

    /** b113: the sites and the choices for a site (`setup_options`), read together. */
    fun siteSetup(): Listed<Pair<List<SiteRow>, SetupOptions>> {
        val sites = read(com.example.erp.core.HrRead.LIST, AdminPhone.SITE_LIST_ARGS) { AdminPhone.sites(ServerAttendance.nested(it["value"])) }
        val list = sites.value ?: return Listed(null, sites.problem, sites.offline, waits = sites.waits, keeps = sites.keeps)
        val options = read(AdminPhone.SETUP_OPTIONS) { f ->
            fun n(key: String) = ServerAttendance.nested(f[key])
            AdminPhone.options(n("companies"), n("projects"), n("shifts"), n("users"), n("assets"))
        }
        return options.value?.let { Listed(list to it, null) } ?: Listed(null, options.problem, options.offline, waits = options.waits, keeps = options.keeps)
    }

    /** b113: one site with its members and assets, as the form edits it. */
    fun site(name: String): Listed<SiteForm> = read(AdminPhone.SITE_GET, mapOf("doctype" to AdminPhone.SITE_DOCTYPE, "name" to name)) { fields ->
        AdminPhone.site(fields + mapOf("members" to ServerAttendance.nested(fields["members"]), "assets" to ServerAttendance.nested(fields["assets"])))
    }

    /** b113: one signed change of the admin's jobs, as [send]. */
    fun change(id: String, label: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> = save(id, label, method, args)

    /** S6 (MD-2): a receiver added or switched off, as [send]. */
    fun send(id: String, step: com.example.erp.core.ReceiverStep, args: Map<String, String?>): Pair<SaveResult, String?> = save(id, step.button, step.method, args)

    private fun save(id: String, label: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> {
        AdminListIds.sending = true
        try {
            val result = saver.save(id, label, method, args)
            return result to AdminLists.refusedCode(codes.take(id), statuses.remove(id)?.takeIf { result.outcome != Outcome.SAVED && result.outcome != Outcome.STORED_DIFFERENTLY })
        } finally {
            AdminListIds.sending = false
        }
    }
}

/** The request ID of each step not answered for good, in memory only: a retry is the same request. Wiped at sign-out. */
internal object AdminListIds {
    private val ids = HashMap<String, String>()

    /** A step is on its way (set in the background call itself): no phone offers a step meanwhile, also when the screen was left and opened again. */
    var sending by mutableStateOf(false)

    @Synchronized
    fun of(key: String): String = ids.getOrPut(key) { UUID.randomUUID().toString() }

    @Synchronized
    fun forget(key: String) {
        ids.remove(key)
    }

    /** N5: the outbox settled the request [id]: the same step done again is a new request. */
    @Synchronized
    fun forgetId(id: String) {
        ids.values.remove(id)
    }

    @Synchronized
    fun isEmpty() = ids.isEmpty()

    @Synchronized
    fun clear() = ids.clear()
}

internal fun adminTone(tone: Tone) = when (tone) {
    Tone.GOOD -> StatusKind.OK
    Tone.CARE -> StatusKind.WARN
    Tone.WRONG -> StatusKind.BAD
    Tone.PLAIN -> StatusKind.NONE
    Tone.WAITING -> StatusKind.WAIT
}

/** One scrolling page of the admin's lists; who has which phone is personal, so no screenshot ([test]: but for the few pages a test build lets through). [foot] stays under it, never scrolled away. */
@Composable
internal fun AdminPage(onBack: () -> Unit, title: String, foot: (@Composable () -> Unit)? = null, test: TestPage? = null, content: @Composable ColumnScope.() -> Unit) {
    KeepOffScreenshots(test)
    BackHandler(onBack = onBack)
    Column(Modifier.fillMaxSize().imePadding()) {
        Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(Look.Gap)) {
            Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                TopBar(onBack = onBack)
                Text(title, style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
                content()
            }
        }
        foot?.invoke()
    }
}

/** "As of 10:42, no connection.": a list read earlier on this screen, shown while a new reading finds no signal. */
internal fun asOf(at: LocalDateTime) = "As of ${Format.time(at)}, no connection."

/**
 * Reads a list with [read] each time [version] changes; a reading without signal keeps the list read before on this
 * screen (memory only), with its time. Answers what to show, or null while a reading asked for by [version] runs.
 *
 * [byItself]: what found no connection, or was asked to wait ([Listed.waits]), is also read again at a recovery pass,
 * never while a step is on its way; the page then draws it with [ListedProblem]. What
 * is on the screen stays drawn meanwhile (an "as of" list, closed to every step as before, with what was typed beside it).
 */
@Composable
internal fun <T> rememberListed(version: Int, byItself: Boolean = false, read: () -> Listed<T>): Listed<T>? {
    var shown by remember { mutableStateOf<Listed<T>?>(null) }
    var last by remember { mutableStateOf<Listed<T>?>(null) }
    var pass by remember { mutableIntStateOf(0) }
    // A pass's reading runs: no other pass starts, or it would cut a slow reading off again and again.
    var passing by remember { mutableStateOf(false) }
    var readFor by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(version, pass) {
        // A tap or a step asked for this reading: nothing read before is offered while it runs, it may be from before a step landed.
        if (readFor != version) shown = null
        readFor = version
        // b80 (cleanup 3.44b a): a read that hangs ends after OfflineReads.LIMIT_MS with the no-connection words.
        val now = OfflineReads.within({ Listed<T>(null, com.example.erp.core.Why.NO_CONNECTION.sentence, offline = true) }) { read() }
        val before = last
        shown = if (now.offline && before != null) Listed(before.value, asOf(before.at), offline = true, at = before.at) else now
        // A refusal or an unsafe connection ends the list before for good; no connection, "wait" or a failing server keeps it.
        if (now.value != null) last = now else if (!now.keeps) last = null
        passing = false
    }
    AutoRecover(byItself && shown?.waits != null && !passing && !AdminListIds.sending) { passing = true; pass++ }
    return shown
}

/**
 * Why [read] ([rememberListed], [byItself] as there) has no list just read. Where it is read again by itself: its words,
 * that it is, and the quiet "Try again" once the app's own tries slowed down; while a step is on its way, or after
 * anything else (a refusal): the card with "Try again".
 */
@Composable
internal fun ListedProblem(read: Listed<*>, byItself: Boolean = true, again: () -> Unit) {
    val waits = read.waits
    if (waits != null && byItself && !AdminListIds.sending) WaitingRead(waits, read.problem.orEmpty(), tap = again)
    else ActionMessage(if (read.offline) StatusKind.NONE else StatusKind.BAD, read.problem.orEmpty(), "Try again", onAct = again)
}

private fun shownTime(at: LocalDateTime?): String? = at?.let { Format.dateTime(it, LocalDateTime.now()) }

private fun line(phone: FacePhoneRow) = shownTime(phone.lastContact)?.let { "Last contact: $it" } ?: "No contact yet"

/** A step to send, or sent without an answer for good: exactly these fields go (again) under the request ID of [key]. */
private class KeptStep(val step: PhoneStep, val key: String, val args: Map<String, String?>)

/**
 * Admin: Phones (AD5). Every phone with the face part, its state and last contact; one phone with Remove the face
 * part or Lift the removal, and "Block this person now" (MD-3, 8 Dec 2026), each with a reason and signed with the
 * fingerprint, sent once.
 */
@Composable
fun PhonesScreen(server: ServerAdminLists, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, /** SD22: this phone first. */ open: String? = null) {
    var version by remember { mutableIntStateOf(0) }
    // Read again by itself without a connection or when asked to wait; no phone is open then (one opens only from a list just read), and no step is ever sent by it.
    val read = rememberListed(version, byItself = true) { server.phones() }
    var opened by remember { mutableStateOf(open) }
    val again: () -> Unit = { version++ }
    // A step ended that the page on screen did not send (the screen was left and opened again meanwhile): what was read
    // is from before it landed, so the list is read again before anything is offered.
    var wasSending by remember { mutableStateOf(AdminListIds.sending) }
    var sentHere by remember { mutableStateOf(false) }
    LaunchedEffect(AdminListIds.sending) {
        val sending = AdminListIds.sending
        if (wasSending && !sending && !sentHere) again()
        if (!sending) sentHere = false
        wasSending = sending
    }
    val phone = opened?.let { which -> read?.value?.let { all -> all.firstOrNull { it.name == which } } }
    if (phone != null && read?.problem == null) {
        PhonePage(server, phone, sign, onBack = { opened = null }, onFresh = { opened = null; again() }, onSent = { sentHere = true })
        return
    }
    AdminPage(onLeave, "Phones") {
        when {
            read == null -> Status(StatusKind.WAIT, "Reading the phones.")
            read.value == null -> ListedProblem(read, again = again)
            else -> {
                if (read.problem != null) ListedProblem(read, again = again)
                Text("Phones that hold workers' faces. Remove the face part of a lost or stolen phone.", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
                if (read.value.isEmpty()) Notice(StatusKind.INFO, "No phone holds workers' faces.")
                for (row in read.value) {
                    RowCard(R.drawable.ic_phone_lock, row.person, line(row), pill = adminTone(row.state.tone) to row.state.word, chevron = true, onClick = if (read.problem == null) ({ opened = row.name }) else null)
                }
            }
        }
    }
}

@Composable
private fun PhonePage(
    server: ServerAdminLists, phone: FacePhoneRow, sign: (String, (Boolean, String?) -> Unit) -> Unit,
    onBack: () -> Unit, onFresh: () -> Unit, onSent: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var reason by remember(phone.name) { mutableStateOf("") }
    var answer by remember(phone.name) { mutableStateOf<Pair<StatusKind, String>?>(null) }
    var done by remember(phone.name) { mutableStateOf(false) }
    var stale by remember(phone.name) { mutableStateOf(false) }
    var asking by remember(phone.name) { mutableStateOf(false) }
    var onWay by remember(phone.name) { mutableStateOf(false) }
    fun busy() = asking || onWay || AdminListIds.sending
    var kept by remember(phone.name) { mutableStateOf<KeptStep?>(null) }
    // "Block this person now" was chosen: its reason field and button instead of Remove or Lift.
    var blocking by remember(phone.name) { mutableStateOf(false) }
    // The block's answer, step by step (`person_block`'s `steps`).
    var blocked by remember(phone.name) { mutableStateOf<BlockResult?>(null) }
    var sent by remember(phone.name) { mutableStateOf(false) }
    val shown = remember(phone.name) { AtomicBoolean(true) }
    DisposableEffect(phone.name) { onDispose { shown.set(false); FingerprintQuestion.left(asking) } } // b77: its open question is closed
    // b77: Back waits only while a decision is on its way; a fingerprint question that never answers never holds the page (its late answer sends nothing).
    val back = { if (!(onWay || AdminListIds.sending)) (if (sent) onFresh() else onBack()) }
    // SD13, SD22: while the outbox keeps a step on this person or phone there is no button; once it is closed, the list is read again.
    val held = heldWhere(setOf(AdminLists.BLOCK, AdminLists.LIFT)) { (phone.user != null && it["user"] == phone.user) || it["name"] == phone.name }
    WhenHeldEnds(held && !onWay, onFresh) // not while this page sends: the answer is its own

    fun send(what: KeptStep) {
        if (busy()) return
        asking = true
        sign("${what.step.button}: ${phone.person}. Reason: ${what.args["reason"]}") { signed, trouble ->
            if (!shown.get()) return@sign
            asking = false
            if (!signed) {
                answer = StatusKind.NONE to (trouble ?: "Not signed. Nothing was sent.")
                return@sign
            }
            sent = true
            onWay = true
            onSent()
            // The request ID only now (signed): a step never sent leaves none behind. A retry finds the same one.
            val id = AdminListIds.of(what.key)
            val args = what.args + ("request_id" to id)
            scope.launch {
                try {
                    val (result, code) = withContext(Dispatchers.IO) { server.send(id, what.step, args) }
                    // SD6 (S10): kept on the phone with its signature, so no Try again; a block in the words of People's.
                    if (result.kept) {
                        kept = null
                        done = true
                        answer = StatusKind.WAIT to result.sentence
                    } else when (result.outcome) {
                        Outcome.SAVED, Outcome.STORED_DIFFERENTLY -> {
                            AdminListIds.forget(what.key)
                            kept = null
                            done = true
                            if (what.step == PhoneStep.BLOCK) {
                                val read = AdminLists.blockResult(result.fields["code"], ServerAttendance.nested(result.fields["steps"]))
                                blocked = read
                                answer = (if (read.partly) StatusKind.WARN else StatusKind.OK) to read.headline(Requests.repeated(result.fields))
                            } else {
                                answer = StatusKind.OK to (if (Requests.repeated(result.fields)) SAVED_BEFORE else what.step.done)
                            }
                        }
                        // Refused as not safe (certificate, or the phone's clock): nothing left the phone, and the same
                        // request would be refused again, so no Try again; the step can be started afresh later.
                        Outcome.NO_CONNECTION, Outcome.SERVER_FAILED -> if (result.unsafe) {
                            AdminListIds.forget(what.key)
                            kept = null
                            answer = StatusKind.BAD to result.sentence
                        } else {
                            kept = what
                            answer = StatusKind.NONE to result.sentence
                        }
                        else -> if (code == "in_progress") {
                            kept = what
                            answer = StatusKind.NONE to (AdminLists.refusal(what.step, code) ?: result.sentence)
                        } else {
                            AdminListIds.forget(what.key)
                            kept = null
                            stale = AdminLists.stale(what.step, code)
                            answer = StatusKind.BAD to (AdminLists.refusal(what.step, code) ?: result.sentence)
                        }
                    }
                } finally {
                    onWay = false
                }
            }
        }
    }

    AdminPage(back, phone.person) {
        Status(adminTone(phone.state.tone), phone.state.word)
        Text(line(phone), style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
        shownTime(phone.attestedAt)?.let { Text("Registered: $it", style = MaterialTheme.typography.bodyMedium, color = Look.Muted) }
        shownTime(phone.revokedAt)?.let { at ->
            val words = listOfNotNull("Removed: $at" + (phone.revokedBy?.let { " by $it" } ?: ""), AdminLists.kindWords(phone.revokedKind), phone.revokedReason?.let { "Reason: $it" })
            Text(words.joinToString(". ") + ".", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        if (phone.lifted) {
            val words = listOfNotNull((shownTime(phone.liftedAt)?.let { "Lifted: $it" } ?: "Lifted") + (phone.liftedBy?.let { " by $it" } ?: ""), phone.liftReason?.let { "Reason: $it" })
            Text(words.joinToString(". ") + ".", style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        val steps = AdminLists.steps(phone)
        val again = kept
        answer?.let { (kind, words) -> Notice(kind, words) }
        blocked?.lines?.forEach { Status(if (it.ok) StatusKind.OK else StatusKind.BAD, it.words, report = true) }
        when {
            onWay || AdminListIds.sending -> Status(StatusKind.WAIT, "Sending. Wait for the answer.")
            done -> MainButton("Back to the list", back)
            stale -> MainButton("Read the list again", back)
            held -> Notice(StatusKind.WAIT, com.example.erp.core.SignedDecision.noAnswer())
            again != null -> {
                Text("Reason: ${again.args["reason"]}", style = MaterialTheme.typography.bodyLarge, color = Look.Ink)
                MainButton("Try again", { send(again) })
            }
            blocking -> {
                val step = PhoneStep.BLOCK
                Notice(StatusKind.WARN, AdminLists.BLOCK_WARNING)
                ReasonField(reason, { reason = AdminLists.limit(step, it) }, "Reason (5 to 1,000 characters)")
                AdminLists.reasonProblem(step, reason)?.let { if (reason.isNotEmpty()) Status(StatusKind.WARN, it) }
                OutlineButton("Block ${phone.person} now with your fingerprint", {
                    val args = AdminLists.args(phone, step, reason, "")
                    if (args == null) {
                        if (reason.isEmpty()) answer = StatusKind.WARN to (AdminLists.reasonProblem(step, reason) ?: Presence.REASON_SHORT)
                    } else {
                        send(KeptStep(step, AdminLists.idKey(phone, step, reason), args))
                    }
                }, danger = true)
                OutlineButton("Do not block", { blocking = false; reason = ""; answer = null })
            }
            else -> {
                val step = steps.singleOrNull()
                if (step == null) Text("Nothing to do here on the phone.", style = MaterialTheme.typography.bodyLarge, color = Look.Muted)
                else {
                    if (step == PhoneStep.REMOVE) Notice(StatusKind.WARN, AdminLists.REMOVE_WARNING)
                    ReasonField(reason, { reason = AdminLists.limit(step, it) }, if (step == PhoneStep.REMOVE) "Reason (3 to 300 characters)" else "Reason (10 to 300 characters)")
                    AdminLists.reasonProblem(step, reason)?.let { if (reason.isNotEmpty()) Status(StatusKind.WARN, it) }
                    OutlineButton("${step.button} with your fingerprint", {
                        val args = AdminLists.args(phone, step, reason, "")
                        if (args == null) {
                            if (reason.isEmpty()) answer = StatusKind.WARN to (AdminLists.reasonProblem(step, reason) ?: "Nothing to do here on the phone.")
                        } else {
                            send(KeptStep(step, AdminLists.idKey(phone, step, reason), args))
                        }
                    }, danger = step == PhoneStep.REMOVE)
                }
                // MD-3 (8 Dec 2026): the whole person at once; only for a phone whose person the server named, never one's
                // own (review S1; the server's `own_request` stays the backstop).
                if (phone.user != null && phone.user != server.user()) OutlineButton("Block this person now", { blocking = true; reason = ""; answer = null }, danger = true)
            }
        }
    }
}
