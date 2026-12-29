package com.example.erp.core

import java.time.LocalDateTime

/*
 * "Read one personal record" (owner, 27 December 2026; the server's `custom_hr/personal_api.py`): an administrator asked on
 * the computer to read one record and typed why. The HR Head (or the owner) sees the question on the key phone and answers
 * it with the fingerprint. A yes is for that one record, read only, for some minutes; it can be ended early, without a
 * fingerprint, since that only takes something away. The server decides everything again at each call. Windows and roles,
 * which the owner's answer also carries, stay on the computer and are not read here.
 *
 * Path table (one test per row in PersonalRecordsTest, named by its number):
 *
 * | #   | Part              | Valid row                                                  | Invalid row / edge                                  |
 * |-----|-------------------|------------------------------------------------------------|-----------------------------------------------------|
 * | OR1 | the list          | `waiting` and `open`, only the kind `record`               | no list: null; a row of another kind or state, or   |
 * |     |                   |                                                            | without what it must have: left out, never guessed, |
 * |     |                   |                                                            | and said: "could not be read", never "nobody asks"  |
 * | OR2 | whose record      | the name the server sends, cleaned as other names          | missing, null, blank, no text, a sign-in name: the  |
 * |     |                   |                                                            | page says that the name is not shown                |
 * |     |                   | `person_is`: why this person is not told, before the yes   | any other value, or no name: nothing                |
 * | OR3 | who asks          | the name; without a staff record the mail address, whole   | nothing sent: "An administrator"                    |
 * |     |                   | (owner, 28 December 2026)                                  |                                                     |
 * | OR4 | times             | with a blank or a "T" between day and time, with fractions | anything else: none                                 |
 * | OR5 | the minutes       | a whole number from 5 to 60 (the setting's own limits)     | anything else: nothing is said of the length        |
 * | OR6 | what is sent      | `case` and `approve` (`request_id` joins them once signed) | `hold_back` is never sent                           |
 * | OR7 | a refusal         | the server's agreed sentence, else the app's for its code  | a code without words, or an unknown one: the app's  |
 * |     |                   |                                                            | own sentence, never the code                        |
 * |     | too late          |                                                            | after a lost answer the yes may stand: the words    |
 * |     |                   |                                                            | never say that nothing was changed                  |
 * | OR8 | the answer        | yes with its end; no                                       | anything else: it could not be read                 |
 * | OR9 | the end           | ended; offered where `may_end` says so, else where `whose`  | no clear answer: asked again with the same ID; the  |
 * |     |                   | is named: a row somebody else answers comes without it     | server's no: this person cannot end it, or it is    |
 * |     |                   |                                                            | gone                                                |
 * | OR10| never kept        | the decision is signed and only sent while its page is     | the end is not signed; none of the three is kept    |
 * |     |                   | open (SignedDecision.NOT_RESENT)                           | on the phone                                        |
 * | OR11| the alert         | an approval of its own type: its Inbox row and its tap     | never the page of the other approvals               |
 * |     |                   | open this page (Approvals.lead)                            |                                                     |
 */

/** One question about one record. [name]: the case to send; [asker] and [whose] ready to show (null: no name to show); [until]: the end of an open one; [mayEnd]: the server's word, null from a server that does not send it; [personIs]: `left` or `asker`, else null. */
data class RecordRequest(
    val name: String, val asker: String?, val whose: String?, val type: String, val number: String,
    val reason: String?, val askedAt: LocalDateTime?, val until: LocalDateTime?, val mayEnd: Boolean? = null, val personIs: String? = null,
)

/** The questions this person answers and the records that can be read now. [minutes]: how long a yes lasts; null: not known. [unread]: a row could not be read. */
data class RecordRequests(val waiting: List<RecordRequest>, val open: List<RecordRequest>, val minutes: Int?, val unread: Boolean = false)

object PersonalRecords {
    private const val API = "erpnext_drive_integrations.custom_hr.personal_api."
    const val LIST = API + "owner_data_list"
    const val DECIDE = API + "owner_data_decide"
    const val END = API + "owner_data_end"

