package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import android.graphics.BitmapFactory
import androidx.compose.ui.platform.LocalContext
import com.example.erp.face.FaceKit
import com.example.erp.face.FaceRegister
import com.example.erp.core.AppSettings
import com.example.erp.core.CueAnswer
import com.example.erp.core.Attendance
import com.example.erp.core.EntryPage
import com.example.erp.core.Agreement
import com.example.erp.core.Enrolled
import com.example.erp.core.FaceIdentify
import com.example.erp.core.FacePerson
import com.example.erp.core.FaceRegistration
import com.example.erp.core.Unanswered
import com.example.erp.core.Unread
import com.example.erp.core.People
import com.example.erp.core.WorkerFace
import com.example.erp.core.Identified
import com.example.erp.core.OwnFacts
import com.example.erp.core.RefusalCodes
import com.example.erp.core.RequestStatus
import com.example.erp.core.Requests
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.TeamFacts
import com.example.erp.core.TeamSheet
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/**
 * Own and team attendance against the real server (`custom_hr.api`), through the signed-in connection: [reader] for
 * the reading calls (GET), [writer] for the saving calls. The answers go through the same readers of `core`
 * `Attendance` as the stand-in's, and the saves through the one [Saver] with its trace. Every function here blocks:
 * call it off the main thread.
 */
