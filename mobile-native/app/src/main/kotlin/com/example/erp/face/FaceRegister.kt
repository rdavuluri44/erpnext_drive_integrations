package com.example.erp.face

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.Checkbox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.ui.Alignment
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import com.example.erp.app.AppDialog
import com.example.erp.app.FaceRegistrar
import com.example.erp.app.ServerFaceUnanswered
import com.example.erp.app.ActionMessage
import com.example.erp.app.AutoRecover
import com.example.erp.app.Panel
import com.example.erp.app.QuietRetry
import com.example.erp.app.Recover
import com.example.erp.core.Unanswered
import com.example.erp.core.Unread
import com.example.erp.core.Agreement
import com.example.erp.core.EnrolShot
import com.example.erp.core.FacePerson
import com.example.erp.app.FaceWho
import com.example.erp.core.Enrolled
import com.example.erp.core.FacePicks
import com.example.erp.core.FaceRegistration
import com.example.erp.core.Why
import com.example.erp.core.WorkerFace
import com.example.erp.app.TopBar
import com.example.erp.app.Look
import com.example.erp.app.Status
import com.example.erp.app.StatusKind

/**
 * Registering the faces of the people on the employee list (plan of 1 Dec 2026): the face trial's registration, its
 * re-registration rule, its delete with the two reasons and its approval cards, with the names taken from the list
 * instead of typed (the face record's label is the employee ID; the screen and the voice use the name).
 *
 * With the server ([registrar], P155) a registration goes to `face_enrol` and the site's project manager confirms it on
 * the server ([ServerFaceRegister]). **Test mode** (test builds without the server path only; cleanup 2.44, 2.52): the
 * registration is decided and kept on this phone. Registration needs a connection (MD, 30 Nov): with [online] false
 * it does not start, and says so in the MD's words.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun FaceRegister(
    list: List<FaceWho>, online: Boolean, onBack: () -> Unit, me: String? = null,
    /** The server's registration (P155); null: not wired here, so a test build registers on this phone (test mode). */
    registrar: FaceRegistrar? = null,
    hrOrAdmin: Boolean = false,
    /** The page's heading: the test page under More says it is on this phone only (walk F1). */
    title: String = "Faces of the team",
) {
    // Nobody registers their own face, HR and the admin included (the owner, #225, 13:36): never on the list.
    val people = remember(list, me) { list.filter { me == null || Rules.key(it.employee) != Rules.key(me) } }
    val context = LocalContext.current
    if (!remember { FaceKit.available(context) }) {
        Column(Modifier.fillMaxSize().background(Look.Ground).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BackHandler { onBack() }
            TopBar(onBack = onBack)
            Text(title, fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text(FaceKit.NOT_HERE, fontSize = 16.sp, color = Look.Bad)
        }
        return
    }
    remember { FaceKit.start(context); true }
    if (registrar != null) {
        ServerRegistration(online, onBack, me, registrar, hrOrAdmin)
        return
    }
    // A real build registers through the server only (P155).
    if (!com.example.erp.app.BuildConfig.DEBUG) {
        Column(Modifier.fillMaxSize().background(Look.Ground).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            BackHandler { onBack() }
            TopBar(onBack = onBack)
            Text(title, fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text(FaceRegistration.NEEDS_SERVER, fontSize = 16.sp, color = Look.Bad)
        }
        return
    }
    val store = FaceKit.store
    val voice = FaceKit.voice
    remember(people) {
        FaceKit.names = FaceKit.names + people.mapNotNull { p -> p.name?.let { p.employee to it } }
        voice.prepareNames(people.map { it.employee })
        people
    }
    val stored by store.people.collectAsState()
    val pending by store.pending.collectAsState()
    val failures by store.failures.collectAsState()
    val removedMarks by store.removed.collectAsState()
    val broken by store.broken.collectAsState()
    val state by FaceKit.status.collectAsState()
    val ready = FaceKit.ready(state) && broken == null
    var session by remember { mutableStateOf<Session?>(null) }
    var front by remember { mutableStateOf(false) } // a supervisor registers a worker with the rear camera
    var sayAsFor by remember { mutableStateOf<String?>(null) }
    var sayAs by remember { mutableStateOf("") }
    var offline by remember { mutableStateOf(false) }
    var noMaker by remember { mutableStateOf(false) }
    var blockedWhy by remember { mutableStateOf<String?>(null) }
    var confirmClear by remember { mutableStateOf(false) }
    fun name(label: String) = people.firstOrNull { Rules.key(it.employee) == Rules.key(label) }?.name ?: label
    fun named(text: String) = people.fold(text) { t, p -> if (p.name != null) t.replace(p.employee, p.name) else t }

    fun start(label: String) {
        if (!online) { offline = true; return } // registration is online only (MD, 30 Nov)
        // Every registration names who made it (P155): without the signed-in person's employee record, none is made.
        if (me.isNullOrBlank()) { noMaker = true; return }
        // Never one's own face; after a delete, only HR or the admin register the worker again (as `face_enrol` does).
        FaceRegistration.blocked(me, label, deletedBefore = store.removed.value.any { Rules.key(it.label) == Rules.key(label) }, hrOrAdmin = hrOrAdmin)?.let { blockedWhy = it; return }
        val e = FaceKit.engine ?: return
        // [me] registers: a first registration then waits for the PM, and [me] may not approve it (P155).
        session = Session(true, label, "Registration", if (front) "front" else "back", e, store, voice, registeredBy = me)
    }

    session?.let { s ->
        // As the camera of check-in: the live face never shows in a screenshot or the recent apps (MD, 30 Nov).
        AppDialog(onDismissRequest = { s.cancel(); session = null }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
            key(s) {
                FaceCapture(s, front, onClose = { s.cancel(); session = null }, onAgain = { s.cancel(); start(s.label) }, failed = {}, card = { r ->
                    Text(if (r.ok) "✓" else "✗", fontSize = 64.sp, color = if (r.ok) Look.Ok else Look.Bad)
                    Text(named(r.title), fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (r.ok) Look.Ok else Look.Bad)
                    for (line in r.lines) Text(named(line), fontSize = 17.sp, color = Look.Ink)
                    Text("TEST: registered on this phone only; wiped before production.", fontSize = 15.sp, color = Look.Muted)
                    Button(onClick = { s.cancel(); start(s.label) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
                    OutlinedButton(onClick = { s.cancel(); session = null }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Done", fontSize = 18.sp) }
                })
            }
        }
    }

    Column(Modifier.fillMaxSize().background(Look.Ground).verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        BackHandler { onBack() }
        TopBar(onBack = onBack)
        Text(title, fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
        Text("TEST: faces are registered on this phone only, locked with its key, and wiped before production. Registration through the company system needs signal.", fontSize = 15.sp, color = Look.Muted)
        Text(state, fontSize = 16.sp, color = if (state.startsWith("Self-check passed")) Look.Ok else Look.Bad)
        broken?.let {
            Text("⚠ $it", fontSize = 16.sp, color = Look.Bad, fontWeight = FontWeight.Bold)
            // The only way out of a damaged face store, as in the trial: every face on this phone is deleted. Test
            // builds only (the owner, #225, 1 Dec): a real build never deletes faces at will.
            if (!com.example.erp.app.BuildConfig.DEBUG) Unit
            else if (!confirmClear) TextButton(onClick = { confirmClear = true }) { Text("Delete all face data on this phone", fontSize = 16.sp, color = Look.Bad) }
            else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Delete every face on this phone?", fontSize = 16.sp, color = Look.Ink)
                TextButton(onClick = { store.clear(); confirmClear = false }) { Text("Yes, delete", color = Look.Bad) }
                TextButton(onClick = { confirmClear = false }) { Text("No") }
            }
        }
        if (offline || !online) {
            // The MD's words for the popup (plan of 30 Nov, section 9).
            Text("Registration needs a connection. Most sites have none: go where there is signal, or use a mobile hotspot, then tap Check again.", fontSize = 16.sp, color = Look.Bad)
        }
        blockedWhy?.let { Text(it, fontSize = 16.sp, color = Look.Bad) }
        if (noMaker || me.isNullOrBlank()) Text("Nobody can be registered from this phone: your sign-in has no employee record. Ask HR.", fontSize = 16.sp, color = Look.Bad)
        Text("Camera", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !front, onClick = { front = false }, label = { Text("Back", fontSize = 16.sp) })
            FilterChip(selected = front, onClick = { front = true }, label = { Text("Front (selfie)", fontSize = 16.sp) })
        }
        if (pending.isNotEmpty()) {
            HorizontalDivider()
            Text("Waiting for the PM", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
            Text("TEST: the project manager approves here until the PM's screens exist.", fontSize = 15.sp, color = Look.Muted)
        }
        for (r in pending) Card(Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(containerColor = Look.Surface, contentColor = Look.Ink), border = androidx.compose.foundation.BorderStroke(Look.LineWidth, Look.Line)) {
            val problem = broken ?: Rules.approvalProblem(r, stored, removedMarks, pending, failures, System.currentTimeMillis())
            var answer by remember(r) { mutableStateOf<String?>(null) }
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text((if (r.ownScore != null) "Re-registration of " else "New registration of ") + "${name(r.label)} · ${clock(r.made)}", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                r.ownScore?.let { s ->
                    Text(
                        if (s >= MATCH_AURA) "✓ Matches ${name(r.label)}'s current face: %.3f".format(s)
                        else "⚠ Does not fully match ${name(r.label)}'s current face (%.3f): check the person in person before approving".format(s),
                        fontSize = 15.sp, color = if (s >= MATCH_AURA) Look.Ok else Look.Bad,
                    )
                }
                r.failScore?.let { Text("Matches the ${r.fails} failed checks recorded for ${name(r.label)} (lowest %.3f)".format(it), fontSize = 15.sp) }
                r.lookAlike?.let { Text("⚠ Close to ${name(it)}'s face (%.3f): see both people in person and check their identity documents before approving".format(r.lookAlikeScore ?: 0.0), fontSize = 15.sp, color = Look.Bad) }
                (problem ?: answer)?.let { Text("✗ Cannot be approved: ${named(it)}", fontSize = 15.sp, color = Look.Bad, fontWeight = FontWeight.Bold) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    // Never one's own registration (P155): the person who registered it does not see the button.
                    // Only the worker's site PM confirms (the owner, p155/roles-and-switch), in the Inbox once it exists; the
                    // phone's own card is test builds only (cleanup 2.44, 2.52).
                    if (com.example.erp.app.BuildConfig.DEBUG && Rules.mayApprove(r, me)) Button(onClick = { answer = store.approve(r); if (answer == null) voice.prepareNames(listOf(r.label)) }, enabled = problem == null) { Text("Approve as PM", fontSize = 16.sp) }
                    OutlinedButton(onClick = { store.reject(r) }, enabled = broken == null) { Text("Reject", fontSize = 16.sp) }
                }
            }
        }
        HorizontalDivider()
        val now = System.currentTimeMillis()
        for (p in people) {
            val record = Rules.merged(stored).firstOrNull { Rules.key(it.label) == Rules.key(p.employee) }
            val waiting = pending.any { Rules.key(it.label) == Rules.key(p.employee) }
            val shown = p.name ?: "You"
            val what = when {
                record == null && waiting -> "waiting for the PM"
                record == null -> "not registered"
                record.aura.isEmpty() -> "old registration: HR or the admin arrange a new one"
                Rules.mixed(record) -> "⚠ these registrations are not one face: HR or the admin look into it"
                else -> "registered since ${clock(record.made)}" + failedNote(p.employee, failures, now)
            }
            Text("$shown · $what", fontSize = 17.sp, color = if (record != null && (record.aura.isEmpty() || Rules.mixed(record))) Look.Bad else Look.Ink)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (record == null) Button(onClick = { start(p.employee) }, enabled = ready && !waiting) { Text("Register", fontSize = 16.sp) }
                else {
                    Rules.reregisterHint(p.employee, failures, now)?.let { hint ->
                        val open = Rules.reregistrationOpen(Rules.recentFailures(p.employee, failures, now))
                        OutlinedButton(onClick = { start(p.employee) }, enabled = open && ready) { Text("Re-register", fontSize = 15.sp) }
                        Text(hint, fontSize = 15.sp, color = if (open) Look.Ok else Look.Muted)
                    }
                    // Nobody removes a face by hand (P159): it goes when the worker leaves.
                }
                TextButton(onClick = { sayAsFor = p.employee; sayAs = voice.sayAs[p.employee] ?: "" }) { Text("Say it as", fontSize = 16.sp) }
            }
            if (sayAsFor == p.employee) Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(value = sayAs, onValueChange = { sayAs = it.take(30) }, singleLine = true, label = { Text("Say it as (optional), e.g. Baalaa") }, modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { FaceKit.keepSayAs(p.employee, sayAs); voice.say("Recognised: ${p.employee}") }) { Text("Hear the name", fontSize = 15.sp) }
                    TextButton(onClick = { FaceKit.keepSayAs(p.employee, sayAs); sayAsFor = null }) { Text("Keep", fontSize = 15.sp) }
                }
            }
            HorizontalDivider()
        }
        if (people.isEmpty()) Text("Nobody is on the list to register.", fontSize = 16.sp, color = Look.Ink)
    }
}

// The app's date and time formats (S2: `date_format`, `time_format`).
private fun clock(t: Long): String = com.example.erp.core.Format.dayTime(java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(t), java.time.ZoneId.systemDefault()))

/** One capture for `face_enrol`: the straight-on frames with their points, the live step's moves and whether it passed. */
class EnrolCapture(val shots: List<EnrolShot>, val liveActions: List<String>, val passed: Boolean)

/**
 * Registering and re-registering faces through the server (P155, P159: nobody removes a face; core `FaceRegistration` R1-R12). The
 * workers and their states come from `face_people`; nobody is listed who is the person signed in. A registration is
 * for one named worker at a time: the agreement shown (English) and the two ticks belong to that worker and are cleared
 * after each registration and when another worker is started. Every save that got no final answer is kept in [unanswered] (for the
 * session, cleared at sign-out) with its exact arguments until a final answer, so "Send again" is the same request;
 * every new capture or request has a new ID. The project manager
 * confirms on the server; nothing is decided or kept on this phone. [status]: why the face check is not ready, or
 * null; [broken]: the face store cannot be trusted. [capture] takes the live face of one worker (the face trial's
 * registration capture); it is a stand-in in the screen tests.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun ServerFaceRegister(
    online: Boolean, onBack: () -> Unit, me: String?, registrar: FaceRegistrar, hrOrAdmin: Boolean,
    status: String?, broken: String?, unanswered: MutableMap<String, Unanswered>,
    capture: (employee: String, done: (EnrolCapture?) -> Unit) -> Unit,
) {
    var agreement by remember { mutableStateOf<Agreement?>(null) }
    // Why each could not be read; null while it is read or was read.
    var agreementUnread by remember { mutableStateOf<Unread?>(null) }
    var peopleUnread by remember { mutableStateOf<Unread?>(null) }
    var people by remember { mutableStateOf<List<FacePerson>?>(null) }
    var faceOff by remember { mutableStateOf(false) }
    var consentFor by remember { mutableStateOf<String?>(null) }
    var accepted by remember { mutableStateOf(false) }
    var idChecked by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf<String?>(null) } // a re-registration being asked for
    var reason by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val said = remember { mutableStateMapOf<String, String>() }
    fun loadAgreement() { agreementUnread = null; registrar.agreement { got, unread -> agreement = got; agreementUnread = if (got == null) unread ?: Unread.ANSWER else null } }
    fun loadPeople() {
        peopleUnread = null
        registrar.people { answer ->
            people = answer.list?.filter { p -> FaceRegistration.blocked(me, p.employee, false, true) != FaceRegistration.OWN_FACE }
            faceOff = answer.off
            peopleUnread = if (answer.list == null && !answer.off) answer.unread ?: Unread.ANSWER else null
        }
    }
    LaunchedEffect(registrar) { loadAgreement(); loadPeople() }
    // The ticks belong to the agreement shown: another version clears them (R10).
    LaunchedEffect(agreement?.version) { accepted = false; idChecked = false }
    fun clearConsent() { consentFor = null; accepted = false; idChecked = false }

    /** One save under its one key (R4): kept with its exact arguments until a final answer, for "Send again" only. */
    fun send(method: String, employee: String, args: Map<String, String?>, done: () -> Unit = {}) {
        val key = FaceRegistration.key(method, employee)
        busy = true
        registrar.save(method, args) { answer ->
            busy = false
            said[employee] = when (answer) {
                is Enrolled.Done -> { unanswered.remove(key); done(); loadPeople(); if (method == FaceRegistration.ENROL) FaceRegistration.sentence(answer) else "Done." }
                is Enrolled.Refused -> {
                    unanswered.remove(key)
                    done()
                    // The worker accepted an older agreement: the current one is shown and accepted again (drift, 2 Dec).
                    if (FaceRegistration.agreementChanged(answer.code)) { clearConsent(); loadAgreement() }
                    answer.sentence
                }
                is Enrolled.TryAgain -> { unanswered[key] = Unanswered(method, employee, args); answer.sentence }
            }
        }
    }

    /** A new request: a new ID, and whatever was left unanswered under its key is given up. */
    fun fresh(method: String, employee: String, args: Map<String, String?>, done: () -> Unit = {}) {
        unanswered.remove(FaceRegistration.key(method, employee))
        send(method, employee, args, done)
    }

    fun newId() = java.util.UUID.randomUUID().toString()

    fun register(p: FacePerson) {
        val a = agreement ?: return
        capture(p.employee) { taken ->
            if (taken == null) return@capture
            // Every new capture is a new request with a new ID; only "Send again" repeats one.
            val args = FaceRegistration.enrolArgs(p.employee, taken.shots, a, accepted, idChecked, newId(), taken.liveActions, taken.passed)
            if (args == null) { said[p.employee] = FaceRegistration.TOO_FEW; return@capture }
            fresh(FaceRegistration.ENROL, p.employee, args) { clearConsent() }
        }
    }

    Column(Modifier.fillMaxSize().background(Look.Ground).verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        BackHandler { onBack() }
        TopBar(onBack = onBack)
        Text("Faces of the team", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
        if (broken != null) Text(if (com.example.erp.app.BuildConfig.DEBUG) "⚠ $broken" else "Sign out and sign in again; this deletes the face data on this phone.", fontSize = 16.sp, color = Look.Bad)
        else if (status != null) Text(status, fontSize = 16.sp, color = Look.Bad)
        // b42: the agreement and the workers are read again by itself after no connection or a server failure, with
        // "Try again" once the automatic tries slowed down; a refusal keeps its "Try again" and is never read again by
        // itself (each read of a withdrawn face part withdraws it again). Both unread for one reason: it is said once.
        val noAgreement = agreementUnread
        val noWorkers = peopleUnread
        val both = noAgreement != null && noAgreement == noWorkers
        if (noAgreement != null && !both) NotLoaded(noAgreement, FaceRegistration.NO_AGREEMENT) { loadAgreement() }
        val list = people
        when {
            // R13: an older server's retired `face_off`: its sentence, and no "Try again" (it would change nothing).
            faceOff -> Text(FaceRegistration.FACE_OFF, fontSize = 16.sp, color = Look.Bad)
            noWorkers != null -> NotLoaded(noWorkers, if (both) "${FaceRegistration.NO_WORKERS} ${FaceRegistration.NO_AGREEMENT}" else FaceRegistration.NO_WORKERS) {
                if (both) loadAgreement()
                loadPeople()
            }
            list == null -> Text("Reading the workers.", fontSize = 16.sp, color = Look.Ink)
            list.isEmpty() -> Text("Nobody is on the list to register.", fontSize = 16.sp, color = Look.Ink)
        }
        for (p in list.orEmpty().takeIf { !faceOff }.orEmpty()) {
            val shown = p.name ?: p.employee
            // P159: what happened to the face too (replaced, or removed because the worker left), date only.
            val what = FaceRegistration.stateWords(p)
            HorizontalDivider()
            // Status = mark + words (audit G): registered, waiting, or not (removed included).
            val kind = when (p.face) { WorkerFace.REGISTERED -> StatusKind.OK; WorkerFace.WAITING_FOR_PM -> StatusKind.WAIT; else -> StatusKind.NONE }
            Status(kind, "$shown · $what", style = androidx.compose.material3.MaterialTheme.typography.bodyLarge.copy(fontSize = 17.sp))
            val blocked = FaceRegistration.blocked(me, p.employee, deletedBefore = false, hrOrAdmin = hrOrAdmin)
            val canSave = online && !busy && status == null && broken == null
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (p.face != WorkerFace.REGISTERED && p.mayEnrol && blocked == null)
                    OutlinedButton(onClick = { if (consentFor != p.employee) { accepted = false; idChecked = false }; consentFor = p.employee; said.remove(p.employee) }, modifier = Modifier.height(56.dp)) { Text("Register $shown", fontSize = 16.sp) }
                // A re-registration is asked by the worker's supervisor or engineer, with a reason (R11).
                if (p.face == WorkerFace.REGISTERED && p.mayEnrol && !hrOrAdmin && blocked == null)
                    OutlinedButton(onClick = { asking = p.employee; reason = "" }, modifier = Modifier.height(56.dp)) { Text("Ask for re-registration", fontSize = 16.sp) }
                // R12 (P159): nobody removes a face by hand; it goes when the worker leaves.
                // "Send again": exactly what got no final answer, under its own ID.
                for (left in unanswered.values.filter { it.employee == p.employee }) Button(onClick = {
                    send(left.method, p.employee, left.args) { if (left.method == FaceRegistration.ENROL) clearConsent() else asking = null }
                }, enabled = online && !busy, modifier = Modifier.height(56.dp)) { Text("Send again", fontSize = 16.sp) }
            }
            (said[p.employee] ?: blocked)?.let { Text(it, fontSize = 15.sp, color = Look.Muted) }
            if (consentFor == p.employee) Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                val a = agreement
                Text("Registering $shown", fontSize = 18.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
                when {
                    // Silent only while it is read; after a failure said here too (the card above may be out of view), the reason in the card.
                    a == null -> if (agreementUnread != null) Text(FaceRegistration.NO_AGREEMENT, fontSize = 16.sp, color = Look.Bad)
                    a.text.isEmpty() -> Text(FaceRegistration.NO_AGREEMENT_TEXT, fontSize = 16.sp, color = Look.Bad)
                    else -> {
                        Text("The face agreement (version ${a.version})", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
                        Text(a.text, fontSize = 16.sp, color = Look.Ink)
                        Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = accepted, onCheckedChange = { accepted = it })
                            Text(FaceRegistration.ACCEPTED_TICK, fontSize = 16.sp, color = Look.Ink)
                        }
                        Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = idChecked, onCheckedChange = { idChecked = it })
                            Text(FaceRegistration.ID_TICK, fontSize = 16.sp, color = Look.Ink)
                        }
                        Button(onClick = { register(p) }, enabled = canSave && accepted && idChecked, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Take the face of $shown", fontSize = 18.sp) }
                    }
                }
                OutlinedButton(onClick = { clearConsent() }, modifier = Modifier.height(56.dp)) { Text("Do not register", fontSize = 16.sp) }
            }
            if (asking == p.employee) Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(value = reason, onValueChange = { reason = it.take(300) }, label = { Text("Why the face must be registered again (10 to 300 characters)") }, modifier = Modifier.fillMaxWidth())
                Button(onClick = {
                    val args = FaceRegistration.reregistrationArgs(p.employee, reason, newId()) ?: return@Button
                    fresh(FaceRegistration.REREGISTRATION, p.employee, args) { asking = null }
                }, enabled = canSave && reason.trim().length in 10..300, modifier = Modifier.height(56.dp)) { Text("Send the request", fontSize = 16.sp) }
                OutlinedButton(onClick = { asking = null }, modifier = Modifier.height(56.dp)) { Text("Do not ask", fontSize = 16.sp) }
            }
        }
    }
}

