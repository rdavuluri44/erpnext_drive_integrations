package com.example.erp.core

/*
 * Mobile number check (P184; owner, 4 December 2026; API.md "Mobile number check"). The person's own phone sends one
 * SMS with a one-time code to the company's receiving number; the server matches the code and the sender with the
 * mobile number on the person's record. The app never sends an SMS itself: it opens the phone's messaging app with
 * the number and the text filled in, and the person presses Send there. The person's number is never typed and never
 * shown here: it is the record's, and no answer of these calls carries it (`to` is the company's number). The
 * project manager's fallback: the people whose number they verify in person (`number_checks_pending`), each confirmed
 * with a reason and signed with the fingerprint (`number_check_in_person`). `request_status` never returns the code,
 * so it is not asked. The server decides again on every call; these rules only read its answers and say them plainly.
 *
 * Path table (one test per row in NumberCheckTest, named by its number):
 *
 * | #    | Part               | Valid row                                                       | Invalid row / edge                                    |
 * |------|--------------------|-----------------------------------------------------------------|-------------------------------------------------------|
 * | NC1  | the start answer   | check, waiting, to, text, expires_at, expires_in_s as the       | no `to`, no `text`, or an `expires_in_s` that is no   |
 * |      |                    | server wrote them                                               | whole number: unreadable (null); so is a repeat after |
 * |      |                    |                                                                 | the code's time (no `text`)                            |
 * | NC2  | the status answer  | each state word to its state; number_verified, how, expires_at, | an unknown state word: UNKNOWN; a tries_left that is  |
 * |      |                    | tries_left, in_person                                           | no number: null; no state at all: unreadable          |
 * | NC3  | the sentence       | matched, expired, wrong_number, waiting, none: each its fixed   | in_person true: its sentence first, whatever the      |
 * |      |                    | sentence and tone; how: its words                               | state; UNKNOWN: a fixed sentence                       |
 * | NC4  | start refusals     | the three codes to their sentences; the request-ID codes        | an unknown code: null (the caller shows the Saver's)  |
 * |      |                    | through `Requests`                                              |                                                       |
 * | NC5  | tries left         | "3 tries left today", "1 try left today", "No tries left today" | null: nothing said                                    |
 * | NC6  | time left          | from `expires_in_s` and the phone's steady clock (never its     | at and after the end: 0; a negative life: 0; the     |
 * |      |                    | time of day): "4 min 59 s left", "59 s left"                    | words of 0: "0 s left"                                 |
 * | NC7  | the SMS            | `to` and `text` handed on exactly as the server wrote them;     | nothing trimmed, changed or added (small letters are  |
 * |      |                    | `to` usable: `+` and 6 to 15 digits                             | accepted, so the text is never upper-cased either); a |
 * |      |                    |                                                                 | `to` with anything else: not used, its sentence       |
 * | NC8  | the waiting list   | items with user, employee, person_name, number, check; the name | a row without user or check, or no list: unreadable   |
 * |      |                    | shown is person_name, else the Employee ID, never the mail      | (null); an empty list: nothing waits                  |
 * | NC9  | the reason         | 5 to 280 characters with something visible, trimmed, counted as | 4, 281, only spaces: not sent                          |
 * |      |                    | the server counts them (an emoji is one)                        |                                                       |
 * | NC10 | what is sent       | user, reason (trimmed), request_id                              | a reason problem: nothing                              |
 * | NC11 | in-person answers  | `state` matched and `how` in_person: done; each refusal code    | an unknown code: the device refusals (`Presence`),    |
 * |      |                    | its sentence; `stale` after not_found and already_verified      | then the request-ID sentences, else null              |
 */

/** The check's state as the server says it. Each has its fixed sentence; the words beside the mark are [word]. */
enum class CheckState(val server: String?, val word: String, val tone: Tone, val sentence: String) {
    NONE("none", "Not verified", Tone.PLAIN, "Your number is not verified yet."),
    WAITING("waiting", "Waiting", Tone.WAITING, "Waiting for your message."),
    MATCHED("matched", "Verified", Tone.GOOD, "Your number is verified."),
    EXPIRED("expired", "Ran out", Tone.CARE, "The code ran out. Ask for a new one."),
    WRONG_NUMBER("wrong_number", "Other number", Tone.WRONG, "The message came from a different number. Use the SIM of the number on your record."),
    UNKNOWN(null, "Unknown", Tone.CARE, "The answer has a state this app does not know. Ask your admin.");