    /** Agreed (owner and MD, 27 December 2026), as the refusals of [AGREED]. */
    const val TITLE = "Read one personal record"

    const val ROW = "Answer who may read one record." // NEW TEXT, needs both words
    const val READING = "Reading the list." // NEW TEXT, needs both words
    const val NOBODY_ASKS = "No request waits for you." // NEW TEXT, needs both words
    const val UNREAD_ROW = "A request could not be read." // NEW TEXT, needs both words
    const val ANSWERED_THERE = "Answer this under More, Read one personal record." // both sides agree, 8126318061; the owner's and the MD's word is asked
    const val OPEN_NOW = "Allowed" // NEW TEXT, needs both words
    const val NO_NAME = "This record is about several people, or the name is not shown." // NEW TEXT, needs both words
    const val NO = "No" // NEW TEXT, needs both words
    const val END_NOW = "End it now" // NEW TEXT, needs both words
    const val END_YES = "End" // NEW TEXT, needs both words
    const val CHANGED = "This request has changed. Nothing was decided. Look at it again." // NEW TEXT, needs both words
    const val CLOSED = "Somebody has answered this request already, or it is over." // NEW TEXT, needs both words
    const val GONE = "This request is not there any more." // NEW TEXT, needs both words
    const val TOO_LATE = ComputerChanges.TOO_LATE // both sides agree, 8126318061; the owner's and the MD's word is asked
    const val CANNOT_END = "This request is not there any more, or you cannot end it." // NEW TEXT, needs both words
    const val ADMINISTRATOR = "An administrator cannot answer this. Nothing was changed." // both sides agree, 8126318061; the owner's and the MD's word is asked
    const val NOT_DONE = "This could not be done. Nothing was changed." // NEW TEXT, needs both words

    /** The words of the drawn fence while its page asks again. */
    const val NO_ANSWER_YET = "No answer yet. The app asks again by itself."

    private const val UNREADABLE = "The answer could not be read. Read the list again."

    private fun asker(row: RecordRequest, first: Boolean = true) = row.asker ?: if (first) "An administrator" else "an administrator" // both sides agree, 8126318061; the owner's and the MD's word is asked

    /** OR7. [asker]: as [RecordRequest.asker]. */
    fun askerGone(asker: String?): String = "${asker ?: "The person who asked"} is not an active administrator any more. Nothing was changed." // both sides agree, 8126318061; the owner's and the MD's word is asked

    /** "Salary Slip SAL-0001", made safe and whole: a long number is never cut on a page. */
    fun record(row: RecordRequest): String = "${Inbox.clean(row.type)} ${Inbox.clean(row.number)}"

    fun rowTitle(row: RecordRequest): String = "${asker(row)} asks. ${record(row)}" // NEW TEXT, needs both words

    fun rowText(row: RecordRequest): String = listOfNotNull(
        row.whose?.let { "About $it." }, // NEW TEXT, needs both words
        row.askedAt?.let { "Asked on ${Format.date(it.toLocalDate())} at ${Format.time(it)}." }, // NEW TEXT, needs both words
    ).joinToString(" ")

    fun question(row: RecordRequest): String = "${asker(row)} asks to read this record: ${record(row)}." // NEW TEXT, needs both words

    /** OR2: said before the fingerprint, on the question and on an open one. */
    fun about(row: RecordRequest): String = row.whose?.let { "This record is about $it." } ?: NO_NAME // NEW TEXT, needs both words

    /** OR2: why the person the record is about is not told, said before the yes; null: nothing to say. */
    fun notTold(row: RecordRequest): String? = when {
        row.whose == null -> null
        row.personIs == "left" -> "${row.whose} has left. They will not be told." // both sides agree, 8126318061; the owner's and the MD's word is asked
        row.personIs == "asker" -> "By the staff record, ${row.whose} is the same person as ${asker(row, first = false)}. Nobody will be told." // both sides agree, 8126318061; the owner's and the MD's word is asked
        else -> null
    }

    fun why(row: RecordRequest): String = "Why: ${row.reason.orEmpty()}" // NEW TEXT, needs both words

