package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime

/*
 * Attendance exceptions (AD3; the owner's API.md "Attendance exceptions", P156, P159): a rejected day, a supervisor who marked
 * many workers by hand, or a person who checked in without a location. The admin and the HR Head see all, a project
 * manager and an HR Exec their sites' ones (`attendance_exceptions`, GET); one opens with `attendance_exception_detail`
 * (GET) and is reviewed with `attendance_exception_review` (POST, signed on the phone): a cause, what was done, kept
 * open ("Under review") or closed for good. Who may review is the server's `can_review` only. HR records or links the
 * worked day on the phone (`attendance_exception_record_day`, R18, batch S-D) where the admin allows it. Nothing here
 * is kept on the phone but a signed decision whose answer was lost (SD6, sent again with its first signature).
 *
 * Path table (one test per row in ExceptionsTest, named by its number):
 *
 * | #   | Part             | Valid                                                       | Invalid / edge                                      |
 * |-----|------------------|-------------------------------------------------------------|-----------------------------------------------------|
 * | X1  | the list         | rows read strictly, in the server's order                   | no list, a row without name, site, revision, opened |
 * |     |                  |                                                             | time or `can_review`: unreadable (null), never shorter |
 * | X2  | the kind         | Rejection: `entry` or `face_capture`; Supervisor review:    | an unknown kind, or a kind without its own fields   |
 * |     |                  | window, hand and team marks, percent; No-location review:   | (or of the wrong type): unreadable                  |
 * |     |                  | window and `no_location_check_ins`                          |                                                     |
 * | X3  | the state        | Open, Under review, Closed: "Open", "Being reviewed",       | any other word: unreadable                          |
 * |     |                  | "Closed", each with its icon                                |                                                     |
 * | X4  | the summary      | each kind's own sentence, with the person's name; S4: the   | no name: "A worker" / "Someone"; the supervisor is a |
 * |     |                  | supervisor and who rejected as "Name (Role)" when named     | user ID: never shown ("The supervisor")             |
 * | X14 | other people     | S4 (NP-11): `captured_by`, `rejected_by`, `supervisor`,     | no `_name`: not named (today's words); no           |
 * |     |                  | `reviewed_by` by `_name` and `_role_word`                   | `_role_word`: the name alone; not text: unreadable  |
 * | X5  | how long open    | `days_open` 0: "Opened today", 1: "Open 1 day", n: "Open n  | closed, or no `days_open`: nothing said             |
 * |     |                  | days"                                                       |                                                     |
 * | X6  | the detail       | `causes` (server order), the entry's or capture's details   | `causes` not a list of words, details not an object |
 * |     |                  | in words                                                    | (or null): unreadable                               |
 * | X7  | who may review   | `can_review` true and not closed                            | false, or closed: no review part                    |
 * | X8  | what is sent     | name, state, cause (when chosen), action_taken, revision,   | closing without a cause or what was done, a cause   |
 * |     |                  | request_id                                                  | not in `causes`, no review allowed: nothing sent    |
 * | X9  | what was done    | at most 2,000 characters, counted as the server counts      | 2,001: not sent, the rule is said                   |
 * |     |                  | (an emoji is one)                                           |                                                     |
 * | X10 | the filters      | state, kind and site as the server takes them; none: the    |                                                     |
 * |     |                  | server's default (not closed)                               |                                                     |
 * | X11 | refusals         | each code of API.md its plain sentence                      | an unknown code: the request ID's sentence or null  |
 * | X12 | out of date      | `changed`, `not_found`, `exception_closed`: read it again   | any other code: stays as it is                      |
 * | X13 | the request ID   | one per exception, revision, state, cause and text: a retry | another state, cause or text: another request       |
 * |     |                  | is the same request                                         |                                                     |
 * | X15 | the photo (R17)  | a rejection's entry: `entry_photo`; its face capture:       | another kind, or neither named: no photo call; a    |
 * |     |                  | `attendance_exception_photo` (batch S-D), in memory only    | refusal or none: its words ([photoRefusal]), never  |
 * |     |                  |                                                             | "on the web"                                        |
 * |     |                  | a capture's photo only with `can_review` (batch S-D)        | without `can_review`: no photo call                 |
 * | X16 | the worked day   | R18 (batch S-D): with `can_record_day`, HR records the day  | no `can_record_day`, another status, no reason or   |
 * |     | (R18)            | (`Present` or `Half Day`) with a reason of up to 500, the   | over 500: nothing sent; each refusal its words;     |
 * |     |                  | revision and a request ID: a signed decision                | `already_linked`, `changed`: read again             |
 * | X17 | one tap (P316)   | a cause without follow-up (`follow_up_causes`) closes with  | a follow-up cause without a note: kept open (Under  |
 * |     |                  | no note; with a note every cause closes; our words shown    | review); an older server (no list): every cause     |
 * |     |                  | for the server's causes                                     | needs a note; an unknown cause: its server word     |
 * | X19 | what was done,   | `action_choices` of the chosen cause: one tap sends its     | a choice not in the cause's list, or none sent by   |
 * |     | tapped (P316)    | words as `action_choice` (and closes); typing stays         | the server: not offered, never sent                 |
 * | X18 | Why at Reject    | `cause` only to a server in [CAUSE_CONTRACTS], with Reject  | any other server: no Why row, nothing sent          |
 * | X20 | a cancelled day  | P24: kind `Approved day cancelled`, opened closed: who      | no day: unreadable; an older problem of the entry   |
 * |     | (P24)            | cancelled it, why, not counted or now a Half Day, its photo | has no photo here; `not_allowed` on the worked day: |
 * |     |                  |                                                             | the server's sentence, and the problem read again   |
 */

