package com.example.erp.core

import java.time.LocalDateTime

/*
 * A settings change started on a computer and confirmed on the key phone (P364; the owner and the MD, 22 December 2026;
 * API.md `computer_change`, `computer_change_stop`, `admin_setting_set` with `computer_request`). The computer shows a
 * QR code with a one-time ID, never a value. The phone reads the change under that ID with its own sign-in, shows it, and
 * sends the signed call of every settings change with exactly what it showed. The server decides everything again.
 *
 * Path table (one test per row in ComputerChangeTest, named by its number):
 *
 * | #   | Part                  | Valid row                                                | Invalid row / edge                                    |
 * |-----|-----------------------|----------------------------------------------------------|-------------------------------------------------------|
 * | CC1 | the code              | `ERP-CHANGE:1:` and the 22 characters of 128 random bits | another version, a sign-in code, a web address, too   |
 * |     |                       |                                                          | short or long, anything before or after: null         |
 * | CC2 | the server has it     | a contract in [CONTRACTS], or one this app does not know | a known contract without it, or none: no row in More  |
 * | CC3 | the change read       | every field; an empty value is said as its default, a    | a field missing, no time, another ID: null            |
 * |     |                       | default of several items as in the settings list         |                                                       |
 * | CC4 | what is signed        | page, key, value, before, reason, computer_request as    | (`request_id` joins them once signed)                 |
 * |     |                       | read, not trimmed or joined                              |                                                       |
 * | CC5 | a refusal             | the agreed sentence of its code, else the app's for a    | an unknown code: the server's own sentence            |
 * |     |                       | settings change; the server's for a late or missing      |                                                       |
 * |     |                       | signature                                                |                                                       |
 * | CC6 | no clear answer       | no connection, a server failure, 429, still being done:  | not safe, signed out, a refusal: not asked again      |
 * |     | ([lost])              | asked again with the same request ID                     |                                                       |
 * | CC7 | never kept to send    | `resends` false with `computer_request`                  | a settings change of the phone itself: kept as before |
 * |     | later                 |                                                          |                                                       |
 * | CC8 | "Not me"              | done: [STOPPED]; no clear answer: asked again            | already saved or unknown: [GONE]                      |
 * | CC9 | when it was started   | both times; the sign-in of another day with its date     |                                                       |
 */

/** The change as the server holds it: [setting] with the value before, [value] the new one, both exactly as sent; [expiresInS]: how long its code still works. */
data class ComputerChange(
    val id: String, val setting: AdminSetting, val value: String, val reason: String, val startedAt: LocalDateTime, val signedInAt: LocalDateTime, val expiresInS: Long,
) {
    /** One value as it stands, line by line: two different values never read the same. Empty: what applies then. */
    fun words(text: String): String = text.ifBlank { AdminPhone.valueWords(setting, "") }

    /** CC9. The computer's own times (the site's clock); a sign-in of another day says its date. */
    val started: String
        get() {
            val signedIn = if (signedInAt.toLocalDate() == startedAt.toLocalDate()) Format.time(signedInAt) else Format.dayTime(signedInAt)
            return "You started this at ${Format.time(startedAt)} on the computer where you signed in at $signedIn. If this was not you, tap Not me."
        }

    /** CC4. */
    val args: Map<String, String?>
        get() = mapOf("page" to setting.page, "key" to setting.key, "value" to value, "before" to setting.value, "reason" to reason, ComputerChanges.REQUEST to id)
}

/** CC8: what "Not me" came to; [again]: no clear answer, the same request goes again. */
data class NotMeSaid(val done: Boolean, val words: String, val again: Boolean = false)

object ComputerChanges {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."
    const val READ = HR + "computer_change"
    const val STOP = HR + "computer_change_stop"

    /** The argument of `admin_setting_set` that names the computer's change. */
    const val REQUEST = "computer_request"

    const val TITLE = "Confirm a change from the computer"
    const val QUESTION = "Change this setting?"
    const val CONFIRM = "Confirm with fingerprint"
    const val NOT_ME = "Not me"
    const val END_OTHERS = "End all other sign-ins"
    const val NOT_A_CHANGE = "This is not a code for a change. On the computer, open the settings page and press Show the code."
    const val NO_SIGNAL = "This needs signal. Nothing was changed. Do it again where there is signal."
    const val NO_ANSWER_YET = "No answer yet. The app asks again by itself. The computer also shows if it was saved."
    /** In its place once the code's time is over and the page no longer asks by itself (owner, 25 December 2026). */
    const val NO_ANSWER_LEFT = "No answer yet. Look on the computer if it was saved, or tap Try again."
    const val STOPPED = "Stopped. Nothing was changed. Someone may be using your computer sign-in."
    const val GONE = "This code does not work any more. Nothing new was changed. Show a new code on the computer."
    const val NOT_YOURS = "Another person's account started this change. You cannot confirm it. Nothing was changed."
    const val SIGNED_OUT = "The computer was signed out, so nothing was changed. Sign in there and start again."

