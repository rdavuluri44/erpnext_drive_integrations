package com.example.erp.core

import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeParseException

/*
 * The kill switch (P183; owner, 4 December 2026; API.md "my_sessions (GET) and end_other_sessions (POST)"): the
 * person's other sign-ins on this site (`my_sessions`), and one button that ends all of them (`end_other_sessions`,
 * signed with the fingerprint, once per request ID); the phone stays signed in. The admin, on their key phone, may
 * allow a blocked tablet again (`tablet_allow`: user, reason of 5 to 1,000 characters, request ID). Nothing shown is
 * the server's text: every device and every code has its fixed sentence here.
 *
 * Path table (one test per row in SessionsTest, named by its number):
 *
 * | #   | Part                 | Valid row                                                   | Invalid row / edge                                  |
 * |-----|----------------------|-------------------------------------------------------------|-----------------------------------------------------|
 * | KS1 | `my_sessions`        | `sessions`: id, device, started (UTC ISO), last_used or null | no list, a row without id, device or started, a time |
 * |     |                      |                                                             | that is no time or outside the years 2000 to 2200:  |
 * |     |                      |                                                             | unreadable (null)                                   |
 * | KS2 | a device's words     | qr, tablet, apple, other: fixed words                       | an unknown device: "Another sign-in"                |
 * | KS3 | what `end` sends     | `request_id` only                                           |                                                     |
 * | KS4 | `end`'s answer       | ended (counted), cancelled_requests, not_ended codes,       | a damaged answer: done, but to be read again        |
 * |     |                      | tablet_blocked: each its sentence; a repeat (`repeated`):   |                                                     |
 * |     |                      | "This was your earlier request." first                      |                                                     |
 * | KS5 | `end`'s refusals     | phone_only, in_progress (same ID again), request-ID codes   | signed out, no connection, a server failure         |
 * | KS6 | `tablet_allow` fields| user (no blanks), reason 5 to 1,000 characters, request_id  | no user, a short reason: not sent                   |
 * | KS7 | `tablet_allow` answer| `code` `done` only (another 2xx: not known, the same request again); not_allowed, own_request, reason_needed, not_found, | an unknown code: a fixed sentence                   |
 * |     |                      | signin_service_error, the approval refusals, request-ID codes|                                                    |
 */

/** KS2: where a session is, in the app's words. */
enum class Device(val code: String?, val words: String) {
    QR("qr", "A computer signed in by this phone's QR code"),
    TABLET("tablet", "A tablet"),
    APPLE("apple", "An Apple sign-in"),
    OTHER("other", "Another sign-in"),
    UNKNOWN(null, "Another sign-in");

    companion object {
        fun of(code: String?): Device = entries.firstOrNull { it.code != null && it.code == code } ?: UNKNOWN
    }
}

/** KS1: one of the person's other sessions. [id] only tells rows apart; it is never shown. */
data class OtherSession(val id: String, val device: Device, val started: Instant, val lastUsed: Instant?)

/** KS4: what `end_other_sessions` did, read from its answer. */
data class Ended(val ended: Int, val cancelledRequests: Int, val notEnded: List<String>, val tabletBlocked: Boolean)

object Sessions {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val LIST = API + "my_sessions"
    const val END = API + "end_other_sessions"
    const val TABLET_ALLOW = API + "tablet_allow"

    /** What the fingerprint signs for the kill switch. */
    const val END_QUESTION = "End all other sign-ins of your account. This phone stays signed in."
    const val NONE_OPEN = "No other sign-in is open."
    const val PHONE_ONLY = "Only your key phone can do this, and this is not it. Nothing was changed."
    const val SIGNED_OUT = "You are signed out. Sign in again; nothing was changed."
    const val REFUSED = "The company system did not accept this. Nothing was changed."
    const val DONE_UNREAD = "Done. The answer could not be read in full: read the list again."

    /** KS4: the server answered its first answer again (`repeated`): said before what was done. */
    const val EARLIER_REQUEST = "This was your earlier request."

    /** KS5: a request ID is still kept from an earlier end whose answer never came (also after leaving the screen). */
    const val EARLIER_UNANSWERED = "An earlier request to end the other sign-ins got no answer. Try again: it is the same request, so nothing is done twice."