enum class ExceptionKind(val server: String, val word: String) {
    REJECTION("Rejection", "Day rejected"),
    SUPERVISOR("Supervisor review", "Supervisor review"),
    NO_LOCATION("No-location review", "No location"),
    /** X20 (P24): opened closed by HR's cancel of an approved day. */
    DAY_CANCELLED("Approved day cancelled", "Approved day cancelled"),
    ;

    companion object {
        fun of(text: String?): ExceptionKind? = entries.firstOrNull { it.server == text }
    }
}

enum class ExceptionState(val server: String, val word: String, val tone: Tone) {
    // P316 (texts table, owner 20 Dec 2026): what the person must do, in site words.
    OPEN("Open", "Needs your answer", Tone.CARE),
    UNDER_REVIEW("Under review", "Waiting for a fix", Tone.WAITING),
    CLOSED("Closed", "Done", Tone.GOOD),
    ;

    companion object {
        fun of(text: String?): ExceptionState? = entries.firstOrNull { it.server == text }
    }
}

data class AttendanceException(
    val name: String,
    val kind: ExceptionKind,
    val state: ExceptionState,
    val openedAt: LocalDateTime,
    val site: String,
    val employee: String?,
    val employeeName: String?,
    val attendanceDate: LocalDate?,
    val entry: String?,
    val faceCapture: String?,
    val rejectedAt: LocalDateTime?,
    val rejectionRemarks: String?,
    val windowFrom: LocalDate?,
    val windowTo: LocalDate?,
    val handMarks: Int?,
    val teamMarks: Int?,
    val handMarkPercent: BigDecimal?,
    val noLocationDays: Int?,
    val cause: String?,
    val actionTaken: String?,
    val attendanceRecord: String?,
    val correctionReason: String?,
    val reviewedAt: LocalDateTime?,
    val revision: Int,
    val canReview: Boolean,
    val daysOpen: Int?,
    /** S4 (NP-11): the people it names, as shown ("Meena (Supervisor)", [Format.person]); null when not named. */
    val capturedBy: String? = null,
    val rejectedBy: String? = null,
    val supervisor: String? = null,
    val reviewedBy: String? = null,
    /** X19 (P316): what was done, as tapped (apart from a typed note); null when nothing was tapped. */
    val actionChoice: String? = null,
) {
    /** Who it is about, in words: the name, else the Employee ID; never a user ID or mail address. */
    val person: String? get() = employeeName ?: employee
}

/** One exception as `attendance_exception_detail` answers it: the causes to choose from and what the record says now, in words. */
data class ExceptionPage(
    val exception: AttendanceException, val causes: List<String>, val details: List<String>, val hasPhoto: Boolean, val canRecordDay: Boolean = false,
    /** X17 (P316): the causes that need what was done before closing; an older server names none: all of them. */
    val followUpCauses: List<String> = causes,
    /** X19 (P316): by cause, the tap choices of what was done; none from an older server. */
    val actionChoices: Map<String, List<String>> = emptyMap(),
    /** P316 (X2): the lines of [details] the server flags as something wrong (no location, no signal, the face, the reasons): shown first. */
    val warnings: List<String> = emptyList(),
)

