package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Locale

/*
 * Own attendance and team attendance by hand (plan of 30 November 2026, parts 3.1, 3.2 without the face parts, 4
 * and 5; launch review part 2, flows 1 to 5). The server is the contract: `custom_hr/API.md` and, for what the owner
 * built on 30 November, pull request #197 (`Rejected`, `return_for_correction`, `engineer_verification`,
 * `shift_now` and `face_on` on `sites[]`, `chosen_by`). The app shows what the server's fields allow and sends what
 * the person did; the server decides every time. Nothing operational is fixed here: the selfie, the fence, approval,
 * the engineer's check and "returned or rejected" all come from the server's answers.
 *
 * Path table (rule R1, written before the code; one test per row, named by its number: `AttendanceTest` for the
 * rules, `AttendanceScreensTest` for the screens).
 *
 * Own attendance
 * | #   | Way in                                   | Expected                                                              |
 * |-----|------------------------------------------|-----------------------------------------------------------------------|
 * | O1  | inside the fence                         | "Inside the site."; sent with place and its time; the server's answer |
 * | O2  | outside the fence                        | "About N m outside"; still sent: the server refuses (`outside_fence`) |
 * | O3  | no location: permission refused,         | said by its reason; sent with `no_location` and no coordinates; the   |
 * |     | location off, no fix in time             | answer says it goes to the approver                                   |
 * | O4  | a made-up (mock) location                | said plainly; sent with `mock_location`; the server refuses           |
 * | O5  | selfie wanted / not wanted by the site   | a photo step and `photo` only where `self_photo_required`; a selfie   |
 * |     |                                          | given up sends nothing                                                |
 * | O6  | already checked in                       | the button is "Check out"; `already_checked_in` leads to a refresh    |
 * | O7  | check-out without a check-in             | no "Check out" without an open entry; `no_open_check_in` -> my days   |
 * | O8  | a shift over midnight                    | at 01:00 the entry of the server's `attendance_date` (yesterday) is   |
 * |     |                                          | today's: "Check out", never a second check-in                         |
 * | O9  | every refusal code                       | its sentence and where it leads; an unknown code: the server's words  |
 * | O10 | a lost answer, then a retry              | locked to "Try again" / "Discard"; the same request ID, the same      |
 * |     |                                          | payload                                                               |
 * | O11 | no connection                            | "No connection: this cannot be recorded now."; no button              |
 * | O12 | a location less exact than the site      | "Location not exact enough (about N m)"; only when the site says its  |
 * |     | allows                                   | limit                                                                 |
 * | O13 | a site without a fence                   | "Location found"; no inside or outside is claimed                     |
 * | O14 | the entry's state                        | Submitted or Approved and not out: check out; out: nothing; Returned: |
 * |     |                                          | correct; Rejected: final, nothing; an unknown word: nothing           |
 * | O15 | a check-in not approved yet (B30)        | "Waiting for approval" or "Present", as the setting says              |
 * | O16 | correcting a returned check-in           | needs what was corrected; sends name, revision, a fresh place         |
 * | O17 | the result                               | as the server answered: with the approver, approved at once, without  |
 * |     |                                          | a location, a repeated answer                                         |
 * | O18 | the fingerprint                          | follows `own_request_fingerprint` (B33, off by default)               |
 * | O19 | nowhere to check in                      | no employee record; no site (or a supervisor records the person)      |
 * | O20 | someone else's entry (R2)                | another site's or shift's entry is never taken for today's; a missing |
 * |     |                                          | field makes the whole list unreadable, never an empty list            |
 * | O21 | the server refuses, fails or signs out   | a refusal unlocks the form; a failure without an answer locks it      |
 *
 * Team attendance by hand
 * | #   | Way in                                   | Expected                                                              |
 * |-----|------------------------------------------|-----------------------------------------------------------------------|
 * | T1  | a worker of my team, not recorded        | `can_capture`: may be marked                                          |
 * | T2  | a worker NOT of my team                  | no `can_capture`: no button; a send is refused by the server (403)    |
 * | T3  | my own record                            | never marked here: "Use your own check-in"                            |
 * | T4  | recorded by another supervisor           | no entry name and no `can_edit`: shown, not opened, not changed       |
 * | T5  | present                                  | a photo where the site wants one, the place, "by hand"                |
 * | T6  | present without a photo                  | where wanted: not sent, says why; where not wanted: sent without      |
 * | T7  | absent                                   | a reason is needed; no photo, no machine                              |
 * | T8  | the work mode                            | only for a worker who needs a machine: Operating with one of the      |
 * |     |                                          | site's machines, or Standby                                           |
 * | T9  | counts                                   | marked of total, sent, to send; over 500 said plainly                 |
 * | T10 | sending the sheet                        | each of my drafts with its own request ID; one fingerprint; where     |
 * |     |                                          | each went is the server's state (engineer, approver, approved)        |
 * | T11 | part sent, part refused                  | each with its reason; a refused one stays a draft                     |
 * | T12 | a returned entry                         | `can_edit`: corrected with its name and revision                      |
 * | T13 | a rejected entry                         | final: nothing to do                                                  |
 * | T14 | an unknown state word                    | nothing can be done with it                                           |
 * | T15 | no place, or a made-up one               | not sent without a place (the call has no "no location"); a made-up   |
 * |     |                                          | one goes with its mark and the server refuses it (P136)               |
 * | T16 | a lost answer on a mark                  | locked; the same request ID, capture ID and payload                   |
 * | T17 | no connection                            | nothing is marked or sent                                             |
 * | T18 | no shift running at the site             | said plainly; nothing to mark                                         |
 * | T19 | the record changed (older revision)      | the server's sentence and "Refresh"                                   |
 * | T20 | an entry's page                          | its fields, the photo on request, nothing the `can` fields do not     |
 * |     |                                          | allow                                                                 |
 * | T21 | my sent records                          | as `my_records` answers, with the reason of a returned or rejected one|
 * | T22 | the next worker                          | after a save the next one still to mark                               |
 * | T23 | finding a worker                         | by part of the name or the Employee ID, on the list already loaded    |
 */

