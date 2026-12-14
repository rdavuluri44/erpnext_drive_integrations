package com.example.erp.core

/*
 * Every write, once (API.md "Request IDs and revisions", P157 at #218 1dd261c8; owner, 1 December 2026, "like how
 * Razorpay works"). Every write the app makes carries one request ID, under the key API.md's table names for its call
 * (`request_id`, `capture_id`, `attempt_id`, a pick under `<attempt_id>:pick`); the connection also sends the
 * tracking number as `X-Request-ID`, and every caller passes the same value as both, so the two never differ
 * (`request_id_mismatch`). The server carries a write out once per ID and answers a repeat with the first answer.
 * This file holds what the app does with the answers about the ID itself, and the two calls that tell what happened:
 * `request_status` (for the outbox, which has no screen yet) and `face_capture_states` (for the offline captures).
 *
 * Path table (one test per row in RequestsTest and SaverTest; the app's side, through the real connection, in
 * HttpTransportTest):
 *
 * | #   | What comes back                                           | What the app does                                            |
 * |-----|-----------------------------------------------------------|--------------------------------------------------------------|
 * | Q1  | an answer with `repeated: true`                           | the first answer: saved, and the trace says it was a repeat  |
 * | Q2  | `request_id_mismatch` (the ID was used for other content) | refused; the next try gets a new ID; a plain sentence        |
 * | Q3  | `request_id_needed` (a write without its ID)              | refused; "Update the app"                                    |
 * | Q4  | `attempt_id_needed` (a pick without its face check's ID)  | refused; take the face check again                           |
 * | Q5  | `request_id_used` (another person's or another call's ID) | refused; the next try gets a new ID                          |
 * | Q6  | `in_progress` (409)                                       | the same ID again in a moment                                |
 * | Q7  | `request_status`: `done`                                  | the first answer stands; nothing is sent again               |
 * | Q8  | `request_status`: `in_progress`                           | ask again in a moment; nothing is sent                       |
 * | Q9  | `request_status`: `not_received` (also another person's,  | send the same call again with the same ID, unchanged         |
 * |     | a refused one and a forgotten one)                         |                                                              |
 * | Q10 | an unsent item older than `keep_days`                     | never sent again (the server forgot its ID); shown as unsent |
 * | Q11 | a pick                                                    | its status is asked under `<attempt_id>:pick`                |
 * | Q12 | `face_capture_states` with 1 to 100 valid capture IDs     | one POST with `capture_ids` as a JSON list; 0, over 100 or a |
 * |     |                                                           | damaged ID: nothing is asked                                 |
 * | Q13 | `face_capture_states`' answer                             | each capture's state by its ID; an unreadable one: null      |
 * | Q14 | a `request_status` answer that cannot be read             | null: nothing is decided from it                             |
 */

/** `request_status`'s `state`. */
enum class RequestProgress(val wire: String) {
    DONE("done"), IN_PROGRESS("in_progress"), NOT_RECEIVED("not_received");

    companion object {
        fun of(wire: String?): RequestProgress? = entries.firstOrNull { it.wire == wire }
    }
}

/** What the outbox does with an unsent item after asking `request_status`. */
enum class NextStep { TAKE_THE_FIRST_ANSWER, ASK_AGAIN_LATER, SEND_AGAIN_UNCHANGED }

/** One `request_status` answer: whether the server has the ID, where the call stands, and how long IDs are kept. */
data class RequestStatus(val received: Boolean, val state: RequestProgress, val keepDays: Int) {
    /** Q7 to Q9. */
    val next: NextStep get() = when (state) {
        RequestProgress.DONE -> NextStep.TAKE_THE_FIRST_ANSWER
        RequestProgress.IN_PROGRESS -> NextStep.ASK_AGAIN_LATER
        RequestProgress.NOT_RECEIVED -> NextStep.SEND_AGAIN_UNCHANGED
    }
}

object Requests {
    const val STATUS = "erpnext_drive_integrations.custom_hr.api.request_status"
    const val CAPTURE_STATES = "erpnext_drive_integrations.custom_hr.face_api.face_capture_states"