    /** KS7: a 2xx answer that does not say `done`. */
    const val TABLET_UNREAD = "The answer could not be read, so the app cannot tell whether the tablet is allowed again. Ask the person to try the tablet."
    const val TABLET_DONE = "The tablet is allowed again."
    const val TABLET_BLOCKED = "The tablet's key is blocked until the admin allows it again."

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    // KS1: a time far outside these years cannot be said on the phone's clock (the conversion would overflow).
    private val TIMES = Instant.parse("2000-01-01T00:00:00Z")..Instant.parse("2200-01-01T00:00:00Z")

    private fun instant(text: String?): Instant? = try {
        text?.let(Instant::parse)?.takeIf { it in TIMES }
    } catch (e: DateTimeParseException) {
        null
    }

    /** KS1: `my_sessions`' rows; null when the answer or any row cannot be read. */
    fun sessions(answer: Map<String, Any?>): List<OtherSession>? {
        val rows = answer["sessions"] as? List<*> ?: return null
        return rows.map { row ->
            row as? Map<*, *> ?: return null
            val lastUsed = row["last_used"]?.let { instant(it as? String) ?: return null }
            OtherSession(row.text("id") ?: return null, Device.of(row.text("device") ?: return null), instant(row.text("started")) ?: return null, lastUsed)
        }
    }

    /** The row's line: when it started and was last used, on this phone's clock. */
    fun line(session: OtherSession, now: LocalDateTime, zone: ZoneId): String {
        val started = Format.inSentence(LocalDateTime.ofInstant(session.started, zone), now)
        val used = session.lastUsed?.let { Format.inSentence(LocalDateTime.ofInstant(it, zone), now) }
        return "Started $started" + (used?.let { ", last used $it" }.orEmpty()) + "."
    }

    /** KS3. */
    fun endArgs(requestId: String): Map<String, String?> = mapOf("request_id" to requestId)

    private fun count(value: Any?): Int? = when (value) {
        is Int -> value
        is Long -> value.toInt()
        is Number -> value.toInt()
        is String -> value.trim().takeIf { it.isNotEmpty() && it.length <= 9 && it.all { c -> c in '0'..'9' } }?.toInt()
        else -> null
    }

    /** KS4: the answer read; null when it cannot be read. `ended` is a list of sessions, counted. */
    fun ended(fields: Map<String, Any?>): Ended? {
        val ended = (fields["ended"] as? List<*>)?.size ?: return null
        val notEnded = when (val list = fields["not_ended"]) {
            null -> emptyList()
            is List<*> -> list.map { it as? String ?: return null }
            else -> return null
        }
        val blocked = when (fields["tablet_blocked"]) {
            null, false, "false", 0, "0" -> false
            true, "true", 1, "1" -> true
            else -> return null
        }
        return Ended(ended, fields["cancelled_requests"]?.let { count(it) ?: return null } ?: 0, notEnded, blocked)
    }

    /** KS4: the sentences for the person, in order: what was ended, what was cancelled, what could not be done. */
    fun sentences(done: Ended): List<String> = listOfNotNull(
        when (done.ended) {
            0 -> "No other sign-in was open. Nothing was ended."
            1 -> "1 other sign-in was ended. This phone stays signed in."
            else -> "${done.ended} other sign-ins were ended. This phone stays signed in."
        },
        when (done.cancelledRequests) {
            0 -> null
            1 -> "1 approval sent to this phone was cancelled."
            else -> "${done.cancelledRequests} approvals sent to this phone were cancelled."
        },
        TABLET_BLOCKED.takeIf { done.tabletBlocked },
    ) + done.notEnded.map(::notEnded)

    /** KS4: `not_ended` codes, each a fixed sentence; the admin is alerted by the server in every case. */
    fun notEnded(code: String): String = when (code) {
        "signin_service" -> "The login service could not be asked, so sign-ins to the other applications may stay until they expire. The admin has been told."
        "other_apps" -> "The login service signed out the second devices only, not the other applications. The admin has been told."
        "tablet_block" -> "The tablet's key could not be blocked. The admin has been told."
        else -> "Something could not be ended. The admin has been told."
    }