/** X17 (P316): Done closes it; Save keeps a follow-up cause open (Under review) until someone writes what was done. */
enum class Review(val state: ExceptionState, val button: String, val done: String) {
    KEEP_OPEN(ExceptionState.UNDER_REVIEW, "Save", "Saved. It stays open until someone writes what was done."),
    CLOSE(ExceptionState.CLOSED, "Done", "Done. Thank you."),
}

object Exceptions {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val LIST = API + "attendance_exceptions"
    const val DETAIL = API + "attendance_exception_detail"
    const val REVIEW = API + "attendance_exception_review"
    const val ACTION_MAX = 2000
    /** X15: a rejected entry's photo (HR and the admin may see it while its exception is open). */
    const val ENTRY_PHOTO = API + "entry_photo"
    // OWNER-AGENT: batch S-D's call (worktree sd-exceptions, not on the owner's main yet): the rejected face capture's
    // photo for someone who may review the exception, on the key phone. An older server refuses it: PHOTO_FAILED's words.
    const val CAPTURE_PHOTO = API + "attendance_exception_photo"
    const val SEE_PHOTO = "See the photo"
    const val PHOTO_GONE = "This photo is no longer kept."
    private val INT_MAX = BigDecimal(Int.MAX_VALUE)

    /** X15: which call reads this exception's photo and with what; null when it has none to read. */
    fun photoCall(x: AttendanceException): Pair<String, Map<String, String?>>? = when {
        x.kind != ExceptionKind.REJECTION && x.kind != ExceptionKind.DAY_CANCELLED -> null
        x.entry != null -> ENTRY_PHOTO to mapOf("name" to x.entry)
        // Batch S-D: the capture's photo only for someone who may review the exception.
        x.faceCapture != null && x.canReview -> CAPTURE_PHOTO to mapOf("name" to x.name)
        else -> null
    }

    /** X15: why the photo is not shown, from the refusal's [status] and [code] (null, null: no answer). */
    fun photoRefusal(status: Int?, code: String?): String =
        if (code == "no_photo" || status == 404) PHOTO_GONE else FaceQueue.photoRefusal(status, code)

    /** Said while no attendance record is linked: HR records the day (R18, X16), and it shows here once linked. */
    const val LINK_NOT_YET = "HR records the worked day; once it is linked, it shows here."

    /** X16 (R18, batch S-D): HR records the worked day from the phone; a signed decision. */
    const val RECORD_DAY = API + "attendance_exception_record_day"
    const val RECORD_DAY_BUTTON = "Record the worked day"
    const val DAY_RECORDED = "The worked day is recorded and linked."
    const val DAY_REASON_MAX = 500
    const val DAY_REASON_NEEDED = "Write why the day is recorded."
    const val DAY_REASON_TOO_LONG = "The reason can be at most 500 characters."
    /** The statuses the server takes, with the words shown. */
    val DAY_STATUSES = listOf("Present" to "Present", "Half Day" to "Half day")
    const val CAUSE_NEEDED = "Tap why it happened first."
    const val ACTION_NEEDED = "This needs a fix. Write what was done, then tap Done."

    // P316 texts (owner, 20 Dec 2026): the screen's words; the server keeps its own names.
    const val TITLE = "Attendance problems"
    const val QUESTION = "Why did this happen?"
    const val EMPTY = "No attendance problems. Nothing to answer."
    const val NOT_DONE = "Not done"
    const val DONE = "Done"
    const val FILTER = "Filter"
    const val MORE = "More details"
    const val FOLLOW_UP = "Someone must fix this. Write what was done, and it closes."
    const val NOTE_OPTIONAL = "Anything to add? (optional)"
    const val NOTE_NEEDED = "What was done?"
    const val DAY_QUESTION = "Did the worker work that day?"
    const val WHY_OPTIONAL = "Why? (optional)"
    /** X9: the counter shows only from here on. */
    const val COUNT_FROM = 1900

    /** X17: our words for the server's causes, in its order; a cause this app does not know shows as the server sends it. */
    private val CAUSE_WORDS = mapOf(
        "Supervisor" to "The supervisor's mistake", "Process" to "How we do things on site",
        "Technical" to "Phone or app problem", "Other" to "Something else",
    )

    fun causeWord(cause: String): String = CAUSE_WORDS[cause] ?: cause

    /** X18: the causes offered at Reject (the server takes these four), and the server's no-follow-up one. */
    val REJECT_CAUSES = CAUSE_WORDS.keys.toList()
    private const val NO_FOLLOW_UP = "Supervisor"