    companion object {
        fun of(text: String?): CheckState = entries.firstOrNull { it.server != null && it.server == text?.trim() } ?: UNKNOWN
    }
}

/** `number_check_start`'s answer. [to] and [text] are the SMS, exactly as the server wrote them (NC7). */
data class CheckStart(val check: String?, val to: String, val text: String, val expiresAt: String?, val expiresInS: Long)

/** `number_check_status`'s answer. [verified]: the number on record now is verified. */
data class CheckStatus(val state: CheckState, val verified: Boolean, val how: String?, val expiresAt: String?, val triesLeft: Int?, val inPerson: Boolean)

/** One person whose number the signed-in project manager verifies in person. [number] is the one to call. */
data class PendingCheck(val user: String, val employee: String?, val personName: String?, val number: String?, val check: String) {
    /** Who it is: the name, else the Employee ID; never the mail address. */
    val person: String get() = personName ?: employee ?: "Employee without an ID"
}

object NumberCheck {
    const val START = "erpnext_drive_integrations.phone_app.api.number_check_start"
    const val STATUS = "erpnext_drive_integrations.phone_app.api.number_check_status"
    const val PENDING = "erpnext_drive_integrations.phone_app.api.number_checks_pending"
    const val IN_PERSON = "erpnext_drive_integrations.phone_app.api.number_check_in_person"
    const val REASON_MIN = 5
    const val REASON_MAX = 280

    /** How often the status is read again while a code waits on this phone: gently, the server limits it per hour. */
    const val POLL_S = 20L

    const val SMS_OPENS = "Your messaging app opens with the text ready. Press Send there, then come back."
    const val MANAGER_CALLS = "Your manager will call you to check your number."
    const val NO_MESSAGING = "No messaging app on this phone can send it."
    const val BAD_NUMBER = "The answer has a number this app cannot use. Ask your admin."
    const val DONE_IN_PERSON = "Checked in person. The number is verified."

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** A whole number as the server wrote it ("300", "300.0"); null for anything else. */
    private fun whole(value: String?): Long? = HrRead.decimal(value)?.takeIf { it.stripTrailingZeros().scale() <= 0 }?.toLong()

    /** NC1: the start answer; null when it cannot be read (also a repeat whose code ended: no text comes). */
    fun start(fields: Map<String, String?>): CheckStart? {
        val to = fields["to"]?.takeIf { it.isNotBlank() } ?: return null
        val text = fields["text"]?.takeIf { it.isNotBlank() } ?: return null
        val life = whole(fields["expires_in_s"]) ?: return null
        return CheckStart(fields["check"]?.trim()?.takeIf { it.isNotEmpty() }, to, text, fields["expires_at"]?.trim(), life)
    }

    private val NUMBER = Regex("\\+?\\d{6,15}")

    /** NC7: `to` is a number the messaging app can take: `+` and 6 to 15 digits, nothing else. */
    fun usableNumber(to: String): Boolean = NUMBER.matches(to)

    /** NC2: the status answer; null without a state. */
    fun status(fields: Map<String, String?>): CheckStatus? {
        val state = fields["state"]?.trim()?.takeIf { it.isNotEmpty() } ?: return null
        return CheckStatus(
            CheckState.of(state),
            verified = fields["number_verified"] == "true",
            how = fields["how"]?.trim()?.takeIf { it.isNotEmpty() },
            expiresAt = fields["expires_at"]?.trim()?.takeIf { it.isNotEmpty() },
            triesLeft = whole(fields["tries_left"])?.toInt(),
            inPerson = fields["in_person"] == "true",
        )
    }

    /** NC3: what the person reads, with its tone: the in-person sentence first, else the state's. */
    fun sentence(status: CheckStatus): Pair<Tone, String> =
        if (status.inPerson) Tone.CARE to MANAGER_CALLS else status.state.tone to status.state.sentence