    /** OR5. */
    fun limits(minutes: Int?): String =
        "Read only, and only this one record. It ends by itself" + (if (minutes == null) "." else " after $minutes minutes.") // NEW TEXT, needs both words

    fun yes(row: RecordRequest): String = "Yes, let ${asker(row, first = false)} read it" // NEW TEXT, needs both words

    /** The fingerprint question's line: what is answered, and whose record it is or that its name is not shown; the reason, which may be long, last: some phones show the first lines only. */
    fun signs(row: RecordRequest, yes: Boolean): String {
        val what = "${asker(row, first = false)} read ${Inbox.short(row.type)} ${Inbox.short(row.number)}, " + (row.whose?.let { "about $it" } ?: "name not shown") // NEW TEXT, needs both words
        return if (yes) "Let $what.${notTold(row)?.let { " $it" }.orEmpty()} Reason: ${Inbox.short(row.reason.orEmpty())}" else "Do not let $what" // NEW TEXT, needs both words
    }

    fun openText(row: RecordRequest): String =
        "${asker(row)} can read it ${row.until?.let { "until ${Format.time(it)}" } ?: "now"}." // NEW TEXT, needs both words

    fun endQuestion(row: RecordRequest): String = "End it now? ${asker(row)} can no longer read this record." // NEW TEXT, needs both words

    /** OR1: `owner_data_list`'s lists as plain values; null when it is no such answer. */
    fun read(waiting: Any?, open: Any?, minutes: String?): RecordRequests? {
        val asked = waiting as? List<*> ?: return null
        val running = open as? List<*> ?: return null
        // Nobody answers a question whose reason is not there.
        val questions = asked.mapNotNull { row(it, "Waiting") }.filter { it.reason != null }
        val allowed = running.mapNotNull { row(it, "Open") }
        // A window stays on the computer; any other row that is not here was damaged.
        val windows = (asked + running).count { (it as? Map<*, *>)?.get("kind") == "window" }
        return RecordRequests(
            questions, allowed, minutes?.trim()?.toIntOrNull()?.takeIf { it in 5..60 },
            unread = questions.size + allowed.size + windows < asked.size + running.size,
        )
    }

    /** OR9: whether "End it now" is offered: the server says it (`may_end`); without its word only where [RecordRequest.whose] is named, which is null in a row that somebody else answers. */
    fun ends(row: RecordRequest): Boolean = row.mayEnd ?: (row.whose != null)

    private fun row(item: Any?, state: String): RecordRequest? {
        val fields = item as? Map<*, *> ?: return null
        fun text(key: String): String? = (fields[key] as? String)?.takeIf { it.isNotBlank() }
        if (fields["kind"] != "record" || fields["state"] != state) return null
        return RecordRequest(
            name = text("name") ?: return null, asker = asker(text("administrator_name")), whose = person(text("whose")),
            type = text("record_type") ?: return null, number = text("record_name") ?: return null,
            reason = text("reason"), askedAt = time(text("creation")), until = time(text("ends_at")), mayEnd = fields["may_end"] as? Boolean,
            personIs = text("person_is")?.takeIf { it in setOf("left", "asker") },
        )
    }

    /** OR3: the server sends the staff record's name, else the mail address: that one stands whole, so two of them are told apart. */
    private fun asker(name: String?): String? = name?.let(Inbox::clean)?.takeIf { '@' in it } ?: person(name)

    /** OR2, and a name of OR3: one safe line; an address is no name here. */
    private fun person(name: String?): String? = Format.person(name?.let(Inbox::short), null)

    /** OR4: the list writes a blank between day and time, the decision's answer a "T". */
    fun time(text: String?): LocalDateTime? = Attendance.time(text?.trim()?.replace('T', ' '))

    /** One request ID for one answer to one question. */
    fun key(row: RecordRequest, yes: Boolean): String = "record\n${row.name}\n${if (yes) 1 else 0}"

    fun endKey(row: RecordRequest): String = "record end\n${row.name}"

    /** OR6. */
    fun args(row: RecordRequest, yes: Boolean): Map<String, String?> = mapOf("case" to row.name, "approve" to if (yes) "1" else "0")

