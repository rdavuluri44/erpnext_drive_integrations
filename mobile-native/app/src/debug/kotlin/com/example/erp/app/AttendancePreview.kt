package com.example.erp.app

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Attendance
import com.example.erp.core.FaceMark
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnFacts
import com.example.erp.core.PlaceRead
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.Saver
import com.example.erp.core.TeamFacts
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WorkerFace
import java.time.LocalDate
import java.time.LocalDateTime
import org.json.JSONObject

/**
 * Test builds only: own attendance against a stand-in, because there is no sign-in, no real location and no camera
 * yet. Everything is made up and lives in memory only: a supervisor ("you") with two check-in sites (Site A with a
 * fence, a selfie and approval; Office without a fence, selfie or approval) and three workers at Site A. Saves go
 * through the real Saver to a pretend server that answers as the real one does (the same calls, fields, states and
 * refusal codes); the fingerprint question is the real one. The two buttons at the top play the signal and where the
 * phone is (inside the fence, outside it, no location, a made-up location). "Taking a photo" answers a pretend
 * picture at once in the screen tests; on a phone (`camera`) the real in-app camera takes it. Remove with the real
 * attendance (cleanup list).
 */
@Composable
fun AttendancePreviewScreen(
    sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, server: PretendAttendance = StandInServer, draft: AttendanceDraft = StandInOwnDraft,
    settings: AppSettings = AppSettings.DEFAULTS, camera: Boolean = false,
) = StandIn(sign, server, camera) { actions, online -> AttendanceScreen(server.ownFacts(online), actions, onLeave, draft, settings) }

/** Test builds only: the team's attendance against the same stand-in (see [AttendancePreviewScreen]). */
@Composable
fun TeamPreviewScreen(
    sign: (String, (Boolean, String?) -> Unit) -> Unit, onLeave: () -> Unit, server: PretendAttendance = StandInServer, draft: AttendanceDraft = StandInTeamDraft, camera: Boolean = false,
    openFaces: (() -> Unit)? = null, records: Boolean = false,
) =
    StandIn(sign, server, camera) { actions, online ->
        val pages = EntryPages(
            // The stand-in keeps no picture, so its entries say "No photo was kept" (walk F12).
            entry = { name, done -> done(if (online) server.entry(name)?.let(Attendance::entryPage)?.copy(hasPhoto = false) else null) },
            // A plain square: there is no picture behind the stand-in.
            photo = { _, done -> done(if (online) ImageBitmap(64, 64) else null) },
        )
        // On a phone the real face store decides (and nobody is marked without the face files); in the screen tests
        // every worker of the stand-in is registered.
        TeamScreen(server.teamFacts(online), actions, pages, onLeave, draft, if (camera) rememberTeamFaces(true) else TeamFaces(face = { WorkerFace.REGISTERED }), openFaces = openFaces, records = records)
    }

/** Test builds only: registering faces on this phone (test mode) for the stand-in's workers, never oneself. */
@Composable
internal fun StandInFaceTest(onBack: () -> Unit) {
    val facts = StandInServer.teamFacts(true)
    val people = Attendance.facePeople(facts, everywhere = true).map { FaceWho(it.employee, it.employeeName) }
    com.example.erp.face.FaceRegister(people, online = true, onBack = onBack, me = facts.employee, title = Tool.FACE_PHONE.title)
}

/** Test builds only: one pretend server and its drafts for the whole test build, so leaving a screen keeps them. */
internal val StandInServer = PretendAttendance()
private val StandInOwnDraft = AttendanceDraft()
private val StandInTeamDraft = AttendanceDraft()

/** Sign-out: the stand-in's unsent requests go with the real ones. */
internal fun forgetStandInAttendanceDrafts() {
    StandInOwnDraft.clear()
    StandInTeamDraft.clear()
}

/** A pretend picture, as a real photo would be handed on. */
private const val PRETEND_PHOTO = "data:image/jpeg;base64,/9j/2Q=="

/** Where the stand-in says the phone is. */
enum class PretendPlace(val words: String) { INSIDE("inside"), OUTSIDE("outside"), NONE("no location"), MADE_UP("made up") }