/** A shift of a site, as `bootstrap` gives it. [attendanceDate] is the date an entry made now belongs to. */
data class SiteShift(val name: String, val label: String?, val start: String?, val end: String?, val attendanceDate: LocalDate?)

/** The site's fence, for the warning before sending only: the server decides inside or outside. */
data class Fence(val latitude: Double?, val longitude: Double?, val radiusM: Double?, val maximumAccuracyM: Double?)

/** One of `bootstrap` `check_in_sites[]`. */
data class CheckInSite(
    val name: String,
    val label: String,
    val fence: Fence,
    val shifts: List<SiteShift>,
    /** The shift the server takes for a check-in now; null: none. */
    val shiftNow: String?,
    val selfPhotoRequired: Boolean,
)

data class SiteAsset(val name: String, val label: String)

/** One of `bootstrap` `sites[]`: a site where the person has a team role. */
data class TeamSite(
    val name: String,
    val label: String,
    val supervisor: Boolean,
    val approver: Boolean,
    val verifier: Boolean,
    val shifts: List<SiteShift>,
    val shiftNow: String?,
    val assets: List<SiteAsset>,
    val faceOn: Boolean = false,
    /** `sites[]` has no fence today; kept for when it has. */
    val fence: Fence? = null,
    /**
     * A present worker needs a photo. The server's call needs one at every site today and names no setting for it;
     * `team_photo_required` is read when the server starts sending it.
     */
    val photoForPresent: Boolean = true,
)

/** One of the person's own check-ins, as `my_attendance` answers it. */
data class OwnEntry(
    val name: String,
    val site: String,
    val shift: String?,
    val attendanceDate: LocalDate,
    val state: String,
    val checkInTime: LocalDateTime? = null,
    val checkOutTime: LocalDateTime? = null,
    val checkoutMethod: String? = null,
    val capturedOffline: Boolean = false,
    val locationMissing: Boolean = false,
    val revision: Int? = null,
    val reviewRemarks: String? = null,
)

/** One worker of `team`. The `can` fields are the server's; the app offers nothing they do not allow. */
data class TeamWorker(
    val employee: String,
    val employeeName: String,
    val designation: String? = null,
    val machineRequired: Boolean = false,
    /** The entry's name; null when there is none or the person may not open it. */
    val entry: String? = null,
    val state: String = Attendance.NOT_RECORDED,
    val revision: Int? = null,
    val canCapture: Boolean = false,
    val canEdit: Boolean = false,
)

/** The answer of `team` for one site and shift. */
data class TeamSheet(val workers: List<TeamWorker>, val total: Int, val truncated: Boolean, val attendanceDate: LocalDate?, val missing: Int)

/** One of `my_records`: an entry the person captured. */
data class SentRecord(val name: String, val employee: String, val employeeName: String, val site: String, val shift: String?, val attendanceDate: LocalDate, val state: String, val reviewRemarks: String? = null)

/** One entry, as `entry` answers it. */
data class EntryPage(
    val name: String,
    val employeeName: String,
    val site: String,
    val shift: String?,
    val attendanceDate: LocalDate,
    val status: String?,
    val state: String,
    val workMode: String? = null,
    val asset: String? = null,
    val remarks: String? = null,
    val reviewRemarks: String? = null,
    val hasPhoto: Boolean = false,
    val capturedAt: LocalDateTime? = null,
    val checkInTime: LocalDateTime? = null,
    val checkOutTime: LocalDateTime? = null,
    val verifiedBy: String? = null,
    val locationMissing: Boolean = false,
    val revision: Int? = null,
)

/** Why the phone has no place. */
enum class NoPlace(val line: String) {
    PERMISSION_REFUSED("No location: the app is not allowed to read it."),
    LOCATION_OFF("No location: the phone's location is switched off."),
    NO_FIX("No location: the phone found none in time."),

    /** The server could not use the place it got, and the person chose to go on without one. */
    CHOSEN("No location: you chose to go on without one."),
}

/** What the phone's location service answered. [Fix.at] is the phone's clock when the place was fetched. */
sealed interface PlaceRead {
    data class Fix(val latitude: Double, val longitude: Double, val accuracyM: Double, val at: LocalDateTime, val mock: Boolean = false) : PlaceRead

    data class Missing(val why: NoPlace) : PlaceRead
}

enum class PlaceKind { INSIDE, OUTSIDE, INEXACT, NO_FENCE, MISSING, MADE_UP }