class ServerAttendance(
    private val reader: Transport, private val writer: Transport, tracer: Tracer,
    /**
     * R15: the server said this phone's face part is withdrawn (`face_part_not_granted`): the workers' faces go. Taken
     * before each call, so it knows who asked ([faceOrder]); what it gives is run only on that answer.
     */
    private val withdrawFace: () -> () -> Unit = { {} },
    /**
     * The last start answer kept in the safe (`Account.keptStart`): without signal, the sites an own check-in can be
     * saved for on the phone (core `Outbox`); null: none. Nothing else is shown from it.
     */
    private val kept: () -> Map<String, Any?>? = { null },
    /** Cleanup 2.40: one picture the server answers as an image (`Account.picture`), in memory only; null: none. */
    private val picture: (method: String, args: Map<String, String?>) -> ByteArray? = { _, _ -> null },
    // Last, as before, so a trailing lambda is still the clock.
    private val now: () -> LocalDateTime = LocalDateTime::now,
) {
    private val codes = RefusalCodes(writer)
    private val saver = Saver(tracer, codes)

    /**
     * One reading call: the answer's fields, each list or object in them read as plain values (a list answer is
     * under "value"); null when there is no readable answer (no connection, refused, signed out). Never a guess.
     */
    fun read(method: String, args: Map<String, String?> = emptyMap()): Map<String, Any?>? = readCode(method, args).first

    /** [read], the refusal's `code` when there is no answer to read, and why there is none (null: there is one). */
    private fun readCode(method: String, args: Map<String, String?> = emptyMap()): Triple<Map<String, Any?>?, String?, Unread?> {
        val reply = reader.call(method, args, UUID.randomUUID().toString())
        val why = com.example.erp.core.HrRead.why(reply)
        if (reply !is Reply.Answer || why != null) return Triple(null, (reply as? Reply.Answer)?.fields?.get("code"), why?.let { Unread(it, com.example.erp.core.Recovery.retries(reply)) })
        return Triple(reply.fields.mapValues { (name, value) -> if (name in LISTS) nested(value) else value }, null, null)
    }

    /** [order]: [withdrawFace], taken before the call that [code] answers. */
    private fun <T> withdrawn(code: String?, order: () -> Unit, result: T): T = result.also { if (code == "face_part_not_granted") order() }

    /** [live]: the start answer, read here unless the caller read it for this same reading (b57: Cockpit reads it once). */
    fun own(live: Map<String, Any?>? = read(BOOTSTRAP)): OwnFacts {
        // Without a connection the kept start answer names the sites, so a check-in can be saved on the phone (Outbox).
        val boot = live ?: kept()
        val days = if (live == null) null else read(MY_ATTENDANCE)?.get("value")
        // Without a start answer nothing more is known, and the screen says there is no connection.
        return OwnFacts(
            boot?.get("employee") as? String, boot?.let(Attendance::checkInSites), Attendance.ownDays(days), live?.let { Attendance.clockOffset(it, now()) } ?: 0,
            online = live != null, user = boot?.get("user") as? String,
        )
    }

    /** P172 (O29): `check_in_cue` (POST): the step of the next own check-in, or why there is none. */
    fun cue(): CueAnswer = Attendance.cueAnswer(writer.call(Attendance.CHECK_IN_CUE, emptyMap(), UUID.randomUUID().toString()))

    /**
     * [boot]: the start answer, read here unless the caller read it for this same reading (b57: Cockpit reads it once).
     * [pages]: how many pages of 500 each site's team shows (R6, T33: "Show next 500"); one when not named.
     */
    fun team(boot: Map<String, Any?>? = read(BOOTSTRAP), pages: Map<String, Int> = emptyMap()): TeamFacts {
        val sites = boot?.let(Attendance::teamSites)
        // Each site's team for the shift the server names now; a site without a shift now has no sheet to mark.
        val teams = sites.orEmpty().associate { site ->
            site.name to site.shiftNow?.let { shift -> read(TEAM, Attendance.teamArgs(site.name, shift))?.let(Attendance::teamSheet)?.let { pagesOf(site.name, shift, it, pages[site.name] ?: 1) } }
        }
        val records = if (boot == null) null else read(MY_RECORDS)?.get("value")
        return TeamFacts(
            boot?.get("employee") as? String, sites, teams, Attendance.records(records), boot?.let { Attendance.clockOffset(it, now()) } ?: 0, online = boot != null,
            // T30 (G1): a project manager at any site marks nobody.
            marks = sites.orEmpty().none { it.approver },
            user = boot?.get("user") as? String,
        )
    }

    /** [team], and why the start answer could not be read (null: it was read). */
    fun teamOrWhy(): Pair<TeamFacts, Unread?> = readCode(BOOTSTRAP).let { (boot, _, unread) -> team(boot) to unread }

    /** T33: the pages after [first] up to [wanted] in all; a page that cannot be read ends it, its button stays. */
    private fun pagesOf(site: String, shift: String, first: TeamSheet, wanted: Int): TeamSheet {
        var sheet = first
        repeat(wanted - 1) {
            val at = sheet.nextOffset ?: return sheet
            val next = read(TEAM, Attendance.teamArgs(site, shift, at))?.let(Attendance::teamSheet) ?: return sheet
            sheet = Attendance.morePages(sheet, next).takeIf { it !== sheet } ?: return sheet
        }
        return sheet
    }

    /** `face_identify` (P155): one capture of the team, with its attempt ID; a pick with [employee] and the session. */
    fun identify(site: String, photo: String, attemptId: String, employee: String?, sessionAttempts: List<String>): Identified {
        val order = withdrawFace()
        return FaceIdentify.read(writer.call(FaceIdentify.METHOD, FaceIdentify.args(site, photo, attemptId, employee, sessionAttempts), UUID.randomUUID().toString()), picked = employee != null)
            .let { withdrawn((it as? Identified.Refused)?.code, order, it) }
    }

    /** `face_agreement` (P155): its version and English text, or null; and why it could not be read. */
    fun agreement(): Pair<Agreement?, Unread?> = readCode(FaceRegistration.AGREEMENT).let { (fields, _, unread) ->
        FaceRegistration.agreement(fields?.let { f -> f + ("texts" to nested(f["texts"]?.toString())) }) to unread
    }

    /** `face_sites` (P155): the sites the person may use for faces; null when not readable. */
    fun faceSites(): List<String>? = read(FaceRegistration.SITES)?.let { FaceRegistration.sites(it["sites"]) }

    /** `face_people` for each of [sites] (or every site of `face_sites` when null), never [me] (R5, R13). */
    fun facePeople(sites: List<String>?, me: String?): People {
        val all = mutableListOf<FacePerson>()
        var order = withdrawFace()
        val names = sites ?: readCode(FaceRegistration.SITES).let { (f, code, unread) -> f?.let { FaceRegistration.sites(it["sites"]) } ?: return withdrawn(code, order, People(null, off = code == "face_off", unread = unread)) }
        for (site in names) {
            order = withdrawFace()
            val (fields, code, unread) = readCode(FaceRegistration.PEOPLE, mapOf("site" to site))
            all += fields?.let { f -> FaceRegistration.people(f["workers"], me)?.let { it + FaceRegistration.removed(f["removed"], me) } } ?: return withdrawn(code, order, People(null, off = code == "face_off", unread = unread))
        }
        return People(all.distinctBy { it.employee })
    }

    /**
     * A re-registration request from My team (the worker's own supervisor): kept with its exact arguments in [unanswered]
     * (the store of every unanswered face save, which outlives the screen and is wiped at sign-out) until a final
     * answer, so asking again with the same reason is the same request; a final answer, or another reason, is a new
     * one. Blocks: off the main thread. Answers the sentence to show.
     */
    fun askReregistration(employee: String, reason: String, unanswered: MutableMap<String, Unanswered> = ServerFaceUnanswered): String {
        val key = FaceRegistration.key(FaceRegistration.REREGISTRATION, employee)
        val args = unanswered[key]?.args?.takeIf { it["reason"] == reason.trim() }
            ?: FaceRegistration.reregistrationArgs(employee, reason, UUID.randomUUID().toString()) ?: return "Say why in 10 to 300 characters."
        return when (val answer = saveFace(FaceRegistration.REREGISTRATION, args)) {
            is Enrolled.Done -> { unanswered.remove(key); if (answer.otherTeam) FaceRegistration.REREGISTRATION_ASKED_OTHER_TEAM else FaceRegistration.REREGISTRATION_ASKED }
            is Enrolled.Refused -> { unanswered.remove(key); answer.sentence }
            is Enrolled.TryAgain -> { unanswered[key] = Unanswered(FaceRegistration.REREGISTRATION, employee, args); answer.sentence }
        }
    }

    /** A saving face call: its request ID (when it has one) names it, so a resend is the same request. */
    fun saveFace(method: String, args: Map<String, String?>): Enrolled {
        val order = withdrawFace()
        return FaceRegistration.answered(writer.call(method, args, args["request_id"] ?: UUID.randomUUID().toString())).let { withdrawn((it as? Enrolled.Refused)?.code, order, it) }
    }

    fun entry(name: String): EntryPage? = read(ENTRY, mapOf("name" to name))?.let(Attendance::entryPage)

    /**
     * Cleanup 2.40: `entry_photo`, the entry's photo, decoded in memory only (never a file, never the gallery); null
     * when it cannot be loaded or is not a picture. At most [PHOTO_SIDE] px on its longer side, so a large one never
     * fills the memory.
     */
    fun photo(name: String): ImageBitmap? = picture(ENTRY_PHOTO, mapOf("name" to name))?.let { decoded(it) }

    /**
     * `request_status` (GET, P157): what happened to one of the person's own request IDs (a pick's under
     * `Requests.pickKey`), for the outbox before it resends anything; null when it could not be read. No screen yet.
     */
    fun requestStatus(key: String): RequestStatus? = Requests.status(reader.call(Requests.STATUS, Requests.statusArgs(key), UUID.randomUUID().toString()))

    /**
     * `face_capture_states` (POST only, P158 6(b)): the state of up to 100 of the person's own synced captures by their
     * IDs; null when there is nothing valid to ask or no readable answer. For the offline face work; no screen yet.
     */
    fun captureStates(ids: List<String>): Map<String, String>? {
        val args = Requests.captureStatesArgs(ids) ?: return null
        val reply = writer.call(Requests.CAPTURE_STATES, args, UUID.randomUUID().toString())
        if (reply !is Reply.Answer || reply.status !in 200..299) return null
        return Requests.captureStates(nested(reply.fields["captures"]))
    }

    /** One save, and the refusal's `code` when the server gave one. */
    fun save(id: String, action: String, method: String, args: Map<String, String?>): Pair<SaveResult, String?> =
        saver.save(id, action, method, args) to codes.take(id)

    companion object {
        private const val API = "erpnext_drive_integrations.custom_hr.api."
        const val BOOTSTRAP = API + "bootstrap"
        const val MY_ATTENDANCE = API + "my_attendance"
        const val TEAM = API + "team"
        const val MY_RECORDS = API + "my_records"
        const val ENTRY = API + "entry"
        const val ENTRY_PHOTO = API + "entry_photo"

        /** The longest side an entry's photo is decoded at: the largest `photo_max_side_px` (S2: 640 to 1920). */
        private const val PHOTO_SIDE = 1920

        /** The most pixels an entry's photo may have before it is decoded at all (a camera photo has far fewer). */
        private const val MOST_PIXELS = 50_000_000L

        /** A picture's [bytes] decoded in memory only (also b99's face photo), at most [PHOTO_SIDE] px on its longer side; null when it is not one. */
        fun decoded(bytes: ByteArray): ImageBitmap? {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            // Not a picture, or over 50 megapixels (a picture made to fill the memory): refused before it is decoded.
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0 || bounds.outWidth.toLong() * bounds.outHeight > MOST_PIXELS) return null
            var sample = 1
            while (maxOf(bounds.outWidth, bounds.outHeight) / sample > PHOTO_SIDE) sample *= 2
            return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })?.asImageBitmap()
        }

        /**
         * The fields that are lists in these answers; every other field stays text, so a remark that happens to
         * start with "[" is never read as a list (review, 30 Nov).
         */
        private val LISTS = setOf("check_in_sites", "sites", "workers", "value", "removed")

        /** A field as the connection read it: a JSON list or object as plain values, anything else as it is. */
        internal fun nested(value: String?): Any? {
            val text = value?.trim() ?: return null
            return try {
                when {
                    text.startsWith("[") -> settingsMap(JSONObject().put("x", JSONArray(text)))["x"]
                    text.startsWith("{") -> settingsMap(JSONObject(text))
                    else -> value
                }
            } catch (e: JSONException) {
                value
            }
        }
    }
}

