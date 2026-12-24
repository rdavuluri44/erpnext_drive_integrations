package com.example.erp.core

import java.time.LocalDateTime

/*
 * The admin's lists on the key phone (the owner's API.md "The admin's phone: block a person now and the lists", "Mobile number
 * check"). Phones: every phone with the face part
 * (`admin_face_phones`), with "Remove the face part" (`face_phone_revoke`, reason 3 to 300) and "Lift the removal"
 * (`face_phone_lift`, reason 10 to 300, on the key phone after the day's check-in), each signed with the fingerprint
 * and sent once under one request ID; "Block this person now" (`custom_hr.api.person_block`, MD-3 = yes, 8 Dec 2026):
 * all their face phones removed, their phone key stopped and all their sign-ins ended, one step each. Receivers: the
 * number-check receiver phones (`admin_number_check_receivers`), with "Send the test message" for one that waits for it
 * (`number_check_receiver_test`: the messaging app opens with the text ready; no SMS permission), the silent mark (S6,
 * NP-16), and adding or switching off a receiver (S6, MD-2: `number_check_receiver_add` and `_remove`, a reason of 5 to
 * 1,000, signed with the fingerprint and sent once under one request ID). Only the number's last four digits are ever
 * shown. The server decides again on every call; these rules only read its answers.
 *
 * Path table (one test per row in AdminListsTest, named by its number):
 *
 * | #    | Part                | Valid row                                                    | Invalid row / edge                                    |
 * |------|---------------------|--------------------------------------------------------------|-------------------------------------------------------|
 * | AL1  | the phones list     | rows with name and state; full_name, times, reasons, kind;   | no list, a row without name or state, a flag that is   |
 * |      |                     | face_granted and lifted as true/false                        | no true/false, a time that is no time: unreadable      |
 * | AL2  | a phone's state     | Active, Refused, Revoked, Revoked and lifted: words and tone | another word: "State not known", no button             |
 * | AL3  | phone buttons       | Active, Refused, lifted: Remove; Revoked not lifted: Lift    | unknown state: none                                    |
 * | AL4  | the reason          | Remove 3 to 300, Lift 10 to 300 characters after trimming,   | 2 / 9, 301, only spaces: not sent                      |
 * |      |                     | counted as the server counts them (an emoji is one)          |                                                       |
 * | AL5  | what is sent        | name, reason (trimmed), request_id                           | a step the state does not allow, a reason problem: no |
 * | AL6  | phone refusals      | each code its sentence (Remove: not_allowed, refused; Lift:  | an unknown code: the request-ID sentences, else null; |
 * |      |                     | not_allowed, lift_reason, refused, and the key-phone codes)  | `refused` on Lift and not_found: read the list again  |
 * | AL7  | the receivers list  | rows with name, enabled, state; count and limit              | no list, a row without name or enabled, a battery not |
 * |      |                     |                                                              | 0 to 100, a time that is no time, no limit: unreadable |
 * | AL8  | a receiver's state  | "Waiting for its test message"/testing, Confirmed/confirmed; | another word: "State not known"; switched off is said |
 * |      |                     | on or off                                                    | first, whatever the state                              |
 * | AL9  | the number          | the last four digits only: "Number ending 4321"              | fewer than four digits, none: "No number"              |
 * | AL10 | the test button     | on and waiting for its test message only                     | confirmed, off, unknown: no button                     |
 * | AL11 | the header          | "2 of 5 receiver phones are in use."; none in use: the      | a limit of 0: the count alone                          |
 * |      |                     | sentence that nobody can verify a number                     |                                                       |
 * | AL12 | the test message    | `to` (+ and 6 to 15 digits) and `text` exactly as sent       | no `to`, no `text`, a `to` with anything else: null    |
 * | AL13 | list refusals       | not_available, phone_only, not_allowed, signed out, no       | anything else: the server could not answer             |
 * |      |                     | connection: each its sentence                                |                                                       |
 * | AL14 | receiver refusals   | not_allowed, not_found, receiver_confirmed: their sentences  | an unknown code: null                                  |
 * | AL15 | the block           | user, reason (5 visible to 1,000, as Presence counts it),    | no user, a reason problem, a phone without its        |
 * |      |                     | request_id; offered for a phone with its `user`              | person: not offered / not sent                        |
 * | AL16 | the block's answer  | done / partly; each step's outcome in words (done,           | an unknown outcome or a step missing: "could not be   |
 * |      |                     | nothing_to_do, failed with its code); partly says so first   | read" for that step, and never "done"                  |
 * | AL17 | block refusals      | each code of API.md its sentence (last_admin, own_request,   | an unknown code: the request-ID sentences, else null  |
 * |      |                     | reason_needed, not_found, signin_service_error, key phone)   |                                                       |
 * | AL18 | names (S4, NM-1)    | the person, who removed and who lifted as "Name (Role)" from | no role word: the name alone; no name: "Name not      |
 * |      |                     | `user_name` (else `full_name`), `*_by_name`, `*_role_word`   | known" / not named; not text: unreadable              |
 * | AL19 | the silent mark     | `silent` true: "Silent: no check-in for over 30 minutes."   | absent (an older server): not silent; not true/false: |
 * |      | (S6, NP-16)         | (from `silent_after_s`); said for a switched-on receiver     | unreadable; no `silent_after_s`: the words without it |
 * | AL20 | receiver steps      | on: Switch off; off with its person: Switch on again; Add a  | an unknown state still offers Switch off when on     |
 * |      | (S6, MD-2)          | new one always offered                                       |                                                       |
 * | AL21 | what is sent        | add: user, number, reason, request_id (a row's own user for  | no user, no number, a reason problem (5 to 1,000), a  |
 * |      |                     | Switch on again); remove: receiver, reason, request_id       | step the row does not allow: not sent                 |
 * | AL22 | the answer          | done: the step's words, the number's last four ("Switched    | another code: "could not be read", never done         |
 * |      |                     | on." for Switch on again); nothing_to_do                     |                                                       |
 * | AL23 | receiver refusals   | each code of API.md its sentence (receiver_*, reason_needed, | an unknown code: the request-ID sentences, else null; |
 * |      |                     | not_found, key phone)                                        | not_found: read the list again                        |
 */