    /** X18: the servers that take `cause` with Reject (P316); any other refuses an unknown argument. */
    val CAUSE_CONTRACTS = setOf("cd5d3d2ab7ee", "8e95269e8bd6", "6798e23f5201", "b931936690b6", "98e28489cc68", "dc89fc661a31", "e3f44921a022", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    fun takesCause(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CAUSE_CONTRACTS

    /** X18: what the approver reads after a rejection sent with [cause]. */
    fun rejectedWith(cause: String): String = if (cause == NO_FOLLOW_UP) REJECTED_CLOSED else REJECTED_OPEN

    private const val REJECTED_CLOSED = "Rejected. The problem is closed."
    private const val REJECTED_OPEN = "Rejected. The problem stays open until someone writes what was done."

    /**
     * X18 (#460 review): what the approver reads after a rejection, from the problem's state the server answers
     * (`exception_state`, also on a repeat that keeps the first answer); from an older server, by the cause sent; null:
     * plain "Rejected.".
     */
    fun rejectedSaid(state: String?, cause: String?): String? = when (state) {
        ExceptionState.CLOSED.server -> REJECTED_CLOSED
        ExceptionState.UNDER_REVIEW.server -> REJECTED_OPEN
        null, "" -> cause?.let(::rejectedWith)
        else -> null
    }

    /** X17: whether [cause] needs what was done before it closes. */
    fun followUp(page: ExceptionPage, cause: String?): Boolean = cause != null && cause in page.followUpCauses

    /** X17: Save (kept open) only for a cause someone must fix while nothing was written or tapped; else Done (nothing chosen: Done, inactive). */
    fun reviewFor(page: ExceptionPage, cause: String?, action: String, choice: String? = null): Review =
        if (followUp(page, cause) && blank(action) && choice(page, cause, choice) == null) Review.KEEP_OPEN else Review.CLOSE

    /**
     * #460 review: a note with nothing a person can see is no note, by the same rule as the server's
     * `exception_rules.visible`: only a letter, number, punctuation or symbol counts (Unicode L, N, P, S); spaces,
     * zero-width, format, control and private-use characters, and combining marks alone do not.
     */
    fun blank(action: String): Boolean {
        var i = 0
        while (i < action.length) {
            val cp = action.codePointAt(i)
            if (Character.getType(cp) !in UNSEEN) return false
            i += Character.charCount(cp)
        }
        return true
    }

    private val UNSEEN = setOf(
        Character.UNASSIGNED, Character.CONTROL, Character.FORMAT, Character.PRIVATE_USE, Character.SURROGATE,
        Character.SPACE_SEPARATOR, Character.LINE_SEPARATOR, Character.PARAGRAPH_SEPARATOR,
        Character.NON_SPACING_MARK, Character.ENCLOSING_MARK, Character.COMBINING_SPACING_MARK,
    ).map(Byte::toInt).toSet()

    /** X19: the tap choices of what was done for [cause]; none for a cause without follow-up. */
    fun choices(page: ExceptionPage, cause: String?): List<String> = if (followUp(page, cause)) page.actionChoices[cause].orEmpty() else emptyList()

    /** X19: [choice] when it is one of [cause]'s, else null (never sent). */
    fun choice(page: ExceptionPage, cause: String?, choice: String?): String? = choice?.takeIf { it in choices(page, cause) }

    /** X1: the list row's one sentence. */
    fun title(x: AttendanceException): String = when (x.kind) {
        ExceptionKind.REJECTION -> "${x.person ?: "A worker"}'s day was rejected" + (x.attendanceDate?.let { ", ${Format.date(it)}" } ?: "")
        ExceptionKind.SUPERVISOR -> "${x.supervisor ?: "The supervisor"} marked ${x.handMarks} of ${x.teamMarks} workers by hand"
        ExceptionKind.DAY_CANCELLED -> "${x.person ?: "A worker"}'s approved day was cancelled" + (x.attendanceDate?.let { ", ${Format.date(it)}" } ?: "")
        ExceptionKind.NO_LOCATION -> "${x.person ?: "Someone"} checked in without a location on ${days(x.noLocationDays ?: 0)}"
    }

    /** X1: the second line: the site, and how long it has been open. */
    fun rowLine(x: AttendanceException): String = listOfNotNull(x.site, openFor(x)?.lowercase()).joinToString(" - ")

    /**
     * X2 (P316): what was done, as the fingerprint question says it: the tapped choice and the typed note (made safe and
     * cut as an approval's remark, [Approvals.shownRemark]), or null when there is neither.
     */
    fun doneSaid(choice: String?, typed: String?): String? =
        listOfNotNull(choice?.takeIf(String::isNotBlank), typed?.let(Approvals::shownRemark)?.takeIf(String::isNotEmpty)).takeIf { it.isNotEmpty() }?.joinToString("; ")

    /** X2: someone else answered it first (read again after `changed`). */
    fun answeredBy(x: AttendanceException): String =
        "Already answered by ${x.reviewedBy ?: "someone else"}" + (x.reviewedAt?.let { " at ${Attendance.clock(it)}" } ?: "") + "."
    const val ACTION_TOO_LONG = "What was done can be at most 2,000 characters."

    private fun Map<String, Any?>.text(key: String): String? = when (val v = this[key]) {
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> null
    }

    /** A field that must be text or absent: anything else (a number, a list) is a damaged answer. */
    private class Damaged : Exception()

    private fun Map<String, Any?>.maybe(key: String): String? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> throw Damaged()
    }

    /** A whole number as the list (a number) or the detail (its text) carries it; null when absent; damaged otherwise. */
    private fun Map<String, Any?>.count(key: String): Int? = when (val v = this[key]) {
        null -> null
        else -> HrRead.decimal(v)?.takeIf { it.signum() >= 0 && it.stripTrailingZeros().scale() <= 0 && it <= INT_MAX }?.toInt() ?: throw Damaged()
    }

    private fun Map<String, Any?>.decimal(key: String): BigDecimal? = this[key]?.let { HrRead.decimal(it) ?: throw Damaged() }

    /** A yes or no; [strict]: it must be there. Frappe's check fields come as 0 or 1. */
    private fun Map<String, Any?>.yes(key: String, strict: Boolean = false): Boolean = when (this[key]) {
        true, 1, "true", "1" -> true
        false, 0, "false", "0" -> false
        null -> if (strict) throw Damaged() else false
        else -> throw Damaged()
    }

    /** X14: `<field>_name` with `<field>_role_word`, each text or absent. */
    private fun Map<String, Any?>.person(field: String): String? = Format.person(maybe("${field}_name"), maybe("${field}_role_word"))

    private fun Map<String, Any?>.date(key: String): LocalDate? = maybe(key)?.let { Attendance.day(it) ?: Attendance.time(it)?.toLocalDate() ?: throw Damaged() }

    private fun Map<String, Any?>.moment(key: String): LocalDateTime? = maybe(key)?.let { Attendance.time(it) ?: throw Damaged() }

    private fun plain(value: Any?): Map<String, Any?>? = (value as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value }

    /** X1 to X3: one exception; null when it cannot be read. */
    fun exception(value: Any?): AttendanceException? {
        val row = plain(value) ?: return null
        return try {
            val kind = ExceptionKind.of(row.text("kind")) ?: return null
            val item = AttendanceException(
                name = row.text("name") ?: return null,
                kind = kind,
                state = ExceptionState.of(row.text("state")) ?: return null,
                openedAt = row.moment("opened_at") ?: return null,
                site = row.text("site") ?: return null,
                employee = row.maybe("employee"),
                employeeName = row.maybe("employee_name"),
                attendanceDate = row.date("attendance_date"),
                entry = row.maybe("entry"),
                faceCapture = row.maybe("face_capture"),
                rejectedAt = row.moment("rejected_at"),
                rejectionRemarks = row.maybe("rejection_remarks"),
                windowFrom = row.date("window_from"),
                windowTo = row.date("window_to"),
                handMarks = row.count("hand_marks"),
                teamMarks = row.count("team_marks"),
                handMarkPercent = row.decimal("hand_mark_percent"),
                noLocationDays = row.count("no_location_check_ins"),
                cause = row.maybe("cause"),
                actionTaken = row.maybe("action_taken"),
                attendanceRecord = row.maybe("attendance_record"),
                correctionReason = row.maybe("correction_reason"),
                reviewedAt = row.moment("reviewed_at"),
                revision = row.count("revision") ?: return null,
                canReview = row.yes("can_review", strict = true),
                daysOpen = row.count("days_open"),
                capturedBy = row.person("captured_by"),
                rejectedBy = row.person("rejected_by"),
                supervisor = row.person("supervisor"),
                reviewedBy = row.person("reviewed_by"),
                actionChoice = row.maybe("action_choice"),
            )
            // X2: each kind carries its own fields.
            val whole = when (kind) {
                ExceptionKind.REJECTION -> item.entry != null || item.faceCapture != null
                ExceptionKind.SUPERVISOR -> item.windowFrom != null && item.windowTo != null && item.handMarks != null && item.teamMarks != null && item.handMarkPercent != null
                ExceptionKind.DAY_CANCELLED -> item.attendanceDate != null
                ExceptionKind.NO_LOCATION -> item.windowFrom != null && item.windowTo != null && item.noLocationDays != null
            }
            item.takeIf { whole }
        } catch (e: Damaged) {
            null
        }
    }

    /** X1: `attendance_exceptions`' list in the server's order (oldest first; Closed newest first); null when the list or any row cannot be read. */
    fun list(value: Any?): List<AttendanceException>? = (value as? List<*>)?.map { exception(it) ?: return null }

    /** X6: `attendance_exception_detail`'s answer; null when it cannot be read. */
    fun page(answer: Map<String, Any?>): ExceptionPage? {
        val exception = exception(answer) ?: return null
        val causes = (answer["causes"] as? List<*>)?.map { (it as? String)?.trim()?.takeIf(String::isNotEmpty) ?: return null } ?: return null
        return try {
            val entry = answer["entry_details"]?.let { plain(it) ?: return null }
            val capture = answer["capture_details"]?.let { plain(it) ?: return null }
            val lines = entry?.let(::entryLines) ?: capture?.let(::captureLines) ?: emptyList()
            val details = lines.map { it.first }
            val warnings = lines.filter { it.second }.map { it.first }
            // X17: absent on an older server: every cause needs what was done; damaged: unreadable.
            val followUp = answer["follow_up_causes"]?.let { v -> (v as? List<*>)?.map { (it as? String)?.trim() ?: return null } ?: return null } ?: causes
            // X19: absent: no choices; damaged: unreadable.
            val choices = answer["action_choices"]?.let { v ->
                (plain(v) ?: return null).mapValues { (_, list) -> (list as? List<*>)?.map { (it as? String)?.trim()?.takeIf(String::isNotEmpty) ?: return null } ?: return null }
            } ?: emptyMap()
            ExceptionPage(exception, causes, details, (entry ?: capture)?.yes("has_photo") == true, answer.yes("can_record_day"), followUp, choices, warnings)
        } catch (e: Damaged) {
            null
        }
    }

    /**
     * X6: the rejected entry as it is now, in words; nothing the person cannot read (no user IDs, no places as numbers).
     * Each line with whether its server field flags something wrong (P316: shown first, [ExceptionPage.warnings]).
     */
    private fun entryLines(d: Map<String, Any?>): List<Pair<String, Boolean>> = listOfNotNull(
        d.maybe("attendance_status")?.let { "Marked: ${it.lowercase()}" to false },
        d.maybe("shift")?.let { "Shift: $it" to false },
        d.moment("check_in_time")?.let { "In: ${Attendance.clock(it)}" to false },
        d.moment("captured_at")?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" to false },
        ("Recorded without a location" to true).takeIf { d.yes("location_missing") },
        ("Recorded without signal, sent later" to true).takeIf { d.yes("captured_offline") },
        ("The face was not yet confirmed" to true).takeIf { d.yes("face_registration_unconfirmed") },
        d.maybe("remarks")?.let { "Remarks: $it" to false },
        d.maybe("review_remarks")?.let { "Reason for rejecting: $it" to true },
        (if (d.yes("verification_flagged")) "The engineer flagged it" + (d.maybe("verification_remarks")?.let { ": $it" } ?: "") to true else null),
    )

    /** X6: a rejected face capture, in words, each line with whether it flags something wrong. */
    private fun captureLines(d: Map<String, Any?>): List<Pair<String, Boolean>> = listOfNotNull(
        d.maybe("shift")?.let { "Shift: $it" to false },
        d.moment("captured_at")?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" to false },
        ("Recorded without signal, sent later" to true).takeIf { d.yes("captured_offline") },
        d.maybe("note")?.let { "Note: $it" to false },
        d.maybe("remarks")?.let { "Remarks: $it" to false },
        d.maybe("reason")?.let { "Reason: $it" to true },
    )

    private fun span(from: LocalDate?, to: LocalDate?) = "between ${from?.let(Format::date)} and ${to?.let(Format::date)}"

    /** X4: what the exception is about, in one sentence. */
    fun summary(x: AttendanceException): String = when (x.kind) {
        ExceptionKind.REJECTION -> "${x.person ?: "A worker"}: the day " + (x.attendanceDate?.let { "of ${Format.date(it)} " } ?: "") + "was rejected" +
            (x.rejectedAt?.let { " on ${Format.date(it.toLocalDate())}" } ?: "") + (x.rejectedBy?.let { " by $it" } ?: "") + "."
        ExceptionKind.SUPERVISOR -> "${x.supervisor ?: "The supervisor"} marked ${x.handMarks} of ${x.teamMarks} workers by hand (${x.handMarkPercent?.stripTrailingZeros()?.toPlainString()} %) ${span(x.windowFrom, x.windowTo)}."
        ExceptionKind.DAY_CANCELLED -> "${x.person ?: "A worker"}: the approved day " + (x.attendanceDate?.let { "of ${Format.date(it)} " } ?: "") + "was cancelled" +
            (x.reviewedAt?.let { " on ${Format.date(it.toLocalDate())}" } ?: "") + (x.reviewedBy?.let { " by $it" } ?: "") + "."
        ExceptionKind.NO_LOCATION -> "${x.person ?: "Someone"} checked in or out without a location on ${days(x.noLocationDays ?: 0)} ${span(x.windowFrom, x.windowTo)}."
    }

    /** X14: who marked the day and who reviewed it last, in words. */
    fun people(x: AttendanceException): List<String> = listOfNotNull(
        x.capturedBy?.let { "Marked by $it." },
        // X20: a cancelled day's summary says who cancelled it and when; nobody reviewed it.
        if (x.kind == ExceptionKind.DAY_CANCELLED) null
        else x.reviewedAt?.let { "Last reviewed ${Format.date(it.toLocalDate())}" + (x.reviewedBy?.let { by -> " by $by" } ?: "") + "." }
            ?: x.reviewedBy?.let { "Last reviewed by $it." },
    )

    private fun days(n: Int) = if (n == 1) "1 day" else "$n days"

    /** X5: how long it has been open; null when closed or not said. */
    fun openFor(x: AttendanceException): String? = when {
        x.state == ExceptionState.CLOSED -> null
        x.daysOpen == null -> null
        x.daysOpen == 0 -> "Opened today"
        else -> "Open ${days(x.daysOpen)}"
    }

    /** X7: the review part is offered only by the server's word, and never on a closed one. */
    fun mayReview(x: AttendanceException): Boolean = x.canReview && x.state != ExceptionState.CLOSED

    /** X9: characters as the server counts them (code points). */
    fun length(text: String): Int = text.codePointCount(0, text.length)

    /** X9: what the field keeps of what was typed: one character over the most, so the rule is said; never half an emoji. */
    fun limit(typed: String, most: Int = ACTION_MAX): String =
        if (length(typed) <= most + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, most + 1))