/**
 * [ServerAttendance]'s `withdrawFace` on this phone: who asks, taken now; the order, run on the answer, is obeyed as any
 * phone call's (`PhoneFaces.refusedFace`): it acts on the faces of the person who asked. The count is read before the person.
 */
internal fun faceOrder(app: android.content.Context): () -> Unit {
    val asked = com.example.erp.face.PhoneFaces.Asked(com.example.erp.face.PhoneFaces.wipeToken(), OutboxStore.of(app).user())
    return { com.example.erp.face.PhoneFaces.refusedFace(app, Reply.Answer(403, fields = mapOf("code" to "face_part_not_granted")), asked) }
}

/** The unsent attendance of the person signed in, with its request IDs; wiped at sign-out. In memory only (an own one without its answer is also sealed in the outbox, OB8). */
internal val ServerOwnDraft = AttendanceDraft()
internal val ServerTeamDraft = AttendanceDraft()

/** Sign-out, and a different person signing in: every unsent attendance request and its ID go. */
internal fun forgetAttendanceDrafts() {
    ServerOwnDraft.clear()
    ServerTeamDraft.clear()
    ServerFaceUnanswered.clear()
    PresenceIds.clear()
    TeamRequestIds.clear()
    ExceptionIds.clear()
    FaceCheckIds.clear()
    NumberCheckIds.clear()
    AdminListIds.clear()
    TestParts.forgetDrafts()
}

