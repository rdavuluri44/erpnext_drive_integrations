package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime

/*
 * Attendance exceptions (AD3; the owner's API.md "Attendance exceptions", P156, P159): a rejected day, a supervisor who marked
 * many workers by hand, or a person who checked in without a location. The admin and the HR Head see all, a project
 * manager and an HR Exec their sites' ones (`attendance_exceptions`, GET); one opens with `attendance_exception_detail`
 * (GET) and is reviewed with `attendance_exception_review` (POST, signed on the phone): a cause, what was done, kept
 * open ("Under review") or closed for good. Who may review is the server's `can_review` only. Linking HR's attendance
 * record stays on a computer (plan NP-12). Nothing here is kept on the phone.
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
 */

enum class ExceptionKind(val server: String, val word: String) {
    REJECTION("Rejection", "Day rejected"),
    SUPERVISOR("Supervisor review", "Supervisor review"),
    NO_LOCATION("No-location review", "No location"),
    ;

    companion object {
        fun of(text: String?): ExceptionKind? = entries.firstOrNull { it.server == text }
    }
}

enum class ExceptionState(val server: String, val word: String, val tone: Tone) {
    OPEN("Open", "Open", Tone.CARE),
    UNDER_REVIEW("Under review", "Being reviewed", Tone.WAITING),
    CLOSED("Closed", "Closed", Tone.GOOD),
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
) {
    /** Who it is about, in words: the name, else the Employee ID; never a user ID or mail address. */
    val person: String? get() = employeeName ?: employee
}

/** One exception as `attendance_exception_detail` answers it: the causes to choose from and what the record says now, in words. */
data class ExceptionPage(val exception: AttendanceException, val causes: List<String>, val details: List<String>, val hasPhoto: Boolean)

enum class Review(val state: ExceptionState, val button: String, val done: String) {
    KEEP_OPEN(ExceptionState.UNDER_REVIEW, "Save, keep open", "Saved. It stays open for review."),
    CLOSE(ExceptionState.CLOSED, "Close it", "Closed."),
}

object Exceptions {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val LIST = API + "attendance_exceptions"
    const val DETAIL = API + "attendance_exception_detail"
    const val REVIEW = API + "attendance_exception_review"
    const val ACTION_MAX = 2000
    private val INT_MAX = BigDecimal(Int.MAX_VALUE)