@Composable
private fun StandIn(sign: (String, (Boolean, String?) -> Unit) -> Unit, server: PretendAttendance, camera: Boolean, content: @Composable (AttendanceActions, Boolean) -> Unit) {
    // On a phone the real in-app camera takes the photo; in the screen tests a pretend photo answers at once.
    val senses = if (camera) rememberPhoneSenses() else null
    var online by remember(server) { mutableStateOf(server.signal) }
    var where by remember(server) { mutableStateOf(server.where) }
    // Counts the answers, so the screens read the pretend server again after each one.
    var version by remember(server) { mutableStateOf(0) }
    val codes = remember(server) { RefusalCodes(server) }
    val saver = remember(server) { Saver(Tracer(), codes) }
    val actions = AttendanceActions(
        sign = sign,
        save = { id, action, method, args, done ->
            val answer = saver.save(id, action, method, args)
            version++
            done(answer, codes.take(id))
        },
        place = { done -> done(server.place()) },
        photo = senses?.photo ?: object : PhotoTaker {
            override fun take(selfie: Boolean, done: (photo: String?) -> Unit) = done(PRETEND_PHOTO)

            // The stand-in's face check recognises the worker it was asked for (or the first one); oneself gets a photo.
            override fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun?, done: (FaceShot?) -> Unit) =
                done(FaceShot(PRETEND_PHOTO, if (selfie) null else FaceVerdict(true, (who ?: candidates.firstOrNull())?.employee, "Recognised. Accepted.", false, FaceMark(FaceMark.MATCHED))))
        },
        refresh = { version++ },
        phoneSettings = null,
        // In the screen tests the stand-in's face check above answers directly, so a stand-in for the server's check
        // is enough; on a phone (`camera`) there is none, and My team says face marking is not connected (cleanup 2.51).
        identify = if (camera) null else FaceIdentifier { _, _, _, _, _, done -> done(com.example.erp.core.Identified.NoMatch) },
        now = server.now,
    )
    Column(Modifier.fillMaxSize()) {
        OutlineButton(if (online) "Signal: on (stand-in)" else "Signal: off (stand-in)", { online = !online; server.signal = online }, Modifier.padding(horizontal = Look.Gap, vertical = 4.dp))
        OutlineButton("Place: ${where.words} (stand-in)", { where = PretendPlace.entries[(where.ordinal + 1) % PretendPlace.entries.size]; server.where = where }, Modifier.padding(horizontal = Look.Gap, vertical = 4.dp))
        // Reading `version` here makes this part run again after every answer.
        Box(Modifier.weight(1f)) { if (version >= 0) content(actions, online) }
    }
    senses?.Camera()
}

/**
 * Test builds only: the pretend server. It keeps attendance entries in memory and answers the five saving calls and
 * the reading calls with the real server's field names, states and refusal codes, so the screens and the rules read
 * exactly what they will read later. It is a stand-in, not a copy of the server's rules: the real server decides.
 */
class PretendAttendance(val now: () -> LocalDateTime = LocalDateTime::now) : Transport {
    var signal = true
    var where = PretendPlace.INSIDE

    /** Test builds: Site A sends to the engineer first (the site setting `engineer_verification`). */
    var engineerCheck = false

    private class Entry(
        val name: String, val employee: String, val site: String, val shift: String, val date: LocalDate, var state: String, val self: Boolean, val mine: Boolean, val requestId: String,
        var status: String = Attendance.PRESENT, var checkIn: LocalDateTime? = null, var checkOut: LocalDateTime? = null, var checkoutMethod: String? = null, var locationMissing: Boolean = false,
        var revision: Int = 1, var workMode: String = Attendance.NOT_APPLICABLE, var asset: String? = null, var remarks: String? = null, var hasPhoto: Boolean = false,
        var lastCapture: String? = null, var lastPayload: String? = null, var changed: Int = 0,
    )

    private class Worker(val employee: String, val name: String, val designation: String, val machine: Boolean)

    private val workers = listOf(Worker("EMP-W1", "Worker A", "Operator", true), Worker("EMP-W2", "Worker B", "Helper", false), Worker("EMP-W3", "Worker C", "Mason", false))
    private val entries = mutableListOf<Entry>()
    private var serial = 0
    private var ticks = 0