/** The place in words, before sending. [metresOutside] only for [PlaceKind.OUTSIDE]. */
data class PlaceLine(val kind: PlaceKind, val words: String, val metresOutside: Int? = null)

/** The server's state words, each with what it is called here. An unknown word is never guessed: it allows nothing. */
enum class EntryState(val server: String?, val word: String, val tone: Tone) {
    NOT_RECORDED("Not recorded", "Not marked", Tone.CARE),
    DRAFT("Draft", "Not sent", Tone.CARE),
    WITH_ENGINEER("Pending Verification", "With the engineer", Tone.WAITING),
    SUBMITTED("Submitted", "With the approver", Tone.WAITING),
    VERIFIED("Verified", "With the approver", Tone.WAITING),
    APPROVED("Approved", "Approved", Tone.GOOD),
    RETURNED("Returned", "Returned", Tone.WRONG),
    REJECTED("Rejected", "Rejected", Tone.WRONG),
    UNKNOWN(null, "Unknown", Tone.CARE);

    companion object {
        fun of(state: String?): EntryState = entries.firstOrNull { it.server != null && it.server == state?.trim() } ?: UNKNOWN
    }
}

enum class OwnAction { CHECK_IN, CHECK_OUT, CORRECT }

/** What the person's own attendance at a site is now, and the one thing they may do. [action] null: nothing. */
data class OwnNow(val action: OwnAction?, val entry: OwnEntry?, val line: String, val tone: Tone)

/** Where a refusal leads, so none is a dead end. */
enum class After { READ_PLACE, WITHOUT_LOCATION, PHONE_SETTINGS, SELFIE, REFRESH, REASON, BACK }

data class AttendanceRefusal(val sentence: String, val after: After)

enum class WorkerAction { MARK, CHANGE, OPEN }

/** What the supervisor filled in for one worker. [present] null: not chosen yet. */
data class MarkForm(val present: Boolean? = null, val operating: Boolean? = null, val asset: String? = null, val remarks: String = "")

data class TeamCounts(val total: Int, val marked: Int, val sent: Int, val toSend: Int)

/** What the server says about the person's own attendance. A part that could not be loaded is null and says so. */
data class OwnFacts(
    /** `bootstrap` `employee`; null: no active employee record is linked. */
    val employee: String?,
    val sites: List<CheckInSite>?,
    val days: List<OwnEntry>?,
    /** Server clock minus phone clock, in seconds, from `bootstrap` `server_now`. */
    val clockOffsetS: Long = 0,
    val online: Boolean = true,
)

/** What the server says about the person's team. [teams]: the answer of `team` per site, for that site's `shift_now`. */
data class TeamFacts(
    val employee: String?,
    val sites: List<TeamSite>?,
    val teams: Map<String, TeamSheet?>,
    val records: List<SentRecord>?,
    val clockOffsetS: Long = 0,
    val online: Boolean = true,
)

/**
 * A refusal's `code` stands at the top of the server's answer, beside the sentence; [Saver] hands on the sentence
 * only. This keeps each refusal's code by its tracking number until the screen takes it. The real connection must
 * put the answer's top-level `code` into the reply's fields (for the lead to wire).
 */
class RefusalCodes(private val inner: Transport) : Transport {
    private val codes = HashMap<String, String>()

    @Synchronized
    private fun keep(id: String, code: String?) {
        if (code == null) codes.remove(id) else codes[id] = code
    }

    override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
        keep(trackingId, null)
        val reply = inner.call(method, args, trackingId)
        if (reply is Reply.Answer && reply.status >= 400) keep(trackingId, reply.fields["code"])
        return reply
    }

    /** The code of the last refusal under this tracking number, once. */
    @Synchronized
    fun take(id: String): String? = codes.remove(id)
}

object Attendance {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val CHECK_IN = API + "self_check_in"
    const val CORRECT = API + "self_correct"
    const val CHECK_OUT = API + "self_check_out"
    const val SAVE_CAPTURE = API + "save_capture"
    const val SUBMIT = API + "submit"

    const val NOT_RECORDED = "Not recorded"
    const val PRESENT = "Present"
    const val ABSENT = "Absent"
    const val OPERATING = "Operating"
    const val STANDBY = "Standby"
    const val NOT_APPLICABLE = "Not applicable"

    /** The server's own limit on remarks; longer ones are refused (`remarks_too_long`). */
    const val MAX_REMARKS = 2000

    private val SERVER_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss", Locale.ENGLISH)
    private val CLOCK: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm", Locale.ENGLISH)

    // ---- Reading the server's answers. A row without what it must have makes the whole list unreadable (null):
    // ---- a damaged answer never turns into "no entries" or "nobody on the team".

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    private fun Map<String, Any?>.number(key: String): Double? = when (val value = this[key]) {
        is Number -> value.toDouble()
        is String -> value.trim().toDoubleOrNull()
        else -> null
    }

    private fun Map<String, Any?>.whole(key: String): Int? = number(key)?.toInt()

    /** The server writes a yes as true or 1 (a check box). Anything else, also a missing value, is a no. */
    private fun Map<String, Any?>.yes(key: String): Boolean = when (val value = this[key]) {
        is Boolean -> value
        is Number -> value.toInt() == 1
        is String -> value.trim() == "1" || value.trim().lowercase() == "true"
        else -> false
    }