/** The screens' actions against the server: saves run off the main thread and answer on it. */
@Composable
private fun serverActions(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, senses: PhoneSenses, refresh: () -> Unit, key: CheckInKey? = null, keeps: Boolean = key != null, more: ((String) -> Unit)? = null, toPhone: (() -> Unit)? = null): AttendanceActions {
    val scope = rememberCoroutineScope()
    // The outbox for one's own attendance (the signed check-in) and, b90, My team's online marks (a lost answer, a pause).
    val outbox = if (keeps) OutboxStore.of(LocalContext.current) else null
    return AttendanceActions(
        sign = sign,
        save = { id, action, method, args, done ->
            // Leaving the screen while a save is on its way loses only the answer: the draft keeps the request ID,
            // so the next try is the same request and the server answers it once.
            scope.launch {
                val (result, code) = withContext(Dispatchers.IO) { server.save(id, action, method, args) }
                done(result, code)
            }
        },
        place = senses.place,
        photo = senses.photo,
        refresh = refresh,
        phoneSettings = senses.settings,
        identify = { site, photo, id, employee, attempts, done -> scope.launch { done(withContext(Dispatchers.IO) { server.identify(site, photo, id, employee, attempts) }) } },
        key = key,
        status = server::requestStatus,
        outbox = outbox,
        more = more,
        toPhone = toPhone,
    )
}