    private val CODE = Regex("ERP-CHANGE:1:([A-Za-z0-9_-]{22})")

    /** CC1: the change's ID out of the text of a QR code, or null: not a code for a change. */
    fun id(text: String): String? = CODE.matchEntire(text)?.groupValues?.get(1)

    /** CC2: P364's server part (22 December 2026) and every contract of the owner's main since that has it. */
    val CONTRACTS = setOf("89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "f23f9c9640d5", "dae1d1feaab7", "5d0e217dae26", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    fun server(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    /** CC3: `computer_change`'s answer for [id]; null when it cannot be read whole. [default]: its `default`, a list as a list. */
    fun read(id: String, fields: Map<String, String?>, default: Any? = fields["default"]): ComputerChange? {
        fun text(key: String) = fields[key]?.takeIf { it.isNotBlank() }
        if (fields["change"] != id) return null
        return ComputerChange(
            id,
            AdminSetting(
                page = text("page") ?: return null, key = text("key") ?: return null, label = text("label") ?: return null,
                value = fields["before"] ?: return null, default = AdminPhone.shown(default) as? String ?: return null, range = text("range"), ownerOnly = false, mayChange = true, list = false,
            ),
            value = fields["value"] ?: return null, reason = text("reason") ?: return null,
            startedAt = Attendance.time(fields["started_at"]) ?: return null, signedInAt = Attendance.time(fields["computer_signed_in_at"]) ?: return null,
            expiresInS = fields["expires_in_s"]?.toLongOrNull() ?: return null,
        )
    }

    /** Why the change could not be read, in words; null: it was answered. */
    fun problem(reply: Reply): String? = when {
        reply is Reply.NoConnection -> NO_SIGNAL
        reply is Reply.Answer && reply.status in 400..499 && reply.status != 401 && reply.fields["code"] != null -> refusal(reply.fields["code"], readable(reply.message))
        else -> null
    } ?: AdminLists.listProblem(reply)

    /** CC5: the sentence of a refusal; [said]: the server's own. */
    fun refusal(code: String?, said: String?): String? = when (code) {
        "change_gone" -> GONE
        "change_not_yours" -> NOT_YOURS
        "computer_signed_out" -> SIGNED_OUT
        // The app's own words for these are about an approval or another person's roles; the server's fit this change.
        "decision_too_old", SignedDecision.EXPIRED_CODE, "signature_needed", "owner_only" -> said
        else -> null
    } ?: AdminPhone.refusal(code) ?: said

    /** CC6: nobody can tell from this answer whether it was done, or it was not taken for now: the same request goes again. */
    fun lost(result: SaveResult, code: String?): Boolean = !result.unsafe &&
        (result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED || result.slowDown || code in setOf("in_progress", SignedDecision.BUSY, SignedDecision.USED))

    /** What every signed step says that is over without a clear answer. */
    const val TOO_LATE = "The time is over. Look at the list to see what counts now." // the owner agreed, 8125947916; the MD's word is asked

    /** Given before the server looks at the request ID (its checks of every request), or by the phone itself. `key_suspended` too, whose words say nothing of the change. */
    private val BEFORE_THE_CALL = setOf("not_signed_in", "admin_paused", "admin_not_confirmed", "owner_record_unreadable", SignedDecision.NOT_SIGNED_CODE) +
        // Some calls (personal records) check the phone and its signature first too (presence.py `guard`).
        setOf("server_only", "phone_only", "phone_not_confirmed", "signature_needed", "signature_invalid", "signature_mismatch", "key_check_unavailable", "no_check_in")

    /**
     * CC6: after a try whose answer was lost, this refusal does not tell whether that try was carried out. A refusal of the call
     * itself does: under the same request ID the server first gives the answer of one that was done (request_log.py `once`).
     */
    fun unsure(result: SaveResult, code: String?): Boolean = !result.coded || code in BEFORE_THE_CALL

    /** CC8. */
    fun notMe(result: SaveResult, code: String?): NotMeSaid = when {
        result.outcome == Outcome.SAVED && result.fields["code"] == "done" -> NotMeSaid(true, STOPPED)
        result.outcome == Outcome.SAVED || lost(result, code) -> NotMeSaid(false, NO_ANSWER_YET, again = true)
        else -> NotMeSaid(false, refusal(code, result.said) ?: result.sentence)
    }
}