    /** KS5: the kill switch's answer. [keepId]: the same request again. */
    fun said(result: SaveResult, code: String?, done: Ended?): Said = when {
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
            Said(listOfNotNull(EARLIER_REQUEST.takeIf { Requests.repeated(result.fields) }, done?.let { sentences(it).joinToString(" ") } ?: DONE_UNREAD).joinToString(" "), done = true)
        code == "in_progress" -> Said(Requests.sentence(code)!!, false, keepId = true)
        code == "phone_only" -> Said(PHONE_ONLY, false)
        Requests.sentence(code) != null -> Said(Requests.sentence(code)!!, false)
        result.outcome == Outcome.NOT_SIGNED_IN -> Said(SIGNED_OUT, false)
        result.outcome == Outcome.REFUSED || result.outcome == Outcome.NOT_ALLOWED -> Said(REFUSED, false)
        // No connection, a lost answer, a server failure: it may have been done; the same request again.
        else -> Said(result.sentence, false, keepId = true)
    }

    /** KS6: why the admin's fields cannot go; null when they can. The reason's rule is the incidents' (5 to 1,000). */
    fun tabletProblem(user: String, reason: String): String? = when {
        user.trim().isEmpty() || user.trim().any(Char::isWhitespace) -> "Give the person's user ID, without spaces."
        else -> Presence.reasonProblem(reason)
    }

    /** KS6: the fields of `tablet_allow`, or null when they may not be sent. */
    fun tabletArgs(user: String, reason: String, requestId: String): Map<String, String?>? {
        if (tabletProblem(user, reason) != null) return null
        return mapOf("user" to user.trim(), "reason" to reason.trim(), "request_id" to requestId)
    }

    /** One request ID per user and reason: a retry is the same request. */
    fun tabletKey(user: String, reason: String): String = listOf("tablet_allow", user.trim(), reason.trim()).joinToString("\n")

    /** What the fingerprint signs for `tablet_allow`. */
    fun tabletQuestion(user: String, reason: String): String = "Allow the tablet of ${Inbox.short(user.trim())} again. Reason: ${Inbox.short(reason.trim())}"

    /** KS7: `tablet_allow`'s answer. */
    fun tabletSaid(result: SaveResult, code: String?): Said = when {
        result.kept -> Said(result.sentence, false, keepId = true, kept = true)
        // Done only when the answer says so; any other 2xx is not known, and never said as done.
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> if (result.fields["code"] == "done") Said(TABLET_DONE, done = true) else Said(TABLET_UNREAD, false, keepId = true)
        code == "in_progress" -> Said(Requests.sentence(code)!!, false, keepId = true)
        // P311: the phone's clock is ahead: the server's own sentence, as on every page that signs.
        SignedDecision.clockAhead(result.fields) -> Said(result.sentence, false)
        code != null && tabletRefusal(code) != null -> Said(tabletRefusal(code)!!, false)
        result.outcome == Outcome.NOT_SIGNED_IN -> Said(SIGNED_OUT, false)
        result.outcome == Outcome.REFUSED || result.outcome == Outcome.NOT_ALLOWED -> Said(REFUSED, false)
        else -> Said(result.sentence, false, keepId = true)
    }

    /** KS7: each refusal of `tablet_allow` in plain words; null for a code this app does not know. */
    fun tabletRefusal(code: String): String? = when (code) {
        "not_allowed" -> "Only the admin allows a tablet again, on their key phone. Nothing was changed."
        "own_request" -> "You cannot allow your own tablet. Ask another admin. Nothing was changed."
        "reason_needed" -> "Give the reason in 5 to 1,000 characters."
        "not_found" -> "No such user was found. Nothing was changed."
        "signin_service_error" -> "The login service could not do it. Nothing was changed. Try again later."
        "phone_only" -> PHONE_ONLY
        "no_check_in" -> "Check in for today first. Nothing was changed."
        "away_today" -> "You are absent or on leave today, so this was refused. Nothing was changed."
        "key_suspended" -> "${Presence.KEY_SUSPENDED} Nothing was changed." // the owner agreed, 8126980869; the MD's word is asked
        "apple_pay_limit" -> PHONE_ONLY
        else -> Requests.sentence(code)
    }
}