enum class FacePhoneState(val word: String, val tone: Tone) {
    ACTIVE("Face part on", Tone.GOOD),
    REFUSED("Refused at registration", Tone.CARE),
    REVOKED("Face part removed", Tone.WRONG),
    LIFTED("Removal lifted: it must register again", Tone.WAITING),
    UNKNOWN("State not known. Read the list again.", Tone.CARE),
}

/** One phone of `admin_face_phones`. [name] is what Remove and Lift take; [user] is never shown (a mail address). */
data class FacePhoneRow(
    val name: String,
    val user: String?,
    val fullName: String?,
    val serverState: String,
    val faceGranted: Boolean,
    val attestedAt: LocalDateTime?,
    val lastContact: LocalDateTime?,
    val revokedAt: LocalDateTime?,
    val revokedReason: String?,
    val revokedKind: String?,
    val lifted: Boolean,
    val liftedAt: LocalDateTime?,
    val liftReason: String?,
    /** S4 (NM-1): what the person is (`user_role_word`), and who removed and lifted it as shown ("Meena (HR Head)"). */
    val roleWord: String? = null,
    val revokedBy: String? = null,
    val liftedBy: String? = null,
) {
    /** Who it belongs to: the name with the role word ("Meena (HR Exec)", S4), never the mail address. */
    val person: String get() = Format.person(fullName, roleWord) ?: "Name not known"

    val state: FacePhoneState
        get() = when (serverState) {
            "Active" -> FacePhoneState.ACTIVE
            "Refused" -> FacePhoneState.REFUSED
            "Revoked" -> if (lifted) FacePhoneState.LIFTED else FacePhoneState.REVOKED
            else -> FacePhoneState.UNKNOWN
        }
}