    private fun rows(value: Any?): List<Map<String, Any?>>? {
        val list = value as? List<*> ?: return null
        val out = ArrayList<Map<String, Any?>>(list.size)
        for (item in list) {
            val row = item as? Map<*, *> ?: return null
            out += row.entries.associate { it.key.toString() to it.value }
        }
        return out
    }

    /** A server time ("2026-11-30 08:57:03", also with fractions of a second), or null when it is not one. */
    fun time(text: String?): LocalDateTime? = try {
        text?.trim()?.takeIf { it.isNotEmpty() }?.let { LocalDateTime.parse(it.substringBefore('.'), SERVER_TIME) }
    } catch (e: DateTimeParseException) {
        null
    }

    private fun day(text: String?): LocalDate? = try {
        text?.trim()?.takeIf { it.isNotEmpty() }?.let(LocalDate::parse)
    } catch (e: DateTimeParseException) {
        null
    }

    private fun shifts(value: Any?): List<SiteShift>? = rows(value)?.map {
        SiteShift(it.text("name") ?: return null, it.text("label"), it.text("start"), it.text("end"), day(it.text("attendance_date")))
    }

    private fun fence(row: Map<String, Any?>) = Fence(row.number("latitude"), row.number("longitude"), row.number("radius_m"), row.number("maximum_accuracy_m"))

    /** `bootstrap` `check_in_sites[]`. */
    fun checkInSites(bootstrap: Map<String, Any?>): List<CheckInSite>? = rows(bootstrap["check_in_sites"])?.map {
        val name = it.text("name") ?: return null
        CheckInSite(name, it.text("label") ?: name, fence(it), shifts(it["shifts"]) ?: return null, it.text("shift_now"), it.yes("self_photo_required"))
    }

    /** `bootstrap` `sites[]`. */
    fun teamSites(bootstrap: Map<String, Any?>): List<TeamSite>? = rows(bootstrap["sites"])?.map {
        val name = it.text("name") ?: return null
        val assets = rows(it["assets"])?.map { asset -> (asset.text("name") ?: return null).let { id -> SiteAsset(id, asset.text("label") ?: id) } } ?: return null
        TeamSite(
            name, it.text("label") ?: name, it.yes("supervisor"), it.yes("approver"), it.yes("verifier"), shifts(it["shifts"]) ?: return null, it.text("shift_now"), assets,
            faceOn = it.yes("face_on"), fence = if (it["latitude"] != null) fence(it) else null,
            photoForPresent = if (it["team_photo_required"] == null) true else it.yes("team_photo_required"),
        )
    }

    /** Server clock minus phone clock in seconds, from `bootstrap` `server_now`; null when the server sent no time. */
    fun clockOffset(bootstrap: Map<String, Any?>, phoneNow: LocalDateTime): Long? =
        time(bootstrap.text("server_now"))?.let { java.time.Duration.between(phoneNow, it).seconds }

    /** `my_attendance`. */
    fun ownDays(answer: Any?): List<OwnEntry>? = rows(answer)?.map {
        OwnEntry(
            it.text("name") ?: return null, it.text("site") ?: return null, it.text("shift"), day(it.text("attendance_date")) ?: return null, it.text("state") ?: return null,
            time(it.text("check_in_time")), time(it.text("check_out_time")), it.text("checkout_method"), it.yes("captured_offline"), it.yes("location_missing"),
            it.whole("revision"), it.text("review_remarks"),
        )
    }

    /** `team`. */
    fun teamSheet(answer: Map<String, Any?>): TeamSheet? {
        val workers = rows(answer["workers"])?.map {
            TeamWorker(
                it.text("employee") ?: return null, it.text("employee_name") ?: return null, it.text("designation"), it.yes("machine_required"),
                it.text("entry"), it.text("state") ?: return null, it.whole("revision"), it.yes("can_capture"), it.yes("can_edit"),
            )
        } ?: return null
        return TeamSheet(workers, answer.whole("total") ?: return null, answer.yes("truncated"), day(answer.text("attendance_date")), answer.whole("missing") ?: return null)
    }

    /** `my_records`. */
    fun records(answer: Any?): List<SentRecord>? = rows(answer)?.map {
        SentRecord(
            it.text("name") ?: return null, it.text("employee") ?: return null, it.text("employee_name") ?: return null, it.text("site") ?: return null,
            it.text("shift"), day(it.text("attendance_date")) ?: return null, it.text("state") ?: return null, it.text("review_remarks"),
        )
    }

    /** `entry`. */
    fun entryPage(answer: Map<String, Any?>): EntryPage? {
        val name = answer.text("name") ?: return null
        val worker = answer.text("employee_name") ?: return null
        val site = answer.text("site") ?: return null
        val date = day(answer.text("attendance_date")) ?: return null
        val state = answer.text("state") ?: return null
        return EntryPage(
            name, worker, site, answer.text("shift"), date, answer.text("attendance_status"), state,
            answer.text("work_mode"), answer.text("asset"), answer.text("remarks"), answer.text("review_remarks"), answer.text("photo") != null,
            time(answer.text("captured_at")), time(answer.text("check_in_time")), time(answer.text("check_out_time")), answer.text("verified_by"),
            answer.yes("location_missing"), answer.whole("revision"),
        )
    }