    /** `face_capture_states` takes at most this many IDs (API.md). */
    const val MOST_CAPTURES = 100

    /** The server keeps IDs at least this long (`request_keep_days`, 90 to 365). */
    const val KEEP_DAYS = 90
    const val MOST_KEEP_DAYS = 365

    /** An ID the server takes: 16 to 80 of `A-Z a-z 0-9 _ -`. Plain steps, no regex (E20). */
    fun valid(id: String): Boolean = id.length in 16..80 && id.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '_' || it == '-' }

    /** Q11: a pick is kept under its attempt's ID with `:pick` (P157 re-review). */
    fun pickKey(attemptId: String): String = "$attemptId:pick"

    /** Q1: the server answered the first answer again. */
    fun repeated(fields: Map<String, String?>): Boolean = fields["repeated"] == "true"

    /** Q2, Q5: the ID is spent (other content, someone else's, another call): the next try is a new request. */
    fun newIdNeeded(code: String?): Boolean = code == "request_id_mismatch" || code == "request_id_used"

    /** Q2 to Q6: the plain sentence for a refusal about the request ID itself; null for any other code. */
    fun sentence(code: String?): String? = when (code) {
        "request_id_mismatch" -> "This was sent before with other details, so the company system did not take it. Nothing was changed. Start it again."
        "request_id_used" -> "The company system could not take this request. Nothing was changed. Start it again."
        "request_id_needed" -> "This copy of the app sent the request without its number, so the company system did not take it. Nothing was changed. Update the app."
        "request_id_invalid" -> "The company system could not read this request's number. Nothing was changed. Update the app."
        "attempt_id_needed" -> "The company system did not take this: it did not name the face check before it. Nothing was counted. Take the face check again."
        "in_progress" -> "This is still being carried out. Wait a moment and send it again: it is the same request, so it happens once."
        else -> null
    }

    /** `request_status`'s argument (a GET): the key the call is kept under (Q11 for a pick). */
    fun statusArgs(key: String): Map<String, String?> = mapOf("request_id" to key)

    /** Q7 to Q9, Q14: the answer as the connection hands it on (every field as text); null when it cannot be read. */
    fun status(reply: Reply): RequestStatus? {
        if (reply !is Reply.Answer || reply.status !in 200..299) return null
        val state = RequestProgress.of(reply.fields["state"]) ?: return null
        val received = when (reply.fields["received"]) {
            "true" -> true
            "false" -> false
            else -> return null
        }
        // Within the server's own range (`request_keep_days`, 90 to 365): a missing or damaged number is the lowest.
        val keep = reply.fields["keep_days"]?.toIntOrNull()?.takeIf { it >= KEEP_DAYS }?.coerceAtMost(MOST_KEEP_DAYS) ?: KEEP_DAYS
        return RequestStatus(received, state, keep)
    }

    /** Q10: an unsent item first sent at [sentAtMs] is past the server's memory of its ID at [nowMs]. */
    fun expired(sentAtMs: Long, nowMs: Long, keepDays: Int): Boolean = nowMs - sentAtMs >= keepDays * 86_400_000L

    /** Q12: `face_capture_states`' argument (a POST), or null when there is nothing (valid) to ask. */
    fun captureStatesArgs(ids: List<String>): Map<String, String?>? {
        if (ids.isEmpty() || ids.size > MOST_CAPTURES || !ids.all(::valid)) return null
        return mapOf("capture_ids" to ids.distinct().joinToString(",", "[", "]") { "\"" + it + "\"" })
    }

    /**
     * Q13: `captures[]` of `face_capture_states`, as plain values (a list of objects): each capture's `state` by its
     * `capture_id` (`unknown` for an ID that is unknown or another person's). Null when the list cannot be read.
     */
    fun captureStates(captures: Any?): Map<String, String>? {
        val rows = captures as? List<*> ?: return null
        return rows.associate { row ->
            val map = row as? Map<*, *> ?: return null
            val id = map["capture_id"] as? String ?: return null
            val state = map["state"] as? String ?: return null
            id to state
        }
    }
}
