package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime

/*
 * The face queue for the site's project manager (piece 2b, "Faces to check"; API.md "Face attendance",
 * `face_queue_pending`, `face_queue_resolve`, `face_queue_reject`, the owner's main 651a246e). A team photo sent without
 * choosing the worker waits here when the server's face match was not sure. The project manager approves the worker
 * the server suggests (never another worker by name) or rejects the photo with a reason; a rejection opens an
 * attendance exception and the supervisor marks the worker again. Both decisions go only online (Outbox C21, C22), on
 * the key phone (`presence.guard('verify')`), one fingerprint and one request ID each. Since S10 (P217, O10, O11) the
 * photo is streamed by `face_queue_photo` to the project manager, shown in memory only, and must be opened before an
 * approval (Q9 to Q11); an older server's row keeps "Open the photo on the web" (Q7). Plain rules, free of Android.
 *
 * Path table (one test per row in FaceQueueTest, named by its number):
 *
 * | #   | Way in                                              | Result                                                      |
 * |-----|-----------------------------------------------------|-------------------------------------------------------------|
 * | Q1  | `face_queue_pending(site)` rows, for each site of   | name, state, shift, day, taken by (name only), when, without|
 * |     | `bootstrap` `sites[]` with `approver`               | signal, accuracy, note, suggestion and `can_approve` read;  |
 * |     |                                                     | `site` always sent (the server needs it)                    |
 * | Q2  | a row without `name` or `state`, a time or day that | the whole list unreadable (null): never a part of it        |
 * |     | is not one, a yes/no that is neither, an accuracy   |                                                             |
 * |     | that is no number, no list                          |                                                             |
 * | Q3  | approve                                             | only with `can_approve` and a suggestion, on a waiting      |
 * |     |                                                     | photo, never one the person took: `name`, `employee` (the   |
 * |     |                                                     | suggestion), `request_id`, `version` (the row's `version`,  |
 * |     |                                                     | else `revision` or `modified`); otherwise nothing is sent   |
 * | Q4  | reject                                              | a waiting photo, never one the person took, a reason of 1 to|
 * |     |                                                     | 500 characters: `name`, `reason`, `request_id`, `version`   |
 * | Q5  | what the page says                                  | taken by and when, the shift, "Taken without signal", the   |
 * |     |                                                     | place's accuracy in words, the face match or "No face match"|
 * | Q6  | refusals                                            | every code of the calls its sentence; the key phone's guard |
 * |     |                                                     | as Presence; an unknown code: the server's readable words   |
 * | Q8  | the admin's `face_approve_on_phone` (B69)           | no (default): no approve button, [APPROVE_OFF], Reject;     |
 * |     |                                                     | yes: the button where Q3 allows it, under "The photo is not |
 * |     |                                                     | shown in the app. Check it on a computer before you approve"|
 * |     |                                                     | yes, a face match but `can_approve` false: "Another approver|
 * |     |                                                     | decides this one." and Reject                               |
 * |     |                                                     | the server's `approve_off` (403, the switch went off): its  |
 * |     |                                                     | sentence, never sent again, the settings read again         |
 * | Q7  | the photo, an older server (rows with `photo`, no   | never fetched, never on the phone: "Open the photo on the   |
 * |     | `has_photo`)                                        | web" where the row has one; approving as Q8                 |
 * | Q9  | S10 (P217, rows with `has_photo`): "See photo"      | only with the switch on, a waiting photo the person did not |
 * |     |                                                     | take and that has one; `face_queue_photo` (GET, `name`), the|
 * |     |                                                     | picture in memory only (never a file, never an alert), gone |
 * |     |                                                     | when the page goes (back, lock, sign-out)                   |
 * | Q10 | approve before the photo was opened on this page    | the button is not enabled: [PHOTO_FIRST]; the server's      |
 * |     |                                                     | `photo_not_seen` says the same                              |
 * | Q11 | the photo refused or not there                      | `limit_reached` or 429: [PHOTO_LIMIT]; `no_photo`: [NO_PHOTO]|
 * |     |                                                     | (and no approving); any other: its sentence or [PHOTO_FAILED]|
 */