    // ---- The place, in words. For display only: the server decides.

    /** Metres between two places (the server's own formula). */
    fun distanceM(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val a = Math.toRadians(lat1)
        val b = Math.toRadians(lat2)
        val h = Math.pow(Math.sin((b - a) / 2), 2.0) + Math.cos(a) * Math.cos(b) * Math.pow(Math.sin(Math.toRadians(lon2 - lon1) / 2), 2.0)
        return 6371000 * 2 * Math.asin(Math.min(1.0, Math.sqrt(h)))
    }

    private fun metres(value: Double): Int = Math.round(value).toInt()

    /**
     * The place as the person reads it before sending. "Inside" and "outside" are said only for a site that has a
     * fence, and "not exact enough" only when the site says its limit: the app keeps no limit of its own.
     */
    fun placeLine(fence: Fence?, siteLabel: String, place: PlaceRead): PlaceLine = when (place) {
        is PlaceRead.Missing -> PlaceLine(PlaceKind.MISSING, place.why.line)
        is PlaceRead.Fix -> {
            val limit = fence?.maximumAccuracyM
            val radius = fence?.radiusM ?: 0.0
            when {
                place.mock -> PlaceLine(PlaceKind.MADE_UP, "Your phone says this location is made up. It is sent with that mark, and the server refuses it.")
                limit != null && limit > 0 && place.accuracyM > limit -> PlaceLine(PlaceKind.INEXACT, "Location not exact enough (about ${metres(place.accuracyM)} m).")
                fence?.latitude == null || fence.longitude == null || radius <= 0 ->
                    PlaceLine(PlaceKind.NO_FENCE, "Location found, exact to about ${metres(place.accuracyM)} m.")
                else -> {
                    val outside = distanceM(place.latitude, place.longitude, fence.latitude, fence.longitude) - radius
                    if (outside <= 0) PlaceLine(PlaceKind.INSIDE, "Inside the site.")
                    else metres(Math.ceil(outside)).let { PlaceLine(PlaceKind.OUTSIDE, "About $it m outside $siteLabel.", it) }
                }
            }
        }
    }

    // ---- The person's own attendance.

    fun clock(moment: LocalDateTime): String = CLOCK.format(moment)

    private fun shiftOf(shifts: List<SiteShift>, name: String?): SiteShift? = shifts.firstOrNull { it.name == name }

    /** The shift as a fact: "Day shift, 08:00 to 20:00". The person never chooses it. */
    fun shiftLine(shifts: List<SiteShift>, shiftNow: String?): String? {
        val name = shiftNow ?: return null
        val shift = shiftOf(shifts, name)
        val hours = if (shift?.start != null && shift.end != null) ", ${shift.start} to ${shift.end}" else ""
        return "${shift?.label ?: name} shift$hours"
    }

    /** The date an entry made now belongs to, as the server says (a night shift: the date it starts). */
    fun attendanceDate(shifts: List<SiteShift>, shiftNow: String?): LocalDate? = shiftOf(shifts, shiftNow)?.attendanceDate

    /** The word for an own check-in's state. Not approved yet: "Waiting for approval" or "Present", as B30 says. */
    fun ownWord(state: String, unapprovedWaiting: Boolean): Pair<Tone, String> = when (val known = EntryState.of(state)) {
        EntryState.SUBMITTED, EntryState.VERIFIED, EntryState.WITH_ENGINEER -> if (unapprovedWaiting) Tone.WAITING to "Waiting for approval" else Tone.GOOD to "Present"
        EntryState.APPROVED -> Tone.GOOD to "Present"
        else -> known.tone to known.word
    }

    private fun reason(remarks: String?): String = remarks?.let { " Reason: ${Format.short(it, 200)}" }.orEmpty()

    /**
     * What the person may do at [site] now, from the server's fields only: today's entry is the one of this site,
     * the server's `shift_now` and that shift's `attendance_date`. Nothing is offered for a state the app does not know.
     */
    fun ownNow(site: CheckInSite, days: List<OwnEntry>, unapprovedWaiting: Boolean = AppSettings.DEFAULTS.attendanceUnapprovedWaiting): OwnNow {
        val shift = site.shiftNow ?: return OwnNow(null, null, "This site has no shift running now. Ask the attendance manager.", Tone.CARE)
        // Without the shift's date the app cannot tell which entry is today's: "Check in" is offered and the server decides.
        val date = attendanceDate(site.shifts, shift)
        val entry = date?.let { day -> days.firstOrNull { it.site == site.name && it.shift == shift && it.attendanceDate == day } }
            ?: return OwnNow(OwnAction.CHECK_IN, null, "Not checked in yet.", Tone.CARE)
        val checkedIn = entry.checkInTime?.let { " at ${clock(it)}" }.orEmpty()
        return when (val state = EntryState.of(entry.state)) {
            EntryState.REJECTED -> OwnNow(null, entry, "Your check-in was rejected. A rejection is final: the day is not counted.${reason(entry.reviewRemarks)}", Tone.WRONG)
            EntryState.RETURNED -> OwnNow(OwnAction.CORRECT, entry, "Your check-in was returned to correct.${reason(entry.reviewRemarks)}", Tone.WRONG)
            EntryState.SUBMITTED, EntryState.APPROVED -> {
                val (tone, word) = ownWord(entry.state, unapprovedWaiting)
                val out = entry.checkOutTime
                if (out != null) OwnNow(null, entry, "Checked in$checkedIn, checked out at ${clock(out)}${method(entry.checkoutMethod)}. $word.", Tone.PLAIN)
                else OwnNow(OwnAction.CHECK_OUT, entry, "Checked in$checkedIn. $word.", tone)
            }
            EntryState.UNKNOWN -> OwnNow(null, entry, "The server gave a state this app does not know. Nothing can be done with it here.", Tone.CARE)
            // The server's own check-in makes none of these; shown as they are, with nothing to do.
            else -> OwnNow(null, entry, "Checked in$checkedIn. ${state.word}.", Tone.WAITING)
        }
    }