    /** NC3: how the number was verified, in words; null when the server says nothing. */
    fun howWords(how: String?): String? = when (how) {
        "sms" -> "Checked by your text message."
        "in_person" -> "Checked in person by your manager."
        null -> null
        else -> "Checked ($how)."
    }

    /** NC4: the plain sentence of a refused start; null for a code this app does not know. */
    fun startRefusal(code: String?): String? = when (code) {
        "number_check_not_configured" -> "Number checks are not switched on yet."
        "no_number_on_record" -> "There is no mobile number on your record. Ask HR."
        "number_check_tries_exceeded" -> "Today's tries are used up. Your manager will call you."
        else -> Requests.sentence(code)
    }

    /** NC5: the tries left today, in words; null when the server gave none. */
    fun tries(left: Int?): String? = when {
        left == null -> null
        left <= 0 -> "No tries left today"
        left == 1 -> "1 try left today"
        else -> "$left tries left today"
    }

    /** NC6: the seconds the code still has, from its life and the steady clock's milliseconds since the answer came; never below 0. */
    fun secondsLeft(expiresInS: Long, elapsedMs: Long): Long = (expiresInS - elapsedMs / 1000).coerceAtLeast(0)

    /** NC6: "4 min 59 s left", "59 s left". */
    fun leftWords(seconds: Long): String {
        val s = seconds.coerceAtLeast(0)
        return if (s >= 60) "${s / 60} min ${s % 60} s left" else "$s s left"
    }

    /** NC8: `number_checks_pending`'s items; null when they cannot be read. */
    fun pending(value: Any?): List<PendingCheck>? {
        val list = value as? List<*> ?: return null
        return list.map { item ->
            val row = (item as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
            PendingCheck(
                user = row.text("user") ?: return null,
                employee = row.text("employee"),
                personName = row.text("person_name"),
                number = row.text("number"),
                check = row.text("check") ?: return null,
            )
        }
    }

    /** NC9: why the reason cannot go, or null. */
    fun reasonProblem(reason: String): String? = reason.trim().let { it.codePointCount(0, it.length) }.let {
        when {
            it < REASON_MIN -> "Give the reason in at least $REASON_MIN characters."
            it > REASON_MAX -> "At most $REASON_MAX characters."
            else -> null
        }
    }

    /** What the reason field keeps of what was typed: one character over the most, so the problem is said; never half an emoji. */
    fun limit(typed: String): String =
        if (typed.codePointCount(0, typed.length) <= REASON_MAX + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, REASON_MAX + 1))

    /** NC10: the fields of one in-person confirmation, or null when it may not be sent. */
    fun inPersonArgs(user: String, reason: String, requestId: String): Map<String, String?>? {
        if (reasonProblem(reason) != null) return null
        return mapOf("user" to user, "reason" to reason.trim(), "request_id" to requestId)
    }

    /** One request ID per person and reason: a retry is the same request. */
    fun inPersonKey(user: String, reason: String): String = listOf(user, reason.trim()).joinToString("\n")

    /** NC11: the server confirmed the number in person. */
    fun inPersonDone(fields: Map<String, String?>): Boolean = fields["state"] == "matched" && fields["how"] == "in_person"

    /** NC11: the refusals after which the row on screen is out of date: only reading the list again helps. */
    fun stale(code: String?): Boolean = code == "not_found" || code == "already_verified"

    /** NC11: the plain sentence for a refused in-person confirmation. */
    fun inPersonRefusal(code: String?): String? = when (code) {
        "not_found" -> "This person is no longer there. Refresh the list."
        "own_request" -> "You cannot check your own number."
        "not_allowed" -> "Only the person's project manager or the admin checks this."
        "no_number_on_record" -> "There is no mobile number on this person's record. HR adds it."
        "already_verified" -> "This number is verified already. Refresh the list."
        "reason_needed" -> "Give the reason in $REASON_MIN to $REASON_MAX characters."
        else -> Presence.refusal(code)
    }
}