enum class PhoneStep(val button: String, val min: Int, val done: String) {
    REMOVE("Remove the face part", 3, "Removed. The phone deletes the workers' faces at its next contact."),
    LIFT("Lift the removal", 10, "Lifted. The person can register this phone again."),

    /** AL15: the whole person at once (`person_block`); its answer is said step by step ([AdminLists.blockResult]). */
    BLOCK("Block this person now", Presence.REASON_MIN, "Blocked. Each step is listed below."),
}

/** One step of `person_block`'s answer, in words; [ok] false: it failed or could not be read. */
data class BlockLine(val ok: Boolean, val words: String)

/** `person_block`'s answer: [partly] some step failed (or could not be read); [lines] the three steps in words. */
data class BlockResult(val partly: Boolean, val lines: List<BlockLine>) {
    /** [repeated]: the server had this request already (P157); a partly done block still says so first (review B1). */
    fun headline(repeated: Boolean): String = when {
        partly && repeated -> "Partly done. It was sent only once. See what failed below."
        partly -> "Partly done. See what failed below."
        repeated -> SAVED_BEFORE
        else -> "Blocked. Each step is listed below."
    }
}

enum class ReceiverState { TESTING, CONFIRMED, UNKNOWN }

/**
 * One receiver of `admin_number_check_receivers`. [number] is never shown whole ([AdminLists.numberEnding]); [user] is
 * never shown (a mail address), only sent again by "Switch on again". [silent]: on and not checked in lately (S6).
 */
data class ReceiverRow(
    val name: String,
    val fullName: String?,
    val number: String?,
    val enabled: Boolean,
    val state: ReceiverState,
    val batteryPct: Int?,
    val charging: Boolean?,
    val lastHeard: LocalDateTime?,
    val lastUsedAt: LocalDateTime?,
    val user: String? = null,
    val silent: Boolean = false,
) {
    val person: String get() = fullName ?: "Name not known"
}

/** [silentAfterS]: after how long without a check-in a receiver counts as silent (S6); null from an older server. */
data class Receivers(val items: List<ReceiverRow>, val limit: Int, val silentAfterS: Long? = null)

/** S6 (MD-2): the admin's changes to the receivers from the phone; [done] is said after `done`. */
enum class ReceiverStep(val button: String, val method: String, val done: String) {
    ADD("Add the receiver", AdminLists.RECEIVER_ADD, "Added. It waits for its test message: send it from the list."),
    REMOVE("Switch off the receiver", AdminLists.RECEIVER_REMOVE, "Switched off. It no longer receives number checks."),
}

/** The test message for one receiver: [to] and [text] exactly as the server wrote them. */
data class TestMessage(val to: String, val text: String)

object AdminLists {
    const val PHONES = "erpnext_drive_integrations.custom_hr.api.admin_face_phones"
    const val REMOVE = "erpnext_drive_integrations.custom_hr.face_api.face_phone_revoke"
    const val LIFT = "erpnext_drive_integrations.custom_hr.face_api.face_phone_lift"
    const val RECEIVERS = "erpnext_drive_integrations.phone_app.api.admin_number_check_receivers"
    const val RECEIVER_TEST = "erpnext_drive_integrations.phone_app.api.number_check_receiver_test"
    const val RECEIVER_ADD = "erpnext_drive_integrations.phone_app.api.number_check_receiver_add"
    const val RECEIVER_REMOVE = "erpnext_drive_integrations.phone_app.api.number_check_receiver_remove"
    const val BLOCK = "erpnext_drive_integrations.custom_hr.api.person_block"
    const val REASON_MAX = 300
    const val BLOCK_WARNING = "This removes the face part from all their phones, stops their phone key and signs them out everywhere, at once. They cannot use the app until HR or the admin lifts it."

    const val NOBODY_CAN_VERIFY = "Nobody can verify a number until one receiver is in use."
    const val REMOVE_WARNING = "It deletes the workers' faces on that phone at its next contact. The person and the phone cannot register again until you lift it."