/**
 * P172: the signed own check-in in a real build: the step from the server, and the app's own sign-in key (the confirmed
 * key of this phone, the CHECK_IN purpose, after one fingerprint). b97: both the check-in's and an offline check-out's
 * key question go through [keys] (MainActivity's one guard); none here: nothing is signed. Nothing about the key changes.
 */
@Composable
internal fun rememberCheckInKey(server: ServerAttendance, keys: KeyQuestions?): CheckInKey {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current.applicationContext
    return remember(server, keys) {
        // b107: the flag This phone's "Sign-in key" row reads (SignupDesk.hasKey); only read, the key is not touched.
        val store = SignupStore(context)
        CheckInKey(
            cue = { done -> scope.launch { done(withContext(Dispatchers.IO) { server.cue() }) } },
            sign = { signed, done -> keys?.checkIn?.invoke(signed, done) ?: done(KeyOutcome.Trouble("This screen cannot ask for the fingerprint.")) },
            held = { store.enrolled },
            signLate = keys?.late,
        )
    }
}

/** What a screen shows while the server is first asked: its Back arrow is there from the start. */
@Composable
private fun Reading(what: String, onBack: () -> Unit) = AttendancePage {
    TopBar(onBack = onBack)
    Status(StatusKind.WAIT, "Reading $what.")
}

/** My attendance, from the server. */
@Composable
fun ServerAttendanceScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, settings: AppSettings, keys: KeyQuestions? = null, onPhone: (() -> Unit)? = null) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<OwnFacts?>(null) }
    // b34: without a connection the kept copy, with its time. Nothing is sent from it; an own check-in or check-out may be
    // kept in the outbox (b35) and is sent when the signal returns.
    var asOf by remember { mutableStateOf<Long?>(null) }
    var reading by remember { mutableStateOf(false) }
    var late by remember { mutableStateOf(false) }
    LaunchedEffect(version) {
        reading = true
        val kept = OfflineReads.read({ it.online && it.days != null }) { server.own() }
        asOf = kept.asOf
        late = kept.late
        facts = if (kept.asOf != null) kept.value.copy(online = false) else kept.value
        reading = false
    }
    // b42: no connection, or the sites or days not read: read again by itself, never beside a reading on its way.
    AutoRecover(!reading && facts?.let { !it.online || it.sites == null || it.days == null } == true) { version++ }
    val senses = rememberPhoneSenses()
    val actions = serverActions(server, sign, senses, refresh = { version++ }, key = rememberCheckInKey(server, keys), toPhone = onPhone)
    Box {
        when (val shown = facts) {
            null -> Reading("your attendance", onLeave)
            else -> KeptCopy(asOf, { version++ }, fill = true, late = late) { AttendanceScreen(shown, actions, onLeave, ServerOwnDraft, settings) }
        }
        senses.Camera()
    }
}