    /** The plan's line for linking HR's record, which stays on a computer (NP-12). */
    const val LINK_ON_COMPUTER = "HR records the worked day on a computer; it is linked there."
    const val CLOSE_FINAL = "A closed exception cannot be opened again."
    const val CAUSE_NEEDED = "Choose a cause before closing."
    const val ACTION_NEEDED = "Write what was done before closing."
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
            )
            // X2: each kind carries its own fields.
            val whole = when (kind) {
                ExceptionKind.REJECTION -> item.entry != null || item.faceCapture != null
                ExceptionKind.SUPERVISOR -> item.windowFrom != null && item.windowTo != null && item.handMarks != null && item.teamMarks != null && item.handMarkPercent != null
                ExceptionKind.NO_LOCATION -> item.windowFrom != null && item.windowTo != null && item.noLocationDays != null
            }
            item.takeIf { whole }
        } catch (e: Damaged) {
            null
        }
    }

    /** X1: `attendance_exceptions`' list in the server's order (oldest first); null when the list or any row cannot be read. */
    fun list(value: Any?): List<AttendanceException>? = (value as? List<*>)?.map { exception(it) ?: return null }

    /** X6: `attendance_exception_detail`'s answer; null when it cannot be read. */
    fun page(answer: Map<String, Any?>): ExceptionPage? {
        val exception = exception(answer) ?: return null
        val causes = (answer["causes"] as? List<*>)?.map { (it as? String)?.trim()?.takeIf(String::isNotEmpty) ?: return null } ?: return null
        return try {
            val entry = answer["entry_details"]?.let { plain(it) ?: return null }
            val capture = answer["capture_details"]?.let { plain(it) ?: return null }
            val details = entry?.let(::entryLines) ?: capture?.let(::captureLines) ?: emptyList()
            ExceptionPage(exception, causes, details, (entry ?: capture)?.yes("has_photo") == true)
        } catch (e: Damaged) {
            null
        }
    }

    /** X6: the rejected entry as it is now, in words; nothing the person cannot read (no user IDs, no places as numbers). */
    private fun entryLines(d: Map<String, Any?>): List<String> = listOfNotNull(
        d.maybe("attendance_status")?.let { "Marked: ${it.lowercase()}" },
        d.maybe("shift")?.let { "Shift: $it" },
        d.moment("check_in_time")?.let { "In: ${Attendance.clock(it)}" },
        d.moment("captured_at")?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" },
        "Recorded without a location".takeIf { d.yes("location_missing") },
        "Recorded without signal, sent later".takeIf { d.yes("captured_offline") },
        "The face was not yet confirmed".takeIf { d.yes("face_registration_unconfirmed") },
        d.maybe("remarks")?.let { "Remarks: $it" },
        d.maybe("review_remarks")?.let { "Reason for rejecting: $it" },
        (if (d.yes("verification_flagged")) "The engineer flagged it" + (d.maybe("verification_remarks")?.let { ": $it" } ?: "") else null),
    )

    /** X6: a rejected face capture, in words. */
    private fun captureLines(d: Map<String, Any?>): List<String> = listOfNotNull(
        d.maybe("shift")?.let { "Shift: $it" },
        d.moment("captured_at")?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" },
        "Recorded without signal, sent later".takeIf { d.yes("captured_offline") },
        d.maybe("note")?.let { "Note: $it" },
        d.maybe("remarks")?.let { "Remarks: $it" },
        d.maybe("reason")?.let { "Reason: $it" },
    )

    private fun span(from: LocalDate?, to: LocalDate?) = "between ${from?.let(Format::date)} and ${to?.let(Format::date)}"

    /** X4: what the exception is about, in one sentence. */
    fun summary(x: AttendanceException): String = when (x.kind) {
        ExceptionKind.REJECTION -> "${x.person ?: "A worker"}: the day " + (x.attendanceDate?.let { "of ${Format.date(it)} " } ?: "") + "was rejected" +
            (x.rejectedAt?.let { " on ${Format.date(it.toLocalDate())}" } ?: "") + (x.rejectedBy?.let { " by $it" } ?: "") + "."
        ExceptionKind.SUPERVISOR -> "${x.supervisor ?: "The supervisor"} marked ${x.handMarks} of ${x.teamMarks} workers by hand (${x.handMarkPercent?.stripTrailingZeros()?.toPlainString()} %) ${span(x.windowFrom, x.windowTo)}."
        ExceptionKind.NO_LOCATION -> "${x.person ?: "Someone"} checked in or out without a location on ${days(x.noLocationDays ?: 0)} ${span(x.windowFrom, x.windowTo)}."
    }

    /** X14: who marked the day and who reviewed it last, in words. */
    fun people(x: AttendanceException): List<String> = listOfNotNull(
        x.capturedBy?.let { "Marked by $it." },
        x.reviewedAt?.let { "Last reviewed ${Format.date(it.toLocalDate())}" + (x.reviewedBy?.let { by -> " by $by" } ?: "") + "." }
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
    fun limit(typed: String): String =
        if (length(typed) <= ACTION_MAX + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, ACTION_MAX + 1))

    /** X8, X9: why this review cannot go, or null. */
    fun problem(page: ExceptionPage, review: Review, cause: String?, action: String): String? = when {
        !mayReview(page.exception) -> "You cannot review this one."
        cause != null && cause !in page.causes -> refusal("cause_unknown")
        length(action.trim()) > ACTION_MAX -> ACTION_TOO_LONG
        review == Review.CLOSE && cause == null -> CAUSE_NEEDED
        review == Review.CLOSE && action.isBlank() -> ACTION_NEEDED
        else -> null
    }

    /** X8: the fields of one review, or null when it may not be sent. What was done is always sent: emptied, it is cleared. */
    fun args(page: ExceptionPage, review: Review, cause: String?, action: String, requestId: String): Map<String, String?>? {
        if (problem(page, review, cause, action) != null) return null
        return buildMap {
            put("name", page.exception.name)
            put("state", review.state.server)
            if (cause != null) put("cause", cause)
            put("action_taken", action.trim())
            put("revision", page.exception.revision.toString())
            put("request_id", requestId)
        }
    }

    /** X13: one request ID per exception, revision, state, cause and text. */
    fun idKey(x: AttendanceException, review: Review, cause: String?, action: String): String =
        listOf(x.name, x.revision.toString(), review.state.server, cause.orEmpty(), action.trim()).joinToString("\n")

    /** X10: the list's arguments; a filter not chosen is not sent. */
    fun filters(state: ExceptionState?, kind: ExceptionKind?, site: String?): Map<String, String?> =
        listOfNotNull(state?.let { "state" to it.server }, kind?.let { "kind" to it.server }, site?.let { "site" to it }).toMap()

    /** X12: the refusals after which what is on screen is out of date: it is read again. */
    fun stale(code: String?): Boolean = code in setOf("changed", "not_found", "exception_closed")

    /** X11: the plain sentence for a refusal's code. */
    fun refusal(code: String?): String? = when (code) {
        "not_allowed" -> "You cannot review this one. The project manager or HR reviews it, never the person it is about."
        "not_found" -> "This exception is no longer there."
        "changed" -> "This changed after you opened it. It has been read again."
        "exception_closed" -> "This exception is already closed. It has been read again."
        "cause_needed" -> CAUSE_NEEDED
        "action_needed" -> ACTION_NEEDED
        "cause_unknown" -> "That cause is not on the list. Choose one of the causes shown."
        "state_unknown", "kind_unknown" -> "This version of the app sent something that is not accepted. Nothing was changed. Update the app."
        "action_too_long" -> ACTION_TOO_LONG
        "correction_reason_needed", "correction_reason_too_long", "attendance_not_found", "attendance_cancelled", "attendance_mismatch", "correction_not_for_kind" ->
            LINK_ON_COMPUTER
        // NP-13: whether a review needs the key phone or the day's check-in is not known; if the server says so, the
        // same sentences as the other signed decisions (Away-day incidents).
        "phone_only", "no_check_in", "away_today", "key_suspended" -> Presence.refusal(code)
        else -> Requests.sentence(code)
    }
}