/**
 * One photo waiting in the queue (`face_queue_pending`). [capturedBy] is a user ID: only compared, never shown.
 * [capturedByName]: who took it as shown, "Sam (Supervisor)" (S4, [Format.person]), or null.
 */
data class QueuedCapture(
    val name: String,
    val state: String,
    val site: String?,
    val shift: String?,
    val attendanceDate: LocalDate?,
    val capturedBy: String?,
    val capturedByName: String?,
    val capturedAt: LocalDateTime?,
    val capturedOffline: Boolean,
    val accuracyM: Double?,
    val hasPhoto: Boolean,
    val suggested: String?,
    val suggestedName: String?,
    val canApprove: Boolean,
    val note: String?,
    /** S10 (SD11): the row's `version` (S10 sends it), else its `revision` or `modified`, as read; sent back as `version` so a late resend is compared. */
    val version: String? = null,
    /** Q9 (S10, P217): the server sent `has_photo`, so the photo is opened with `face_queue_photo` and must be before approving. */
    val photoStreamed: Boolean = false,
)

/**
 * A yes/no as the server sends it (`true`/`false`, 1/0, or those words); missing is no, so nothing is offered on a
 * guess; anything else is damaged (null), and the list that holds it is unreadable (Q2, FaceRegistration R16).
 */
internal fun yesNo(value: Any?): Boolean? = when (value) {
    null, false, "false", "0" -> false
    true, "true", "1" -> true
    is Number -> when (value.toDouble()) { 1.0 -> true; 0.0 -> false; else -> null }
    else -> null
}

object FaceQueue {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val PENDING = API + "face_queue_pending"
    const val RESOLVE = API + "face_queue_resolve"
    const val REJECT = API + "face_queue_reject"

    /** Q9: the waiting photo itself (GET), streamed to the site's project manager on the key phone. */
    const val PHOTO = API + "face_queue_photo"

    /** The state of a photo that still waits for a decision. */
    const val WAITING = "Needs review"
    const val REASON_MAX = 500

    /**
     * Q8: "Yes, it is <name>" on the phone only with the admin's `face_approve_on_phone` (B69, default no; the MD, 9 Dec).
     * Off: [APPROVE_OFF] and Reject only. On: the button, only where the server allows it ([resolveArgs]); while the
     * photo cannot be shown here (NP-9) [CHECK_PHOTO_FIRST] stands above it.
     */
    fun approveShown(capture: QueuedCapture, me: String?, onPhone: Boolean): Boolean = onPhone && resolveArgs(capture, me, "") != null

    const val CHECK_PHOTO_FIRST = "The photo is not shown in the app. Check it on a computer before you approve."

    /** Q8: the switch on and a face match, but the server says this person may not approve it (`can_approve` false). */
    const val ANOTHER_DECIDES = "Another approver decides this one."

    /** Q8: [ANOTHER_DECIDES] is said for this photo. */
    fun anotherDecides(capture: QueuedCapture, onPhone: Boolean): Boolean = onPhone && capture.suggested != null && !capture.canApprove
    /** Q8: the server refused an approval because the switch is off (`approve_off`, 403). */
    const val APPROVE_OFF_CODE = "approve_off"
    const val APPROVE_OFF = "Approving faces on the phone is switched off. You can still reject, or approve on the computer if allowed."


    const val OPEN_ON_WEB = "Open the photo on the web"
    const val NO_MATCH = "No face match. You can only reject this photo."
    const val REJECTED = "Rejected. The supervisor is asked to mark the worker again, and HR is told."
    const val OWN = "You took this photo, so another approver decides it."

    /**
     * Q1: `bootstrap` `sites[]` (plain values): the sites where the person is the project manager (`approver`), each
     * name with its label; null when the list or a row cannot be read. Only these are asked (the server needs the site).
     */
    fun approverSites(sites: Any?): Map<String, String>? = (sites as? List<*>)?.mapNotNull { item ->
        val r = item as? Map<*, *> ?: return null
        val name = r.text("name") ?: return null
        if (r["approver"] == true) name to (r.text("label") ?: name) else null
    }?.toMap()