    /** X8, X9: why this review cannot go, or null. */
    fun problem(page: ExceptionPage, review: Review, cause: String?, action: String, choice: String? = null): String? = when {
        !mayReview(page.exception) -> "You cannot review this one."
        cause != null && cause !in page.causes -> refusal("cause_unknown")
        length(action.trim()) > ACTION_MAX -> ACTION_TOO_LONG
        review == Review.CLOSE && cause == null -> CAUSE_NEEDED
        review == Review.CLOSE && blank(action) && followUp(page, cause) && choice(page, cause, choice) == null -> ACTION_NEEDED
        else -> null
    }

    /** X8: the fields of one review, or null when it may not be sent. What was done is always sent: emptied, it is cleared. */
    fun args(page: ExceptionPage, review: Review, cause: String?, action: String, requestId: String, choice: String? = null): Map<String, String?>? {
        if (problem(page, review, cause, action, choice) != null) return null
        return buildMap {
            put("name", page.exception.name)
            put("state", review.state.server)
            if (cause != null) put("cause", cause)
            put("action_taken", if (blank(action)) "" else action.trim())
            choice(page, cause, choice)?.let { put("action_choice", it) }
            put("revision", page.exception.revision.toString())
            put("request_id", requestId)
        }
    }

    /** X16: why the worked day cannot be sent with this [reason]; null when it may. */
    fun dayProblem(reason: String): String? = when {
        reason.isBlank() -> DAY_REASON_NEEDED
        length(reason.trim()) > DAY_REASON_MAX -> DAY_REASON_TOO_LONG
        else -> null
    }