    /** A check-out the person did not make themselves says how it was made (for example by the system). */
    private fun method(method: String?): String = when {
        method == null || method.startsWith("Self check-out") -> ""
        method.startsWith("Automatic") -> " by the system"
        else -> " (${method.lowercase()})"
    }

    /** Every code the server gives with a refusal of own attendance (API.md, and `rejected_final` of #197). */
    val CODES: List<String> = listOf(
        "outside_fence", "location_inaccurate", "location_old", "location_needed", "location_invalid", "mock_location", "photo_needed",
        "already_checked_in", "not_a_site_shift", "no_shift", "offline_too_old", "time_future", "time_needed", "clock_invalid",
        "checkout_before_check_in", "closed_automatically", "no_open_check_in", "not_yours", "not_returned", "reason_needed", "rejected_final",
        "no_employee", "supervisor_records", "not_your_site", "company_mismatch", "request_id_needed", "request_id_used", "remarks_too_long", "refused",
    )

    /**
     * What a refusal says and where it leads (plan 4.2). [server] is the server's own sentence, as [Saver] made it
     * readable; it is shown for `refused`, for a code this app does not know and when the server sent no code.
     */
    fun refusal(code: String?, server: String, siteLabel: String? = null, place: PlaceLine? = null): AttendanceRefusal = when (code) {
        "outside_fence" -> AttendanceRefusal(
            (place?.metresOutside?.let { "You are about $it m outside ${siteLabel ?: "the site"}." } ?: "You are outside ${siteLabel ?: "the site"}'s attendance area.") +
                " Go to the site and read the place again.",
            After.READ_PLACE,
        )
        "location_inaccurate" -> AttendanceRefusal("The location is not exact enough. Step outside or wait a moment, then read the place again.", After.READ_PLACE)
        "location_old" -> AttendanceRefusal("The location was read too long ago. Read the place again.", After.READ_PLACE)
        "location_needed", "location_invalid" -> AttendanceRefusal("No usable location reached the server. Read the place again, or go on without a location: then the approver decides.", After.WITHOUT_LOCATION)
        "mock_location" -> AttendanceRefusal("Your phone says the location is made up. Switch off any app that changes the location, then read the place again. The attempt was recorded.", After.PHONE_SETTINGS)
        "photo_needed" -> AttendanceRefusal("This site needs a selfie.", After.SELFIE)
        "already_checked_in" -> AttendanceRefusal("You are already checked in for this shift.", After.REFRESH)
        "not_a_site_shift", "no_shift" -> AttendanceRefusal("This site has no shift running now. Ask the attendance manager.", After.BACK)
        "offline_too_old" -> AttendanceRefusal("This was saved too long ago and is no longer accepted. Ask your approver to record the day.", After.REFRESH)
        "time_future", "time_needed", "clock_invalid" -> AttendanceRefusal("The phone's clock is wrong. Set it to automatic time, connect once and try again.", After.PHONE_SETTINGS)
        "checkout_before_check_in" -> AttendanceRefusal("A check-out cannot be before the check-in. Check the phone's clock.", After.REFRESH)
        "closed_automatically" -> AttendanceRefusal("This shift was already closed by the system. Nothing more is needed.", After.REFRESH)
        "no_open_check_in" -> AttendanceRefusal("There is no open check-in to close.", After.REFRESH)
        "not_yours" -> AttendanceRefusal("This is not your check-in.", After.REFRESH)
        "not_returned" -> AttendanceRefusal("Only a returned check-in can be corrected. This one is no longer returned.", After.REFRESH)
        "rejected_final" -> AttendanceRefusal("This was rejected. A rejection is final: the day is not counted.", After.REFRESH)
        "reason_needed" -> AttendanceRefusal("Say what you corrected.", After.REASON)
        "remarks_too_long" -> AttendanceRefusal("The text is too long: at most $MAX_REMARKS characters.", After.REASON)
        "no_employee" -> AttendanceRefusal("Your sign-in is not linked to an employee record. Ask HR.", After.BACK)
        "supervisor_records" -> AttendanceRefusal("Your supervisor records your attendance. Nothing is needed here.", After.BACK)
        "not_your_site", "company_mismatch" -> AttendanceRefusal("You cannot check in at this site. Ask HR.", After.REFRESH)
        "request_id_needed", "request_id_used" -> AttendanceRefusal("The server could not take this request. Go back and start it again.", After.BACK)
        else -> AttendanceRefusal(server, After.BACK)
    }