/** My team's attendance, from the server. */
@Composable
fun ServerTeamScreen(server: ServerAttendance, sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, faces: TeamFaces?, openFaces: (() -> Unit)? = null, records: Boolean = false) {
    var version by remember { mutableIntStateOf(0) }
    var facts by remember { mutableStateOf<TeamFacts?>(null) }
    var asOf by remember { mutableStateOf<Long?>(null) }
    var reading by remember { mutableStateOf(false) }
    var late by remember { mutableStateOf(false) }
    // R6 (T33): the pages of 500 each site's team shows, in memory while My team is open.
    var teamPages by remember { mutableStateOf(emptyMap<String, Int>()) }
    LaunchedEffect(version) {
        reading = true
        val kept = OfflineReads.read({ it.online }) { server.team(pages = teamPages) }
        asOf = kept.asOf
        late = kept.late
        facts = if (kept.asOf != null) kept.value.copy(online = false) else kept.value
        reading = false
    }
    // b42: no connection, or a site's team not read: read again by itself, never beside a reading on its way.
    AutoRecover(!reading && facts?.let { team -> !team.online || team.sites == null || team.sites.orEmpty().any {
 it.shiftNow != null && team.teams[it.name] == null } } == true) { version++ }
    val senses = rememberPhoneSenses()
    val actions = serverActions(server, sign, senses, refresh = { version++ }, keeps = true, more = { site -> teamPages = teamPages + (site to (teamPages[site] ?: 1) + 1); version++ })
    val scope = rememberCoroutineScope()
    val pages = EntryPages(
        entry = { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.entry(name) }) } },
        // Cleanup 2.40: read and decoded off the main thread, kept in memory only while the page shows it.
        photo = { name, done -> scope.launch { done(withContext(Dispatchers.IO) { server.photo(name) }) } },
    )
    var serverFaces by remember { mutableStateOf<Map<String, WorkerFace>?>(null) }
    var serverPeople by remember { mutableStateOf<List<FacePerson>>(emptyList()) }
    // b42 (Opus M2): `face_people` refused (not the connection or a server failure, R13): not asked again at the next
    // re-reads of the team, since each refused ask withdraws the face part again. Opening the screen again asks anew.
    var peopleRefused by remember { mutableStateOf(false) }
    val sites = facts?.sites.orEmpty().filter { it.supervisor || it.verifier }.map { it.name }
    val registrar = rememberRegistrar(server, sites, facts?.employee) { answer ->
        serverFaces = answer.list?.filter { it.event != FaceRegistration.REMOVED }?.associate { it.employee to it.face }
        serverPeople = answer.list.orEmpty()
        peopleRefused = answer.list == null && answer.unread?.retry != true
    }
    val reregister = { employee: String, reason: String, done: (String) -> Unit ->
        scope.launch { done(withContext(Dispatchers.IO) { server.askReregistration(employee, reason) }) }
        Unit
    }
    LaunchedEffect(sites, version) { if (faces != null && sites.isNotEmpty() && !peopleRefused) registrar.people { } }
    // Team marks without signal (b38, X rows): the phone's part, read off the main thread, again at every change.
    val context = LocalContext.current.applicationContext
    val marksChanged by com.example.erp.face.TeamMarks.changes.collectAsState()
    var offline by remember { mutableStateOf<OfflineMarks?>(null) }
    LaunchedEffect(facts, marksChanged) {
        val user = facts?.user
        // With signal: whether this person marks a team, for the phone's closing sync (PhoneFaces.marksTeam).
        facts?.takeIf { it.online && it.sites != null }?.let { f ->
            withContext(Dispatchers.IO) { com.example.erp.face.PhoneFaces.marksTeam(context, f.marks && f.sites.orEmpty().any { it.supervisor || it.verifier }) }
        }
        offline = if (faces == null || user == null) null else withContext(Dispatchers.IO) {
            OfflineMarks(
                fresh = com.example.erp.face.PhoneFaces.syncFresh(context),
                stop = com.example.erp.face.PhoneFaces.stopWords(context),
                closed = com.example.erp.face.PhoneFaces.closedWords(context),
                phone = com.example.erp.face.TeamMarks.heldMatch(context),
                rows = com.example.erp.face.TeamMarks.shown(context, user),
                keep = { mark, done -> scope.launch { val (kept, words) = withContext(Dispatchers.IO) { com.example.erp.face.TeamMarks.keepOffline(context, user, mark) }; done(kept, words) } },
                dismiss = { id -> scope.launch(Dispatchers.IO) { com.example.erp.face.TeamMarks.dismiss(context, id) } },
            )
        }
    }
    Box {
        when (val shown = facts) {
            null -> Reading("your team", onLeave)
            // The workers' faces are the server's (`face_people`, P155) once read; the phone's own store until then.
            else -> KeptCopy(asOf, { version++ }, fill = true, late = late) {
                TeamScreen(shown, actions, pages, onLeave, ServerTeamDraft, faces?.let { f ->
                    val known = serverFaces
                    TeamFaces(face = { known?.get(it) ?: f.face(it) }, handMarks = f.handMarks, handMarked = f.handMarked, people = serverPeople, reregister = reregister, offline = offline)
                }, openFaces = openFaces, records = records)
            }
        }
        senses.Camera()
    }
}