    /** X16: the fields of `attendance_exception_record_day`, or null when it may not be sent. */
    fun dayArgs(page: ExceptionPage, status: String, reason: String, requestId: String): Map<String, String?>? {
        if (!page.canRecordDay || DAY_STATUSES.none { it.first == status } || dayProblem(reason) != null) return null
        return mapOf("name" to page.exception.name, "status" to status, "reason" to reason.trim(), "revision" to page.exception.revision.toString(), "request_id" to requestId)
    }

    /** X16: a refusal of `attendance_exception_record_day` in words (its `not_allowed` is not a review's). */
    fun dayRefusal(code: String?): String? = when (code) {
        // P24: also when HR cancelled the day meanwhile, so the server's own sentence, which fits both.
        "not_allowed" -> null
        "payroll_done" -> HrWrites.PAYROLL_DONE // #460 review: HR's own sentence for a paid day
        else -> refusal(code)
    }

    /** X16: one request ID per exception, revision, status and reason. */
    fun dayKey(x: AttendanceException, status: String, reason: String): String = listOf("day", x.name, x.revision.toString(), status, reason.trim()).joinToString("\n")

    /** X13: one request ID per exception, revision, state, cause and text. */
    fun idKey(x: AttendanceException, review: Review, cause: String?, action: String, choice: String? = null): String =
        listOf(x.name, x.revision.toString(), review.state.server, cause.orEmpty(), action.trim(), choice.orEmpty()).joinToString("\n")