/** The workers or the agreement ([what]) not loaded: read again by itself after no connection or a server failure (b42), else the reason with "Try again". */
@Composable
private fun NotLoaded(unread: Unread, what: String, again: () -> Unit) {
    if (!unread.retry) return ActionMessage(StatusKind.BAD, unread.sentence(what), "Try again", again)
    AutoRecover(true, again)
    Panel {
        Status(if (unread.why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, unread.sentence(what, Recover.slow, offline = Recover.online == false), report = true)
        QuietRetry(again)
    }
}

/** [ServerFaceRegister] on the phone: the face trial's registration capture for the server (forServer, no record). */
@Composable
private fun ServerRegistration(online: Boolean, onBack: () -> Unit, me: String?, registrar: FaceRegistrar, hrOrAdmin: Boolean) {
    val state by FaceKit.status.collectAsState()
    val broken by FaceKit.store.broken.collectAsState()
    var asked by remember { mutableStateOf<Pair<String, (EnrolCapture?) -> Unit>?>(null) }
    var session by remember { mutableStateOf<Session?>(null) }
    fun open(label: String) {
        val e = FaceKit.engine ?: return
        session = Session(true, label, "Registration", "back", e, FaceKit.store, FaceKit.voice, record = false, registeredBy = me, forServer = true)
    }
    val ask = asked
    val s = session
    if (ask != null && s != null) {
        val (label, done) = ask
        fun close(answer: EnrolCapture?) { s.cancel(); session = null; asked = null; done(answer) }
        AppDialog(onDismissRequest = { close(null) }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
            key(s) {
                FaceCapture(s, false, onClose = { close(null) }, onAgain = { s.cancel(); open(label) }, failed = {}, card = { r ->
                    Text(if (r.ok) "✓" else "✗", fontSize = 64.sp, color = if (r.ok) Look.Ok else Look.Bad)
                    Text(r.title, fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (r.ok) Look.Ok else Look.Bad)
                    for (line in r.lines) Text(line, fontSize = 17.sp, color = Look.Ink)
                    if (r.ok) Button(onClick = { close(EnrolCapture(s.enrolShots, s.liveActions, s.live == true)) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Send the photos", fontSize = 18.sp) }
                    OutlinedButton(onClick = { s.cancel(); open(label) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
                    OutlinedButton(onClick = { close(null) }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
                })
            }
        }
    }
    ServerFaceRegister(
        online, onBack, me, registrar, hrOrAdmin,
        status = state.takeIf { !FaceKit.ready(it) }, broken = broken, unanswered = ServerFaceUnanswered,
        capture = { employee, done -> asked = employee to done; open(employee) },
    )
}