/** The server's face registration for [sites] (P155); [onPeople] gets every fresh `face_people` answer too. */
@Composable
private fun rememberRegistrar(server: ServerAttendance, sites: List<String>?, me: String?, onPeople: (People) -> Unit = {}): FaceRegistrar {
    val scope = rememberCoroutineScope()
    return remember(server, sites, me) {
        FaceRegistrar(
            agreement = { done -> scope.launch { withContext(Dispatchers.IO) { server.agreement() }.let { (agreement, unread) -> done(agreement, unread) } } },
            people = { done -> scope.launch { withContext(Dispatchers.IO) { server.facePeople(sites, me) }.also(onPeople).let(done) } },
            save = { method, args, done -> scope.launch { done(withContext(Dispatchers.IO) { server.saveFace(method, args) }) } },
        )
    }
}

/**
 * b90 (Opus): the outbox's [OutboxStore.saved] for My team's kept marks: a hand mark counts for K15 once the server took
 * it ([count] false: not counted, nothing said), and the re-registration line is added when the limit is reached.
 */
internal fun handMarkCounter(count: (String) -> Boolean, marks: (String) -> List<Long>, limit: () -> Int, now: () -> Long = System::currentTimeMillis): (com.example.erp.core.Pending) -> String? = saved@{ item ->
    val who = Attendance.handMarkedEmployee(item.args)?.takeIf { item.method == Attendance.SAVE_CAPTURE } ?: return@saved null
    if (!count(who)) return@saved null
    val n = limit()
    reregisterWords("This worker", n, SettingsInUse.now.faceCountWindowDays).takeIf { com.example.erp.core.FacePicks.reregistrationDue(marks(who), now(), n, SettingsInUse.now.faceCountWindowDays) }
}

/**
 * b90 (Opus): the same on the phone's face store, set once at app start (MainActivity), so a mark the outbox settles
 * before My team opens still counts. The face part is started on the main thread, as the screens do; the outbox sends
 * off it and waits. Without the face files nothing is counted (nobody can mark by hand there).
 */
internal fun phoneHandMarks(app: android.content.Context): (com.example.erp.core.Pending) -> String? {
    val main = android.os.Handler(android.os.Looper.getMainLooper())
    fun <T> onMain(block: () -> T): T? {
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) return block()
        var value: T? = null
        val done = java.util.concurrent.CountDownLatch(1)
        main.post { try { value = block() } finally { done.countDown() } }
        // ponytail: a main thread busy for 10 s leaves the mark uncounted; never blocks the outbox longer.
        return if (done.await(10, java.util.concurrent.TimeUnit.SECONDS)) value else null
    }
    return handMarkCounter(
        count = { who -> onMain { FaceKit.available(app) && run { FaceKit.start(app); FaceKit.store.addPick(who) } } == true },
        marks = { who -> onMain { FaceKit.store.handMarks(who) }.orEmpty() },
        limit = { SettingsInUse.now.handMarksBeforeReregistration },
    )
}