    /** X10: the list's arguments; a filter not chosen is not sent. */
    fun filters(state: ExceptionState?, kind: ExceptionKind?, site: String?, cancelledDays: Boolean = false): Map<String, String?> =
        listOfNotNull(state?.let { "state" to it.server }, kind?.let { "kind" to it.server }, site?.let { "site" to it }, if (cancelledDays) "cancelled_days" to "1" else null).toMap()

    /** P24: the kinds to choose from; a cancelled approved day is always closed, so it is offered only under Done, by a server that has it. */
    fun kinds(state: ExceptionState?, cancelledDays: Boolean): List<ExceptionKind> =
        ExceptionKind.entries.filter { it != ExceptionKind.DAY_CANCELLED || (cancelledDays && state == ExceptionState.CLOSED) }

    /** X12: the refusals after which what is on screen is out of date: it is read again. */
    fun stale(code: String?, method: String = REVIEW): Boolean =
        code in setOf("changed", "not_found", "exception_closed", "already_linked") || (method == RECORD_DAY && code == "not_allowed")

    /** X11: the plain sentence for a refusal's code. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed" -> "You cannot review this one. The project manager or HR reviews it, never the person it is about."
        "not_found" -> "This problem is no longer there."
        "changed" -> "This changed after you opened it. It has been read again."
        "exception_closed" -> "This problem is already done. It has been read again."
        "cause_needed" -> CAUSE_NEEDED
        "action_needed" -> ACTION_NEEDED
        "cause_unknown" -> "That answer is not on the list. Tap one of the four."
        "cause_not_for_approve" -> "A reason goes only with Reject. Nothing was changed."
        "action_choice_unknown" -> "That choice does not fit this answer. Tap one of the choices shown, or write what was done."
        "state_unknown", "kind_unknown" -> "This version of the app sent something that is not accepted. Nothing was changed. Update the app."
        "action_too_long" -> ACTION_TOO_LONG
        // X16 (R18) and the review's link: each in its own words.
        "record_day_off" -> "Recording the worked day on the phone is switched off by the admin."
        "already_linked" -> "An attendance record is already linked to this exception. It has been read again."
        "status_unknown" -> "Choose Present or Half day."
        "correction_reason_needed" -> DAY_REASON_NEEDED
        "correction_reason_too_long" -> DAY_REASON_TOO_LONG
        "attendance_not_found" -> "That attendance record does not exist."
        "attendance_cancelled" -> "That attendance record is cancelled."
        "attendance_mismatch" -> "That attendance record is for another person or another day."
        "correction_not_for_kind" -> "A worked day is recorded only for a rejected day."
        // NP-13: whether a review needs the key phone or the day's check-in is not known; if the server says so, the
        // same sentences as the other signed decisions (Away-day incidents).
        "phone_only", "no_check_in", "away_today", "key_suspended" -> Presence.refusal(code)
        else -> Requests.sentence(code)
    }
}