    fun endArgs(row: RecordRequest): Map<String, String?> = mapOf("case" to row.name)

    /** OR8: the decision's answer in words; false: it could not be read. */
    fun result(row: RecordRequest, fields: Map<String, String?>): Pair<Boolean, String> {
        val until = time(fields["until"])
        return when {
            fields["code"] == "done" && fields["state"] == "Open" && until != null -> true to "Done. ${asker(row)} can read this record until ${Format.time(until)}." // NEW TEXT, needs both words
            fields["code"] == "done" && fields["state"] == "Refused" -> true to "Done. ${asker(row)} cannot read this record." // NEW TEXT, needs both words
            else -> false to UNREADABLE
        }
    }

    /** OR9: what "End it now" came to ([NotMeSaid]: also a step that only takes away). [lostOne]: the answer of an earlier try was lost. */
    fun ended(row: RecordRequest, result: SaveResult, code: String?, lostOne: Boolean = false): NotMeSaid = when {
        result.outcome == Outcome.SAVED && result.fields["code"] == "done" && result.fields["state"] in setOf("Ended", "Refused") ->
            NotMeSaid(true, "Ended. ${asker(row)} can no longer read this record.") // NEW TEXT, needs both words
        result.outcome == Outcome.SAVED || ComputerChanges.lost(result, code) -> NotMeSaid(false, NO_ANSWER_YET, again = true)
        lostOne && ComputerChanges.unsure(result, code) -> NotMeSaid(false, TOO_LATE)
        code == "case_unknown" -> NotMeSaid(false, CANNOT_END)
        else -> NotMeSaid(false, refusal(code, result.said ?: result.sentence, row.asker))
    }

    /** The owner's agreed sentences, for an answer that carries only the code. */
    private val AGREED = mapOf(
        "hr_head_only" to "Only the HR Head can answer this. Nothing was changed.",
        "own_request" to "You cannot answer your own request. Nothing was changed.",
        "owner_only" to "Only the owner can do this. Nothing was changed.",
        "no_hr_head" to "There is no HR Head who can answer. Ask the owner to name one. Nothing was changed.",
        "phone_only" to "Do this in the phone app, with your fingerprint. Nothing was changed.",
        "phone_not_confirmed" to "Your phone is not set up for this yet. Nothing was changed.",
    )

    /** The codes that come without words: the message is only the code (API.md "The owner and the administrators"). */
    private val BARE = mapOf(
        "case_closed" to CLOSED, "case_unknown" to GONE, "record_not_found" to GONE, "administrator_unknown" to askerGone(null),
        "administrator_no_approval" to ADMINISTRATOR, "hold_not_ready" to NOT_DONE,
    )

    /** Refused only for its time: an earlier try of the same answer, whose answer was lost, may have been carried out. */
    private val LATE = SignedDecision.STALE_CODES + SignedDecision.EXPIRED_CODE

    /** The refusals of every approval that the app words as on its other pages. */
    private val AS_ELSEWHERE = setOf("no_check_in", "away_today", "key_suspended", "signin_service_error")

    /** After these the question is not this person's any more, or it is too late for this answer: back to the list, read again. */
    fun leaves(code: String?): Boolean = code in BARE.keys || code in LATE || code in setOf("hr_head_only", "own_request", "owner_only")

    /** OR7: the sentence of a refusal; [said]: the server's own, or the app's for the kind of answer; [asker]: as [RecordRequest.asker]. Never a code. */
    fun refusal(code: String?, said: String?, asker: String? = null): String {
        val words = said?.takeIf { ' ' in it.trim() }
        return when (code) {
            null, "server_only", "not_signed_in" -> words
            in AGREED.keys -> words ?: AGREED[code]
            "administrator_unknown" -> askerGone(asker)
            in BARE.keys -> BARE[code]
            in LATE -> TOO_LATE
            in AS_ELSEWHERE -> AdminPhone.refusal(code)
            else -> SignedDecision.sentence(code)?.let { words ?: it } ?: Requests.sentence(code)
        } ?: NOT_DONE
    }
}