    // ---- What is sent. The server's calls take one `payload`; every save carries its request ID.

    /** The server's clock for a moment on the phone's clock. */
    fun serverTime(phone: LocalDateTime, clockOffsetS: Long): String = SERVER_TIME.format(phone.plusSeconds(clockOffsetS))

    /** The place as it is sent: its numbers and when it was fetched, or the "no location" mark with no numbers at all. */
    fun placeFields(place: PlaceRead, clockOffsetS: Long): Map<String, Any?> = when (place) {
        is PlaceRead.Missing -> mapOf("no_location" to true)
        is PlaceRead.Fix -> mapOf("latitude" to place.latitude, "longitude" to place.longitude, "accuracy_m" to place.accuracyM, "gps_captured_at" to serverTime(place.at, clockOffsetS)) +
            if (place.mock) mapOf("mock_location" to true) else emptyMap()
    }

    /** `self_check_in`: no shift (the server chooses it); a photo only when one was taken. */
    fun checkInFields(site: String, place: PlaceRead, photo: String?, requestId: String, clockOffsetS: Long): Map<String, Any?> =
        mapOf("site" to site, "request_id" to requestId) + placeFields(place, clockOffsetS) + (if (photo != null) mapOf("photo" to photo) else emptyMap())

    /** `self_check_out`. */
    fun checkOutFields(entry: String, place: PlaceRead, requestId: String, clockOffsetS: Long): Map<String, Any?> =
        mapOf("name" to entry, "request_id" to requestId) + placeFields(place, clockOffsetS)

    /** `self_correct`: the entry, the revision the screen showed, what was corrected and a fresh place. */
    fun correctFields(entry: OwnEntry, remarks: String, place: PlaceRead, photo: String?, requestId: String, clockOffsetS: Long): Map<String, Any?> =
        mapOf("name" to entry.name, "remarks" to remarks.trim(), "revision" to entry.revision, "request_id" to requestId).filterValues { it != null } +
            placeFields(place, clockOffsetS) + (if (photo != null) mapOf("photo" to photo) else emptyMap())

    /**
     * `save_capture` for one worker marked by hand. [requestId] names the entry, [captureId] this attempt. A
     * correction carries the entry and the revision last seen. The call has no "no location": [place] is a fix.
     */
    fun markFields(site: String, shift: String, worker: TeamWorker, form: MarkForm, place: PlaceRead.Fix, photo: String?, requestId: String, captureId: String, clockOffsetS: Long): Map<String, Any?> {
        val present = form.present == true
        val machine = present && worker.machineRequired
        return mapOf(
            "site" to site, "shift" to shift, "employee" to worker.employee, "request_id" to requestId, "capture_id" to captureId,
            "attendance_status" to if (present) PRESENT else ABSENT,
            "work_mode" to if (machine) (if (form.operating == true) OPERATING else STANDBY) else NOT_APPLICABLE,
            "asset" to if (machine && form.operating == true) form.asset else null,
            "remarks" to form.remarks.trim().ifEmpty { null },
            "photo" to if (present) photo else null,
            "name" to worker.entry, "revision" to if (worker.entry != null) worker.revision else null,
            "chosen_by" to "by_hand",
        ).filterValues { it != null } + placeFields(place, clockOffsetS)
    }

    /** `submit`: plain arguments, not a payload. */
    fun submitArgs(entry: String, requestId: String): Map<String, String?> = mapOf("name" to entry, "request_id" to requestId)

    /** The one argument of a payload call. */
    fun payload(fields: Map<String, Any?>): Map<String, String?> = mapOf("payload" to json(fields))

    /** A flat JSON object of texts, numbers and yes/no. Written here because the rules module has no JSON library. */
    fun json(fields: Map<String, Any?>): String = fields.entries.joinToString(",", "{", "}") { (key, value) ->
        quote(key) + ":" + when (value) {
            null -> "null"
            is Boolean, is Int, is Long -> value.toString()
            is Double -> BigDecimal.valueOf(value).toPlainString()
            else -> quote(value.toString())
        }
    }

    private fun quote(text: String): String = buildString(text.length + 2) {
        append('"')
        for (c in text) {
            when {
                c == '"' -> append("\\\"")
                c == '\\' -> append("\\\\")
                c == '\n' -> append("\\n")
                c < ' ' -> append("\\u").append(c.code.toString(16).padStart(4, '0'))
                else -> append(c)
            }
        }
        append('"')
    }

    // ---- The server's answer, in words. Nothing here is said before the answer came.

    private fun where(state: String?, unapprovedWaiting: Boolean): String = when (EntryState.of(state)) {
        EntryState.APPROVED -> "Approved."
        EntryState.SUBMITTED, EntryState.VERIFIED -> if (unapprovedWaiting) "With the approver: waiting for approval." else "With the approver."
        EntryState.WITH_ENGINEER -> "With the engineer."
        EntryState.RETURNED -> "Returned to correct."
        EntryState.REJECTED -> "Rejected."
        else -> "The server answered a state this app does not know."
    }