    init {
        val today = now().toLocalDate()
        val (shift, date) = shiftNow()
        fun past(days: Long, employee: String, state: String, self: Boolean) = Entry(
            "FAE-${++serial}", employee, SITE_A, DAY, today.minusDays(days), state, self, mine = true, requestId = "seed-request-000$serial", hasPhoto = true,
            checkIn = today.minusDays(days).atTime(8, 52), checkOut = if (self && state == APPROVED) today.minusDays(days).atTime(18, 5) else null,
            checkoutMethod = if (self && state == APPROVED) "Self check-out" else null, revision = 2,
        )
        entries += past(1, ME, APPROVED, true)
        // No return for correction and no reason on a rejection (P155): a rejection is final.
        entries += past(3, ME, REJECTED, true)
        entries += past(1, "EMP-W1", APPROVED, false)
        entries += past(1, "EMP-W2", REJECTED, false)
        entries += Entry("FAE-${++serial}", "EMP-W3", SITE_A, shift, date, REJECTED, self = false, mine = true, requestId = "seed-request-000$serial", hasPhoto = true, checkIn = now().minusHours(1), revision = 2)
    }

    /** The shift the pretend server takes now and the date it belongs to: day from 06:00, night from 18:00. */
    private fun shiftNow(): Pair<String, LocalDate> {
        val at = now()
        return when {
            at.hour in 6..17 -> DAY to at.toLocalDate()
            at.hour < 6 -> NIGHT to at.toLocalDate().minusDays(1)
            else -> NIGHT to at.toLocalDate()
        }
    }

    /** Where the phone is, as the stand-in's switch says. */
    fun place(): PlaceRead = when (where) {
        PretendPlace.INSIDE -> PlaceRead.Fix(LATITUDE, LONGITUDE, 8.0, now())
        PretendPlace.OUTSIDE -> PlaceRead.Fix(LATITUDE + 239.9 / 111194.9266, LONGITUDE, 8.0, now())
        PretendPlace.NONE -> PlaceRead.Missing(NoPlace.LOCATION_OFF)
        PretendPlace.MADE_UP -> PlaceRead.Fix(LATITUDE, LONGITUDE, 8.0, now(), mock = true)
    }

    // ---- Reading, as the real calls answer.

    private fun shifts(): List<Map<String, Any?>> {
        val (shift, date) = shiftNow()
        val today = now().toLocalDate()
        return listOf(
            mapOf("name" to DAY, "label" to "Day", "start" to "08:00", "end" to "20:00", "attendance_date" to (if (shift == DAY) date else today).toString()),
            mapOf("name" to NIGHT, "label" to "Night", "start" to "20:00", "end" to "08:00", "attendance_date" to (if (shift == NIGHT) date else today).toString()),
        )
    }

    fun bootstrap(): Map<String, Any?> = mapOf(
        "user" to "you@example.com", "employee" to ME, "server_now" to now().toString().replace('T', ' '),
        "check_in_sites" to listOf(
            mapOf("name" to SITE_A, "label" to "Site A", "latitude" to LATITUDE, "longitude" to LONGITUDE, "radius_m" to RADIUS, "maximum_accuracy_m" to 50, "shifts" to shifts(), "shift_now" to shiftNow().first, "self_photo_required" to true),
            mapOf("name" to OFFICE, "label" to "Office", "latitude" to null, "longitude" to null, "radius_m" to 0, "maximum_accuracy_m" to null, "shifts" to shifts(), "shift_now" to shiftNow().first, "self_photo_required" to false,
                // ead47fb: a Poor GPS site, where a check-in or check-out may go without a location (with the selfie).
                "no_location_allowed" to true, "no_location_face_required" to true),
        ),
        "sites" to listOf(mapOf(
            "name" to SITE_A, "label" to "Site A", "supervisor" to true, "approver" to false, "verifier" to false, "shifts" to shifts(), "shift_now" to shiftNow().first, "face_on" to false,
            "assets" to listOf(mapOf("name" to "AST-1", "label" to "Excavator 1"), mapOf("name" to "AST-2", "label" to "Loader 2")),
        )),
    )