    /** Q1: the reading's arguments. */
    fun pendingArgs(site: String): Map<String, String?> = mapOf("site" to site)

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** Q1, Q2: the rows (plain values, the answer's list); null when any of it cannot be read. */
    fun captures(value: Any?): List<QueuedCapture>? = (value as? List<*>)?.map { item ->
        val r = item as? Map<*, *> ?: return null
        QueuedCapture(
            name = r.text("name") ?: return null,
            state = r.text("state") ?: return null,
            site = r.text("site"),
            shift = r.text("shift"),
            attendanceDate = r.text("attendance_date")?.let { Attendance.day(it) ?: return null },
            capturedBy = r.text("captured_by"),
            capturedByName = Format.person(r, "captured_by") { return null },
            capturedAt = r.text("captured_at")?.let { Attendance.time(it) ?: return null },
            capturedOffline = yesNo(r["captured_offline"]) ?: return null,
            accuracyM = r["accuracy_m"]?.let { v -> (v as? Number)?.toDouble()?.takeIf { it.isFinite() && it >= 0 } ?: return null },
            // Q9: S10 says `has_photo` (the photo is streamed); an older server sends the file's address (Q7).
            hasPhoto = if (r.containsKey("has_photo")) yesNo(r["has_photo"]) ?: return null else r.text("photo") != null,
            suggested = r.text("suggested_employee"),
            suggestedName = r.text("suggested_employee_name"),
            canApprove = yesNo(r["can_approve"]) ?: return null,
            note = r.text("note"),
            version = r.text("version") ?: (r["revision"] as? Number)?.toLong()?.toString() ?: r.text("revision") ?: r.text("modified"),
            photoStreamed = r.containsKey("has_photo"),
        )
    }

    /** Q3, Q4: the person may decide this photo at all: it waits, and they did not take it. */
    fun open(capture: QueuedCapture, me: String?): Boolean = capture.state == WAITING && me != null && capture.capturedBy != me

    /** Q3: `face_queue_resolve`'s arguments, or null when there is nothing the person may approve. */
    fun resolveArgs(capture: QueuedCapture, me: String?, requestId: String): Map<String, String?>? {
        val employee = capture.suggested?.takeIf { capture.canApprove && open(capture, me) } ?: return null
        return mapOf("name" to capture.name, "employee" to employee, "request_id" to requestId).withVersion(capture)
    }

    /** Q9: "See photo" is offered: the switch on, a streamed photo that is there, one the person may decide. */
    fun photoOffered(capture: QueuedCapture, me: String?, onPhone: Boolean): Boolean = onPhone && capture.photoStreamed && capture.hasPhoto && open(capture, me)

    /** Q9: `face_queue_photo`'s argument. */
    fun photoArgs(capture: QueuedCapture): Map<String, String?> = mapOf("name" to capture.name)

    /** Q10: the approve button may be pressed: an older server's row as before (Q8), an S10 row once its photo was opened here. */
    fun approveReady(capture: QueuedCapture, photoSeen: Boolean): Boolean = !capture.photoStreamed || (capture.hasPhoto && photoSeen)

    const val SEE_PHOTO = "See photo"
    const val PHOTO_FIRST = "Open the photo first, then approve."
    const val NO_PHOTO = "This photo is no longer kept, so it cannot be approved. You can only reject it."
    const val PHOTO_LIMIT = "You opened many photos in the last hour. Wait a while, then open it again."
    const val PHOTO_FAILED = "The photo could not be opened. Check the connection and try again."

    /** Q11: why the photo is not shown, from the refusal's [status] and [code] (null, null: no answer). */
    fun photoRefusal(status: Int?, code: String?): String = when {
        code == "limit_reached" || code == "rate_limited" || status == 429 -> PHOTO_LIMIT
        code == "no_photo" -> NO_PHOTO
        code == APPROVE_OFF_CODE || code == "not_allowed" || code in FaceRegistration.KEY_PHONE -> refusal(code, null)
        else -> PHOTO_FAILED
    }

    /** Q4: why a reason cannot go, or null. */
    fun reasonProblem(reason: String): String? = reason.trim().let {
        when {
            it.isEmpty() -> "Write why you reject it."
            it.codePointCount(0, it.length) > REASON_MAX -> "At most 500 characters."
            else -> null
        }
    }

    /** Q4: `face_queue_reject`'s arguments, or null when it may not go. */
    fun rejectArgs(capture: QueuedCapture, me: String?, reason: String, requestId: String): Map<String, String?>? {
        if (!open(capture, me) || reasonProblem(reason) != null) return null
        return mapOf("name" to capture.name, "reason" to reason.trim(), "request_id" to requestId).withVersion(capture)
    }

    /** S10 (SD11): the revision the person saw, when the server sent one; without it a late resend is `decision_too_old`. */
    private fun Map<String, String?>.withVersion(capture: QueuedCapture) = capture.version?.let { this + ("version" to it) } ?: this

    /** Q5: who took it and when, and the shift: "Taken by Sam Supervisor, 3 Dec 08:15. Shift: Morning." */
    fun taken(capture: QueuedCapture): String {
        val by = capture.capturedByName?.let { "Taken by $it" } ?: "Taken"
        val at = capture.capturedAt?.let { ", ${Format.dayTime(it)}" } ?: capture.attendanceDate?.let { ", ${Format.date(it)}" }.orEmpty()
        return "$by$at." + capture.shift?.let { " Shift: $it." }.orEmpty()
    }

    /** Q5: the place's accuracy in words, or null when none was sent. */
    fun placeWords(capture: QueuedCapture): String? = capture.accuracyM?.let { "Place measured to within about ${Math.round(it)} m." }

    /** Q5: the server's face match. */
    fun matchWords(capture: QueuedCapture): String = capture.suggested?.let { "Face match: ${capture.suggestedName ?: it}." } ?: NO_MATCH

    /** Q3: the approve button's words. */
    fun approveWords(capture: QueuedCapture): String = "Yes, it is ${capture.suggestedName ?: capture.suggested}"

    /** Q3: said once the approval was taken. */
    fun approved(capture: QueuedCapture): String = "Saved. ${capture.suggestedName ?: capture.suggested} is marked present for this shift."

    /** Q6: the sentence of a refused decision. */
    fun refusal(code: String?, server: String?): String = when (code) {
        APPROVE_OFF_CODE -> APPROVE_OFF
        "photo_not_seen" -> PHOTO_FIRST
        "limit_reached", "rate_limited" -> "Too many tries in the last hour. Wait a while, then try again."
        "no_suggestion" -> "No face match was found. Reject it, and the supervisor marks the worker again."
        "not_suggested" -> "Only the worker of the face match can be approved. Reject the photo instead."
        "not_allowed" -> "Only the project manager of this site decides this, and never for a photo they took."
        "already_marked" -> "Another supervisor already marked this worker for this shift. Reject the photo."
        "attendance_exists" -> "This worker's attendance for that day and shift is already saved. Nothing was changed."
        "no_team" -> "This worker has no approved team yet. Ask HR."
        "other_department", "not_your_team" -> "This worker is not in the team of the supervisor who took the photo. Reject the photo."
        "employee_inactive" -> "This worker is no longer active."
        "not_found" -> "This photo is no longer there. The list has been read again."
        "decided", "already_decided" -> "This photo was decided already. The list has been read again."
        "reason_needed" -> "Write why you reject it."
        "changed" -> FaceRegistration.CHANGED
        in FaceRegistration.KEY_PHONE -> Presence.refusal(code) ?: "Decide this on your key phone."
        else -> Requests.sentence(code) ?: readable(server) ?: "This was not accepted. The list has been read again."
    }
}