    /** After `self_check_in`. A repeated request answers the name and the state only. */
    fun checkedIn(answer: Map<String, String?>, unapprovedWaiting: Boolean): String {
        val at = time(answer["check_in_time"])?.let { " at ${clock(it)}" }.orEmpty()
        val missing = answer["location_missing"]?.lowercase().let { it == "true" || it == "1" }
        return "Checked in$at. " + where(answer["state"], unapprovedWaiting) + if (missing) " No location was recorded, so the approver decides." else ""
    }

    /** After `self_check_out`. */
    fun checkedOut(answer: Map<String, String?>): String {
        val at = time(answer["check_out_time"])?.let { " at ${clock(it)}" }.orEmpty()
        return "Checked out$at." + if (answer["checkout_method"]?.contains("no location") == true) " No location was recorded." else ""
    }

    /** After `self_correct`. */
    fun corrected(answer: Map<String, String?>, unapprovedWaiting: Boolean): String = "Sent again. " + where(answer["state"], unapprovedWaiting)

    /** After `submit`: where the entry went, by the server's state. */
    fun sent(state: String?): Pair<Tone, String> = when (val known = EntryState.of(state)) {
        EntryState.WITH_ENGINEER -> Tone.WAITING to "with the engineer, who checks it first"
        EntryState.SUBMITTED, EntryState.VERIFIED -> Tone.WAITING to "with the approver"
        EntryState.APPROVED -> Tone.GOOD to "approved"
        EntryState.UNKNOWN -> Tone.CARE to "sent; the server answered a state this app does not know"
        else -> known.tone to known.word.lowercase()
    }

    // ---- The team.

    /**
     * What the person may do with one worker, from the server's `can` fields only, and the line that says why not.
     * [me] is the person's own Employee ID: their own attendance is never marked here.
     */
    fun workerAction(worker: TeamWorker, me: String?): Pair<WorkerAction?, String?> {
        val state = EntryState.of(worker.state)
        return when {
            me != null && worker.employee == me -> null to "This is you. Use your own check-in."
            state == EntryState.UNKNOWN -> null to "The server gave a state this app does not know."
            state == EntryState.REJECTED -> (if (worker.entry != null) WorkerAction.OPEN else null) to "Rejected: final. The day is not counted."
            state == EntryState.NOT_RECORDED -> if (worker.canCapture) WorkerAction.MARK to null else null to "Not on your team: another supervisor marks this worker."
            worker.entry != null && worker.canEdit -> WorkerAction.CHANGE to if (state == EntryState.RETURNED) "Returned to you to correct." else null
            worker.entry != null -> WorkerAction.OPEN to null
            else -> null to "Recorded by another supervisor."
        }
    }

    /** A draft of mine that can be sent now. A returned entry is corrected first (that makes it a draft again). */
    fun sendable(sheet: TeamSheet): List<TeamWorker> = sheet.workers.filter { it.entry != null && it.canEdit && EntryState.of(it.state) == EntryState.DRAFT }

    /** Marked: anything but "not recorded". Sent: what the server no longer counts as missing. */
    fun counts(sheet: TeamSheet): TeamCounts =
        TeamCounts(sheet.total, sheet.workers.count { EntryState.of(it.state) != EntryState.NOT_RECORDED }, (sheet.total - sheet.missing).coerceAtLeast(0), sendable(sheet).size)

    /** The workers whose name or Employee ID holds [text] (any case); all of them for an empty search. */
    fun find(workers: List<TeamWorker>, text: String): List<TeamWorker> =
        text.trim().let { q -> if (q.isEmpty()) workers else workers.filter { it.employeeName.contains(q, true) || it.employee.contains(q, true) } }

    /** The next worker still to mark, after [after] in the list's order (then from the top); null when none is left. */
    fun nextToMark(sheet: TeamSheet, after: String, me: String?): TeamWorker? {
        val open = sheet.workers.filter { it.employee != after && workerAction(it, me).first == WorkerAction.MARK }
        val at = sheet.workers.indexOfFirst { it.employee == after }
        return open.firstOrNull { sheet.workers.indexOf(it) > at } ?: open.firstOrNull()
    }

    /**
     * The first reason this mark cannot be sent, or null when it may be. Only what the call itself needs: the server
     * checks everything again. [place] null: still being read.
     */
    fun markProblem(form: MarkForm, worker: TeamWorker, site: TeamSite, place: PlaceRead?, hasPhoto: Boolean): String? {
        val present = form.present ?: return "Choose Present or Absent."
        val correcting = worker.entry != null
        return when {
            form.remarks.trim().length > MAX_REMARKS -> "The text is too long: at most $MAX_REMARKS characters."
            !present && form.remarks.isBlank() -> "Add the reason for the absence."
            present && worker.machineRequired && form.operating == null -> "Choose Operating with a machine, or Standby."
            present && worker.machineRequired && form.operating == true && site.assets.none { it.name == form.asset } -> "Choose the machine this worker operates."
            // A correction keeps the entry's photo unless a new one is taken; the server says when it still needs one.
            present && site.photoForPresent && !hasPhoto && !correcting -> "Take the worker's photo."
            place == null -> "The place is still being read."
            place is PlaceRead.Missing -> "${place.why.line} A worker cannot be marked without a place: read it again."
            else -> null
        }
    }
}