    fun myAttendance(): List<Map<String, Any?>> = entries.filter { it.self }.sortedByDescending { it.date }.map {
        mapOf(
            "name" to it.name, "site" to it.site, "shift" to it.shift, "attendance_date" to it.date.toString(), "state" to it.state, "check_in_time" to it.checkIn?.let(::stamp),
            "check_out_time" to it.checkOut?.let(::stamp), "checkout_method" to it.checkoutMethod, "captured_offline" to 0, "location_missing" to if (it.locationMissing) 1 else 0,
            "revision" to it.revision,
        )
    }

    fun team(): Map<String, Any?> {
        val (shift, date) = shiftNow()
        val rows = workers.map { worker ->
            val entry = entries.firstOrNull { !it.self && it.employee == worker.employee && it.shift == shift && it.date == date }
            mapOf(
                "employee" to worker.employee, "employee_name" to worker.name, "designation" to worker.designation, "machine_required" to if (worker.machine) 1 else 0,
                "entry" to entry?.name, "state" to (entry?.state ?: Attendance.NOT_RECORDED), "revision" to entry?.revision, "can_capture" to true,
                "can_edit" to (entry != null && entry.state == DRAFT),
            )
        }
        return mapOf("workers" to rows, "total" to rows.size, "truncated" to false, "attendance_date" to date.toString(), "missing" to rows.count { it["state"] in listOf(Attendance.NOT_RECORDED, DRAFT) })
    }

    fun myRecords(): List<Map<String, Any?>> = entries.filter { !it.self }.sortedWith(compareByDescending<Entry> { it.changed }.thenByDescending { it.date }).map {
        mapOf(
            "name" to it.name, "employee" to it.employee, "employee_name" to workers.first { worker -> worker.employee == it.employee }.name, "site" to it.site, "shift" to it.shift,
            "attendance_date" to it.date.toString(), "state" to it.state,
        )
    }

    fun entry(name: String): Map<String, Any?>? = entries.firstOrNull { it.name == name && !it.self }?.let {
        mapOf(
            "name" to it.name, "employee_name" to workers.first { worker -> worker.employee == it.employee }.name, "site" to it.site, "shift" to it.shift, "attendance_date" to it.date.toString(),
            "attendance_status" to it.status, "state" to it.state, "work_mode" to it.workMode, "asset" to it.asset, "remarks" to it.remarks,
            "photo" to if (it.hasPhoto) "/private/files/field-${it.name}-${it.revision}.jpg" else null, "captured_at" to it.checkIn?.let(::stamp), "revision" to it.revision,
        )
    }

    /** The facts as the app reads them: the answers above, through the rules' own readers. */
    fun ownFacts(online: Boolean): OwnFacts {
        val boot = bootstrap()
        return OwnFacts(boot["employee"] as? String, Attendance.checkInSites(boot), Attendance.ownDays(myAttendance()), Attendance.clockOffset(boot, now()) ?: 0, online)
    }

    fun teamFacts(online: Boolean): TeamFacts {
        val boot = bootstrap()
        return TeamFacts(boot["employee"] as? String, Attendance.teamSites(boot), mapOf(SITE_A to Attendance.teamSheet(team())), Attendance.records(myRecords()), Attendance.clockOffset(boot, now()) ?: 0, online)
    }

    // ---- Saving.

    private fun stamp(moment: LocalDateTime): String = Attendance.serverTime(moment, 0)

    private fun refuse(sentence: String, code: String? = null, status: Int = 417) = Reply.Answer(status, sentence, if (code != null) mapOf("code" to code) else emptyMap())

    private fun ok(vararg fields: Pair<String, Any?>) = Reply.Answer(200, fields = fields.associate { it.first to it.second?.toString() })