    /** A text, trimmed; null when missing or empty. Anything not a text: [BAD]. */
    private object BAD

    private fun Map<String, Any?>.text(key: String): Any? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> BAD
    }

    private fun Map<String, Any?>.flag(key: String): Any? = when (val v = this[key]) {
        is Boolean -> v
        else -> BAD
    }

    /** A time as the server writes it, or null when missing; [BAD] when it is no time. */
    private fun Map<String, Any?>.time(key: String): Any? = when (val t = text(key)) {
        null -> null
        is String -> Attendance.time(t) ?: BAD
        else -> BAD
    }

    private fun rows(value: Any?): List<Map<String, Any?>>? = (value as? List<*>)?.map { row ->
        (row as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
    }

    /** AL1: `admin_face_phones`' items; null when they cannot be read. */
    fun phones(value: Any?): List<FacePhoneRow>? = rows(value)?.map { row ->
        val values = listOf(
            "name", "user", "user_name", "full_name", "state", "revoked_reason", "revoked_kind", "lift_reason",
            "user_role_word", "revoked_by_name", "revoked_by_role_word", "lifted_by_name", "lifted_by_role_word",
        ).associateWith { row.text(it) }
        val times = listOf("attested_at", "last_contact", "revoked_at", "lifted_at").associateWith { row.time(it) }
        val flags = listOf("face_granted", "lifted").associateWith { row.flag(it) }
        if ((values.values + times.values + flags.values).any { it === BAD }) return null
        FacePhoneRow(
            name = values["name"] as? String ?: return null,
            user = values["user"] as String?,
            // S4: `user_name` is the User's full name first; `full_name` as before when it is not sent.
            fullName = (values["user_name"] ?: values["full_name"]) as String?,
            serverState = values["state"] as? String ?: return null,
            faceGranted = flags["face_granted"] as Boolean,
            attestedAt = times["attested_at"] as LocalDateTime?,
            lastContact = times["last_contact"] as LocalDateTime?,
            revokedAt = times["revoked_at"] as LocalDateTime?,
            revokedReason = values["revoked_reason"] as String?,
            revokedKind = values["revoked_kind"] as String?,
            lifted = flags["lifted"] as Boolean,
            liftedAt = times["lifted_at"] as LocalDateTime?,
            liftReason = values["lift_reason"] as String?,
            roleWord = values["user_role_word"] as String?,
            revokedBy = Format.person(values["revoked_by_name"] as String?, values["revoked_by_role_word"] as String?),
            liftedBy = Format.person(values["lifted_by_name"] as String?, values["lifted_by_role_word"] as String?),
        )
    }

    /** AL3: what the admin may do on [phone]: Remove when it is not removed now, Lift when it is; nothing for an unknown state. */
    fun steps(phone: FacePhoneRow): List<PhoneStep> = when (phone.state) {
        FacePhoneState.ACTIVE, FacePhoneState.REFUSED, FacePhoneState.LIFTED -> listOf(PhoneStep.REMOVE)
        FacePhoneState.REVOKED -> listOf(PhoneStep.LIFT)
        FacePhoneState.UNKNOWN -> emptyList()
    }

    /** Why the phone was removed, in words; null when it is not. */
    fun kindWords(kind: String?): String? = when (kind) {
        "manual" -> "Removed by HR or the admin"
        "attestation" -> "Removed by itself: the phone failed its security check"
        null -> null
        else -> "Removed"
    }

    /** AL4: why the reason cannot go, or null. Counted as the server counts it: trimmed, one per character (an emoji is one). */
    fun reasonProblem(step: PhoneStep, reason: String): String? {
        if (step == PhoneStep.BLOCK) return Presence.reasonProblem(reason)
        val n = reason.trim().let { it.codePointCount(0, it.length) }
        return when {
            n < step.min -> "Give a reason of at least ${if (step.min == 3) "three" else "ten"} characters."
            n > REASON_MAX -> "At most 300 characters."
            else -> null
        }
    }

    /** What the reason field keeps of what was typed: one character over the most, so the problem is said; never half an emoji. */
    fun limit(step: PhoneStep, typed: String): String = if (step == PhoneStep.BLOCK) Presence.limit(typed) else limit(typed)

    fun limit(typed: String): String =
        if (typed.codePointCount(0, typed.length) <= REASON_MAX + 1) typed else typed.substring(0, typed.offsetByCodePoints(0, REASON_MAX + 1))

    /** AL5: the fields of one step, or null when it may not be sent. */
    fun args(phone: FacePhoneRow, step: PhoneStep, reason: String, requestId: String): Map<String, String?>? {
        if (step == PhoneStep.BLOCK) return blockArgs(phone, reason, requestId)
        if (step !in steps(phone) || reasonProblem(step, reason) != null) return null
        return mapOf("name" to phone.name, "reason" to reason.trim(), "request_id" to requestId)
    }

    /** One request ID per phone, step and reason: a retry is the same request. */
    fun idKey(phone: FacePhoneRow, step: PhoneStep, reason: String): String = if (step == PhoneStep.BLOCK) blockKey(phone, reason) else listOf(phone.name, step.name, reason.trim()).joinToString("\n")

    /** AL6: the plain sentence for a refused step. */
    fun refusal(step: PhoneStep, code: String?): String? = if (step == PhoneStep.BLOCK) blockRefusal(code) else when (code) {
        "not_allowed" -> "Only HR or the admin can do this."
        "lift_reason" -> reasonProblem(PhoneStep.LIFT, "")
        "refused" -> if (step == PhoneStep.LIFT) "This phone's face part is not removed now. Read the list again." else "The reason was not taken. Write 3 to 300 characters."
        "not_found" -> "This phone is no longer in the list. Read the list again."
        "phone_only", "apple_pay_limit" -> "Do this on your key phone."
        "no_check_in" -> "Check in for today first, then do this."
        "away_today" -> "You are absent or on leave today, so you cannot do this."
        "key_suspended" -> "Your own key is suspended. Ask HR or the admin."
        else -> Requests.sentence(code)
    }

    /** AL6: after these the phone on screen is out of date: only reading the list again helps. */
    fun stale(step: PhoneStep, code: String?): Boolean = code == "not_found" || (step == PhoneStep.LIFT && code == "refused")

    /** A missing record answers a bare 404 without a code (Frappe's own): read as `not_found` (review M1). */
    fun refusedCode(code: String?, status: Int?): String? = code ?: if (status == 404) "not_found" else null

    /** AL7: `admin_number_check_receivers`' answer (its fields as text, the list nested); null when it cannot be read. */
    fun receivers(items: Any?, limit: String?, silentAfterS: String? = null): Receivers? {
        val max = limit?.trim()?.toIntOrNull()?.takeIf { it >= 0 } ?: return null
        // AL19: absent from an older server; anything that is no whole number of seconds is not used.
        val after = silentAfterS?.trim()?.toLongOrNull()?.takeIf { it > 0 }
        val list = rows(items)?.map { row ->
            val values = listOf("name", "full_name", "number", "state", "user").associateWith { row.text(it) }
            val times = listOf("last_heard", "last_used_at").associateWith { row.time(it) }
            if ((values.values + times.values).any { it === BAD }) return null
            val battery = when (val b = row["battery_pct"]) {
                null -> null
                is Int, is Long -> (b as Number).toInt().takeIf { it in 0..100 } ?: return null
                else -> return null
            }
            val charging = when (val c = row["charging"]) {
                null -> null
                is Boolean -> c
                else -> return null
            }
            val silent = when (val v = row["silent"]) {
                null -> false
                is Boolean -> v
                else -> return null
            }
            ReceiverRow(
                name = values["name"] as? String ?: return null,
                fullName = values["full_name"] as String?,
                number = values["number"] as String?,
                enabled = row.flag("enabled") as? Boolean ?: return null,
                state = receiverState(values["state"] as String?),
                batteryPct = battery,
                charging = charging,
                lastHeard = times["last_heard"] as LocalDateTime?,
                lastUsedAt = times["last_used_at"] as LocalDateTime?,
                user = values["user"] as String?,
                silent = silent,
            )
        } ?: return null
        return Receivers(list, max, after)
    }

    /** AL19: the silent mark in words, for a receiver that is on and silent; null otherwise. */
    fun silentWords(row: ReceiverRow, receivers: Receivers): String? {
        if (!row.enabled || !row.silent) return null
        val minutes = receivers.silentAfterS?.let { (it + 59) / 60 }
        return (if (minutes != null) "Silent: no check-in for over $minutes minutes." else "Silent: it has not checked in lately.") +
            " Check that the phone is on, charged and has signal."
    }

    /** AL20: what the admin may do with [row]: switch it off when on, switch it on again when off (its person known). */
    fun receiverSteps(row: ReceiverRow): List<ReceiverStep> = when {
        row.enabled -> listOf(ReceiverStep.REMOVE)
        row.user != null -> listOf(ReceiverStep.ADD)
        else -> emptyList()
    }

    /** Review 4: the longest a mail address may be (RFC 5321), and a SIM number with its spaces. */
    const val USER_MAX = 254
    const val NUMBER_MAX = 20

    const val USER_NEEDED = "Enter the person's sign-in mail address."
    const val NUMBER_NEEDED = "Enter the number of the SIM in their phone."

    /** AL21: why the step cannot go yet (the first problem), or null. [row] null: a new receiver ([user] typed). */
    fun receiverProblem(step: ReceiverStep, row: ReceiverRow?, user: String, number: String, reason: String): String? = when {
        row != null && step !in receiverSteps(row) -> "Nothing to do here on the phone."
        step == ReceiverStep.ADD && (row?.user ?: user.trim()).isEmpty() -> USER_NEEDED
        step == ReceiverStep.ADD && number.trim().none(Char::isDigit) -> NUMBER_NEEDED
        step == ReceiverStep.REMOVE && row == null -> "Nothing to do here on the phone."
        else -> Presence.reasonProblem(reason)
    }

    /** AL21: the fields of one step, or null when it may not be sent. The server checks the person and the number again. */
    fun receiverArgs(step: ReceiverStep, row: ReceiverRow?, user: String, number: String, reason: String, requestId: String): Map<String, String?>? {
        if (receiverProblem(step, row, user, number, reason) != null) return null
        return when (step) {
            ReceiverStep.ADD -> mapOf("user" to (row?.user ?: user.trim()), "number" to number.trim(), "reason" to reason.trim(), "request_id" to requestId)
            ReceiverStep.REMOVE -> mapOf("receiver" to row!!.name, "reason" to reason.trim(), "request_id" to requestId)
        }
    }

    /** One request ID per step, receiver (or typed person), number and reason: a retry is the same request. */
    fun receiverKey(step: ReceiverStep, row: ReceiverRow?, user: String, number: String, reason: String): String =
        listOf("receiver", step.name, row?.name ?: user.trim(), number.trim(), reason.trim()).joinToString("\n")

    const val SWITCHED_ON = "Switched on."

    /** AL22: the answer of a step in words; [ok] false when it cannot be read as done. [again]: "Switch on again". */
    fun receiverResult(step: ReceiverStep, fields: Map<String, String?>, again: Boolean = false): Pair<Boolean, String> = when (fields["code"]) {
        "done" -> if (step == ReceiverStep.ADD && again) true to SWITCHED_ON else true to (step.done + (fields["number"]?.let { " " + numberEnding(it) + "." }?.takeIf { "No number" !in it }.orEmpty()))
        "nothing_to_do" -> true to "It was already switched off."
        else -> false to "The answer could not be read. Read the list again."
    }

    /** AL23: the plain sentence for a refused receiver step. */
    fun receiverRefusal(code: String?): String? = when (code) {
        "not_available" -> "Number checks are not switched on."
        "not_allowed" -> "Only the admin sets up receivers."
        "reason_needed" -> Presence.REASON_SHORT
        "not_found" -> "This receiver is no longer in the list. Read the list again."
        "receiver_user_invalid" -> "Nobody has this sign-in mail address. Check it and try again."
        "receiver_number_invalid" -> "This number is not accepted. Check it, with the country code, and try again."
        "receiver_no_phone" -> "This person has no key phone yet. They sign in on their own phone first."
        "receiver_not_android" -> "Their key phone is not an Android phone. A receiver must be an Android phone."
        "receiver_limit" -> "The most receiver phones are already set up. Switch one off first."
        // b88: two codes of S6's final PR (#318) that had no sentence yet.
        "receiver_number_taken" -> "Another receiver already has this number, switched on or off. Switch that one on again, or check the number."
        "receiver_changed_meanwhile" -> "Someone changed the receivers at the same moment, so nothing was changed. Read the list again, then try once more."
        "phone_only", "apple_pay_limit", "no_check_in", "away_today", "key_suspended" -> refusal(PhoneStep.LIFT, code)
        else -> Requests.sentence(code)
    }

    /** AL8: the list sends the record's own words; the receiver's check-in sends `testing`/`confirmed`. Both are read. */
    fun receiverState(text: String?): ReceiverState = when (text) {
        "Waiting for its test message", "testing" -> ReceiverState.TESTING
        "Confirmed", "confirmed" -> ReceiverState.CONFIRMED
        else -> ReceiverState.UNKNOWN
    }

    /** AL8: the receiver's state in words with its tone; switched off first. */
    fun stateWords(row: ReceiverRow): Pair<Tone, String> = when {
        !row.enabled -> Tone.PLAIN to "Switched off"
        row.state == ReceiverState.TESTING -> Tone.WAITING to "Testing: send the test message"
        row.state == ReceiverState.CONFIRMED -> Tone.GOOD to "In use"
        else -> Tone.CARE to "State not known. Read the list again."
    }

    /** AL9: only the last four digits are shown. */
    fun numberEnding(number: String?): String {
        val digits = number.orEmpty().filter(Char::isDigit)
        return if (digits.length < 4) "No number" else "Number ending ${digits.takeLast(4)}"
    }

    /** The battery in words: "Battery 45 %, charging"; null when the phone has not said. */
    fun batteryWords(row: ReceiverRow): String? = row.batteryPct?.let { pct ->
        "Battery $pct %" + when (row.charging) {
            true -> ", charging"
            false -> ", not charging"
            null -> ""
        }
    }

    /** AL10: the test message is offered only to a receiver that is on and waits for it. */
    fun canTest(row: ReceiverRow): Boolean = row.enabled && row.state == ReceiverState.TESTING

    /** AL11: the line above the list. */
    /** How many receivers are on and confirmed. */
    fun inUse(receivers: Receivers): Int = receivers.items.count { it.enabled && it.state == ReceiverState.CONFIRMED }

    fun header(receivers: Receivers): String {
        val inUse = inUse(receivers)
        if (inUse == 0) return NOBODY_CAN_VERIFY
        val phones = if (inUse == 1) "receiver phone is" else "receiver phones are"
        return if (receivers.limit > 0) "$inUse of ${receivers.limit} $phones in use." else "$inUse $phones in use."
    }

    private val NUMBER = Regex("\\+?\\d{6,15}")

    /** AL12: the test message's answer; null when it cannot be used. Nothing trimmed or changed. */
    fun testMessage(fields: Map<String, String?>): TestMessage? {
        val to = fields["to"]?.takeIf { NUMBER.matches(it) } ?: return null
        val text = fields["text"]?.takeIf { it.isNotBlank() } ?: return null
        return TestMessage(to, text)
    }

    /** AL13: why a list cannot be shown, in words; null when it was answered. */
    fun listProblem(reply: Reply): String? {
        if (reply is Reply.Answer && reply.status !in 200..299) {
            when (reply.fields["code"]) {
                "not_available" -> return "Number checks are not switched on."
                "phone_only" -> return "Open this on your key phone."
                "not_allowed" -> return "Only the admin sees this list."
            }
        }
        return HrRead.why(reply)?.sentence
    }

    /** AL14: the plain sentence of a refused test message; null for a code this app does not know. */
    fun testRefusal(code: String?): String? = when (code) {
        "not_allowed" -> "Only the admin sets up receivers."
        "not_found" -> "This receiver is gone or switched off. Read the list again."
        "receiver_confirmed" -> "This receiver is already in use. Read the list again."
        "not_available" -> "Number checks are not switched on."
        else -> null
    }

    /** AL15: the fields of a block, or null when it may not be sent. The reason is counted as for an away-day decision. */
    fun blockArgs(phone: FacePhoneRow, reason: String, requestId: String): Map<String, String?>? {
        val user = phone.user ?: return null
        if (Presence.reasonProblem(reason) != null) return null
        return mapOf("user" to user, "reason" to reason.trim(), "request_id" to requestId)
    }

    /** One request ID per person and reason: a retry is the same request. */
    fun blockKey(phone: FacePhoneRow, reason: String): String = listOf("block", phone.user.orEmpty(), reason.trim()).joinToString("\n")

    private fun stepLine(name: String, step: Map<String, Any?>?): BlockLine {
        val outcome = step?.get("outcome") as? String
        return when (name to outcome) {
            "face_phones" to "done" -> BlockLine(true, "The face part is removed from their phones.")
            "face_phones" to "nothing_to_do" -> BlockLine(true, "None of their phones had the face part.")
            "face_phones" to "failed" -> BlockLine(false, "Some of their phones could not be changed. Remove them one by one in this list.")
            "phone_key" to "done" -> BlockLine(true, "Their phone key is stopped.")
            "phone_key" to "nothing_to_do" -> BlockLine(true, "Their phone key was already stopped.")
            "phone_key" to "failed" -> BlockLine(false, "Their phone key could not be stopped: the login service did not answer. Tell the technical team.")
            "sessions" to "done" -> BlockLine(true, "They are signed out everywhere.")
            "sessions" to "nothing_to_do" -> BlockLine(true, "They were not signed in anywhere.")
            "sessions" to "failed" -> BlockLine(false, if (step?.get("ended_here") == true) "They are signed out of the company system, but the login service did not answer. Tell the technical team." else "They could not be signed out. Tell the technical team.")
            else -> BlockLine(false, "The result of one step could not be read. Read the list again.")
        }
    }

    /** AL16: `person_block`'s answer ([steps] nested); a step that cannot be read counts as failed, never as done. */
    fun blockResult(code: String?, steps: Any?): BlockResult {
        val map = (steps as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value }
        val lines = listOf("face_phones", "phone_key", "sessions").map { name ->
            stepLine(name, (map?.get(name) as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value })
        }
        return BlockResult(code != "done" || lines.any { !it.ok }, lines)
    }

    /** AL17: the plain sentence for a refused block. */
    fun blockRefusal(code: String?): String? = when (code) {
        "not_allowed" -> "Only the admin can do this."
        "own_request" -> "You cannot block yourself. Another admin must do it."
        // Recheck of #362 (b113): the owner's accounts are blocked by the owner only.
        "owner_only" -> "This is the owner's account. Only the owner can block it."
        "reason_needed" -> Presence.REASON_SHORT
        "not_found" -> "This person was not found. Read the list again."
        "last_admin" -> "They are the last admin with the app. Add another admin first."
        "signin_service_error" -> "The login service could not be checked, so nothing was changed. Try again later."
        "phone_only", "apple_pay_limit", "no_check_in", "away_today", "key_suspended", "in_progress" -> refusal(PhoneStep.LIFT, code)
        else -> Requests.sentence(code)
    }
}