/**
 * Face marking on this phone (rule 5): only when [allowed] (core `Access` gives the person face work) and the face
 * files are here; null otherwise. Each worker's face as the phone's face store has it (test mode: registered and
 * approved on this phone): a usable record is registered; a first registration that waits for the PM is not yet.
 */
@Composable
fun rememberTeamFaces(allowed: Boolean): TeamFaces? {
    val context = LocalContext.current
    return remember(allowed) {
        if (!allowed || !FaceKit.available(context)) null
        else {
            FaceKit.start(context)
            TeamFaces(face = { FaceKit.store.workerFace(it) }, handMarks = { FaceKit.store.handMarks(it) }, handMarked = { FaceKit.store.addPick(it) })
        }
    }
}

/**
 * Faces of the team under More (rule 5): HR and the admin have no team sheet of their own. The people are the workers
 * the app already has from the team calls (every site's sheet), never the person signed in. [server] null: nobody is
 * signed in (a test build), so there is no list.
 */
@Composable
fun FacesScreen(
    server: ServerAttendance?, everywhere: Boolean, onLeave: () -> Unit,
    /** The page itself; a test gives one that needs no face files. */
    page: @Composable (online: Boolean, me: String?, registrar: FaceRegistrar) -> Unit = { online, me, registrar ->
        FaceRegister(emptyList(), online, onBack = onLeave, me = me, registrar = registrar, hrOrAdmin = everywhere)
    },
) {
    var loaded by remember { mutableStateOf(false) }
    var online by remember { mutableStateOf(false) }
    var me by remember { mutableStateOf<String?>(null) }
    var sites by remember { mutableStateOf<List<String>?>(emptyList()) }
    var version by remember { mutableIntStateOf(0) }
    var unread by remember { mutableStateOf<Unread?>(null) }
    // While the team is not read: the page's last ask for the workers, answered when the next reading of the team fails too.
    var asked by remember { mutableStateOf<((People) -> Unit)?>(null) }
    LaunchedEffect(server, version) {
        unread = null
        val (facts, why) = server?.let { withContext(Dispatchers.IO) { it.teamOrWhy() } } ?: (null to null)
        online = facts?.online == true
        me = facts?.employee
        // P159: the sites where the person registers faces (`may_register`: every enabled site for the HR Head and
        // the admin, their project's for an HR Exec), so HR registers staff at the office too (R5).
        sites = facts?.sites.orEmpty().filter { it.mayRegister }.map { it.name }
        unread = why
        loaded = true
        if (!online) asked?.invoke(People(null, unread = why))
    }
    // Read once without a connection: read again by itself once it is back, never beside a reading on its way.
    AutoRecover(unread?.retry == true) { version++ }
    val whole = server?.let { rememberRegistrar(it, sites, me) }
    // The workers are asked for only once the team was read (whose sites, and who is never on the list). Until then the page
    // says they could not be loaded, and asking again (its "Try again", a pass) reads the team.
    val registrar = if (online) whole else whole?.let { team ->
        remember(team) {
            FaceRegistrar(team.agreement, { done -> if (asked == null) done(People(null, unread = unread)) else version++; asked = done }, team.save)
        }
    }
    when {
        // Nobody signed in (a test build): there is no server to list the workers.
        registrar == null -> AttendancePage {
            TopBar(onBack = onLeave)
            Text("Faces of the team", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
            Notice(StatusKind.INFO, "Not available yet. The worker list comes from the company system, and it is not on this phone yet.")
        }
        !loaded -> Reading("the workers", onLeave)
        // The workers come from `face_people` (R5); nobody removes a face (P159).
        // Another registrar (the team was read after all) starts the page anew: no late answer of the one before lands in it.
        else -> key(registrar) { page(online, me, registrar) }
    }
}