    /** The place of a payload against a site: null when it passes, else the refusal. */
    private fun placeRefusal(data: JSONObject, site: String, mayBeMissing: Boolean): Reply.Answer? {
        // ead47fb: without a location only at a Poor GPS site (the office); anywhere else `location_needed`.
        if (mayBeMissing && site == OFFICE && data.optBoolean("no_location")) return null
        if (!data.has("latitude") || !data.has("longitude") || !data.has("accuracy_m") || !data.has("gps_captured_at")) return refuse("Capture a fresh device location before continuing.", "location_needed")
        if (site != SITE_A) return null
        if (data.getDouble("accuracy_m") > 50) return refuse("GPS is not accurate enough. Move outdoors and fetch the location again.", "location_inaccurate")
        if (Attendance.distanceM(data.getDouble("latitude"), data.getDouble("longitude"), LATITUDE, LONGITUDE) > RADIUS) return refuse("You are outside this site's permitted attendance area.", "outside_fence")
        return null
    }

    private val madeUp get() = refuse("This phone reports a made-up location. Switch mock locations off and try again.", "mock_location")

    override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
        if (!signal) return Reply.NoConnection("stand-in: signal off")
        if (method == Attendance.SUBMIT) return submit(args["name"].orEmpty())
        val data = JSONObject(args["payload"] ?: return refuse("No payload."))
        val request = data.optString("request_id")
        if (!ID.matches(request)) return refuse("Missing request identifier. Reopen the check-in screen.", "request_id_needed")
        return when (method) {
            Attendance.CHECK_IN -> checkIn(data, request)
            Attendance.CHECK_OUT -> checkOut(data)
            Attendance.SAVE_CAPTURE -> capture(data, request, args["payload"].orEmpty())
            else -> refuse("The stand-in does not know this call.")
        }
    }

    private fun checkIn(data: JSONObject, request: String): Reply {
        val site = data.optString("site")
        if (site != SITE_A && site != OFFICE) return refuse("You cannot check in at this site.", "not_your_site", 403)
        val (shift, date) = shiftNow()
        entries.firstOrNull { it.self && it.shift == shift && it.date == date }?.let {
            return if (it.requestId == request) ok("name" to it.name, "state" to it.state, "request_id" to request) else refuse("You have already checked in for this shift.", "already_checked_in")
        }
        if (data.optBoolean("mock_location")) return madeUp
        if (site == SITE_A && !data.has("photo")) return refuse("Take a selfie to check in.", "photo_needed")
        if (site == OFFICE && data.optBoolean("no_location") && !data.has("photo")) return refuse("A check-in without a location needs a selfie.", "photo_needed")
        placeRefusal(data, site, mayBeMissing = true)?.let { return it }
        val missing = data.optBoolean("no_location")
        // Site A needs approval; the office does not, but a check-in without a location always goes to an approver.
        val entry = Entry("FAE-${++serial}", ME, site, shift, date, if (site == SITE_A || missing) SUBMITTED else APPROVED, self = true, mine = true, requestId = request, checkIn = now(), locationMissing = missing, hasPhoto = data.has("photo"))
        entries += entry
        return ok("name" to entry.name, "state" to entry.state, "check_in_time" to stamp(now()), "captured_offline" to 0, "shift" to shift, "attendance_date" to date, "location_missing" to missing, "request_id" to request)
    }

    private fun checkOut(data: JSONObject): Reply {
        val entry = entries.firstOrNull { it.name == data.optString("name") && it.self } ?: return refuse("This is not your check-in.", "not_yours", 403)
        if (entry.checkOut == null) {
            if (entry.state !in listOf(SUBMITTED, APPROVED)) return refuse("There is no open check-in to close.", "no_open_check_in")
            if (data.optBoolean("mock_location")) return madeUp
            placeRefusal(data, entry.site, mayBeMissing = true)?.let { return it }
            entry.checkOut = now()
            entry.checkoutMethod = "Self check-out" + if (data.optBoolean("no_location")) ", no location" else ""
            entry.revision++
        }
        return ok("name" to entry.name, "check_out_time" to entry.checkOut?.let(::stamp), "checkout_method" to entry.checkoutMethod, "request_id" to data.optString("request_id"))
    }

    private fun capture(data: JSONObject, request: String, payload: String): Reply {
        if (data.optString("site") != SITE_A) return refuse("You cannot record attendance at this site.", status = 403)
        val employee = data.optString("employee")
        if (employee == ME) return refuse("Use your own check-in to record your attendance.")
        val worker = workers.firstOrNull { it.employee == employee } ?: return refuse("This worker is no longer assigned to you. Refresh your team.", status = 403)
        val capture = data.optString("capture_id")
        if (!ID.matches(capture)) return refuse("Missing capture identifier. Reopen the capture screen.")
        val (shift, date) = shiftNow()
        if (data.optString("shift") != shift) return refuse("Choose one of this site's shifts.", "not_a_site_shift")
        val entry = entries.firstOrNull { !it.self && it.employee == employee && it.shift == shift && it.date == date }
        if (entry != null) {
            if (!entry.mine) return refuse("Another supervisor has already recorded this worker for the shift.")
            if (entry.lastCapture == capture) return if (entry.lastPayload == payload) ok("name" to entry.name, "state" to entry.state, "revision" to entry.revision, "request_id" to request) else refuse("A retry cannot change the capture. Refresh and try again.")
            if (entry.state == REJECTED) return refuse("Attendance for this worker and shift was rejected. A rejection is final.", "rejected_final")
            if (entry.state != DRAFT) return if (entry.requestId == request) ok("name" to entry.name, "state" to entry.state, "request_id" to request) else refuse("Attendance has already been submitted for this worker and shift.")
            if (data.optInt("revision") != entry.revision) return refuse("This record changed. Refresh before editing.")
        }
        val status = data.optString("attendance_status", Attendance.PRESENT)
        val mode = data.optString("work_mode", Attendance.NOT_APPLICABLE)
        val asset = if (data.has("asset")) data.optString("asset") else null
        val remarks = data.optString("remarks").trim()
        when {
            status == Attendance.ABSENT && remarks.isEmpty() -> return refuse("Add a reason when marking a worker absent.")
            (status == Attendance.ABSENT || !worker.machine) && (mode != Attendance.NOT_APPLICABLE || asset != null) -> return refuse("Machine allocation is not applicable to this record.")
            status == Attendance.PRESENT && worker.machine && mode == Attendance.OPERATING && asset !in listOf("AST-1", "AST-2") -> return refuse("Select a machine permitted at this site.")
            status == Attendance.PRESENT && worker.machine && mode !in listOf(Attendance.OPERATING, Attendance.STANDBY) -> return refuse("Choose Operating with a machine, or Standby.")
            status == Attendance.PRESENT && !data.has("photo") && entry?.hasPhoto != true -> return refuse("Capture the worker's photograph.")
        }
        if (data.has("photo") || entry == null) placeRefusal(data, SITE_A, mayBeMissing = false)?.let { return it }
        val saved = entry ?: Entry("FAE-${++serial}", employee, SITE_A, shift, date, DRAFT, self = false, mine = true, requestId = request, revision = 0).also { entries += it }
        saved.state = DRAFT
        saved.status = status
        saved.workMode = mode
        saved.asset = asset
        saved.remarks = remarks.ifEmpty { null }
        saved.hasPhoto = saved.hasPhoto || data.has("photo")
        saved.checkIn = now()
        saved.revision++
        saved.lastCapture = capture
        saved.lastPayload = payload
        saved.changed = ++ticks
        return ok("name" to saved.name, "state" to saved.state, "revision" to saved.revision, "request_id" to request)
    }

    private fun submit(name: String): Reply {
        val entry = entries.firstOrNull { it.name == name && !it.self && it.mine } ?: return refuse("This is not your submission.", status = 403)
        if (entry.state == DRAFT) {
            entry.state = if (engineerCheck) "Pending Verification" else SUBMITTED
            entry.changed = ++ticks
        }
        return ok("name" to entry.name, "state" to entry.state)
    }

    private companion object {
        const val ME = "EMP-ME"
        const val SITE_A = "SITE-A"
        const val OFFICE = "SITE-OFFICE"
        const val DAY = "SHIFT-DAY"
        const val NIGHT = "SHIFT-NIGHT"
        const val DRAFT = "Draft"
        const val SUBMITTED = "Submitted"
        const val APPROVED = "Approved"
        const val REJECTED = "Rejected"
        const val LATITUDE = 17.0
        const val LONGITUDE = 78.0
        const val RADIUS = 100
        val ID = Regex("[A-Za-z0-9_-]{16,80}")
    }
}
