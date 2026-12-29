package com.example.erp.core

import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId

/*
 * "Mailboxes" (owner and MD, 27 December 2026; the server's `custom_hr/mailbox_access.py` and `mailbox_left.py`): the HR Head
 * sees who may open a mailbox that is not their own, opens one for a person (a shared one, one of somebody who has left, or
 * one in an emergency), makes a leaver's opening longer, and closes. Of the mail itself nothing is shown. The server decides
 * everything again at each call; what it offers here (`may_decide`, `may_extend`, the readers' marks) is its own rule.
 * Not read here: changed own mailboxes, new groups, and the message to the person (`changes`, `new_shared`, `messages`).
 *
 * Path table (one test per row in MailboxesTest, named by its number):
 *
 * | #    | Part              | Valid row                                                  | Invalid row / edge                                  |
 * |------|-------------------|------------------------------------------------------------|-----------------------------------------------------|
 * | MA1  | the list          | `open`, `mailboxes`, `readers`                             | one of them missing: null; a row without what it    |
 * |      |                   |                                                            | must have, or of an unknown kind: left out and said |
 * | MA2  | times             | seconds, shown in the site's time zone                     | no zone or no time: "It closes by itself."          |
 * | MA3  | a row's words     | the agreed sentence of its kind; one week before the end   | "Extend it" is only said where it can be done       |
 * |      |                   | the longer one                                             |                                                     |
 * | MA4  | which mailbox     | one this person decides about (`may_decide`); for the      | shown with the reason, and cannot be chosen         |
 * |      |                   | owner also one an HR Head may read (`owner_may`)           | the signed-in person's own: left out                |
 * | MA5  | who opens it      | only a reader marked for that kind (`shared`, `personal`)  | the caller and administrators come unmarked; the    |
 * |      |                   |                                                            | mailbox's own person is left out                    |
 * | MA6  | how long          | the list's `hours` and `left_days`, never a fixed number   | a damaged number: "It closes by itself."            |
 * | MA7  | what is sent      | shared: no reason; left: reason and the tick; emergency:   | `hold_back` is never sent                           |
 * |      |                   | reason and `emergency` 1, never the tick                   |                                                     |
 * | MA8  | a refusal         | each of the server's codes has its agreed sentence         | an unknown code: one general sentence, never the    |
 * |      |                   |                                                            | code; no name or address in any (a red sentence     |
 * |      |                   |                                                            | goes into a test build's report)                    |
 * |      | an opening done   | the answer's own end (`kind`, `until`)                     | none in the answer: no end is promised              |
 * |      | too late          |                                                            | an earlier try may stand: never "nothing changed"   |
 * | MA11 | who takes over    | for a leaver's mailbox: any reader marked `shared` whom    | "Nobody takes over" only where `may_decide` says     |
 * |      |                   | the caller may name, or nobody; it opens nothing           | yes; never the caller                               |
 * | MA9  | the second look   | the same mailbox, reader and lengths                       | anything else: nothing is signed                    |
 * | MA10 | never kept        | the four calls are signed and only sent while their page  | the list is not signed; none is kept on the phone   |
 * |      |                   | is open (SignedDecision.NOT_RESENT)                        |                                                     |
 */

/** `found`: open before the rule. */
enum class MailboxKind(val server: String) { SHARED("shared"), LEFT("left"), EMERGENCY("emergency"), FOUND("found") }

/**
 * Who opens what now. [reader]: a name, for `found` perhaps a mail address; [user]: the reader's account, null for `found` and
 * from an older server; [until] in seconds.
 */
data class OpenMailbox(
    val id: String, val address: String, val kind: MailboxKind, val whose: String?, val reader: String, val user: String?,
    val until: Long?, val mayExtend: Boolean, val endsSoon: Boolean,
) {
    /** Opened from one person's own mailbox. */
    val personal: Boolean get() = kind == MailboxKind.LEFT || kind == MailboxKind.EMERGENCY
}

/** A mailbox that could be opened. [whose]: the person, null for a shared one. */
data class MailboxChoice(val address: String, val whose: String?, val left: Boolean, val mayDecide: Boolean, val ownerDecides: Boolean) {
    /** What an opening of it is, by the list; the server decides it again. */
    val kind: MailboxKind get() = if (whose == null) MailboxKind.SHARED else if (left) MailboxKind.LEFT else MailboxKind.EMERGENCY
}

/** Who has a mailbox of their own. [shared], [personal]: may be chosen for that kind; [ownerMay]: an HR Head, whom the owner may choose for any. */
data class MailboxReader(val user: String, val name: String, val shared: Boolean, val personal: Boolean, val ownerMay: Boolean)

/** [owner]: the caller sees it as the owner; [hours], [leftDays]: null when not known; [unread]: a row could not be read. */
data class MailboxLists(
    val open: List<OpenMailbox>, val boxes: List<MailboxChoice>, val readers: List<MailboxReader>,
    val owner: Boolean, val hours: Int?, val leftDays: Int?, val unread: Boolean = false,
)

object Mailboxes {
    private const val ACCESS = "erpnext_drive_integrations.custom_hr.mailbox_access."
    private const val AFTER_LEAVING = "erpnext_drive_integrations.custom_hr.mailbox_left."
    const val LIST = ACCESS + "mailbox_list"
    const val OPEN = ACCESS + "mailbox_open"
    const val CLOSE = ACCESS + "mailbox_close"
    const val EXTEND = AFTER_LEAVING + "mailbox_extend"
    const val SUCCESSOR = AFTER_LEAVING + "mailbox_successor"

    /** Agreed (owner and MD, 27 December 2026), as every sentence below without a mark. */
    const val TITLE = "Mailboxes"
    const val NOTHING_OPEN = "Nobody opens another mailbox."
    const val OPEN_ONE = "Open a mailbox"
    const val WHICH = "Which mailbox?"
    const val WHO = "Who should open it?"
    const val IS_EMERGENCY = "It is an emergency"
    const val OPEN_IT = "Open"
    const val CLOSE_IT = "Close"
    const val EXTEND_IT = "Extend"
    const val CANCEL = "Cancel"
    const val DONE = "Done"
    const val CONFIRM = "Confirm" // the owner agreed, 8125947916; the MD's word is asked
    const val NOBODY_TAKES_OVER = "Nobody takes over" // the owner agreed, 8125947916; the MD's word is asked

    const val ROW = "See who can open another mailbox, and open or close one." // the owner agreed, 8125947916; the MD's word is asked
    const val READING = "Reading the list." // the owner agreed, 8125947916; the MD's word is asked
    const val UNREAD_ROW = "A part of the list could not be read." // the owner agreed, 8125947916; the MD's word is asked
    const val SHARED = "Shared mailbox" // the owner agreed, 8125947916; the MD's word is asked
    const val SEARCH = "Search a name or address" // the owner agreed, 8125947916; the MD's word is asked
    const val NO_MAILBOX = "No mailbox with this name." // the owner agreed, 8125947916; the MD's word is asked
    const val NO_PERSON = "No person with this name." // the owner agreed, 8125947916; the MD's word is asked
    const val NOBODY = "Nobody can be chosen for this mailbox." // the owner agreed, 8125947916; the MD's word is asked
    const val ONLY_OWNER = "Only the owner decides about this mailbox." // the owner agreed, 8125947916; the MD's word is asked
    const val NOT_HERE = "This mailbox cannot be opened." // the owner agreed, 8125947916; the MD's word is asked
    const val BY_ITSELF = "It closes by itself." // the owner agreed, 8125947916; the MD's word is asked
    const val CHANGED = "This has changed. Nothing was decided. Look at it again." // the owner agreed, 8125947916; the MD's word is asked
    const val GONE = "This mailbox is not open any more." // the owner agreed, 8125947916; the MD's word is asked
    const val NOT_FOUND = "This mailbox or this person was not found. Nothing was changed." // the owner agreed, 8125947916; the MD's word is asked
    /** Always these words: the page does not know whether an earlier try, whose answer was lost, was carried out. */
    const val TOO_LATE = ComputerChanges.TOO_LATE // the owner agreed, 8125947916; the MD's word is asked
    const val NOT_DONE = "This could not be done. Nothing was changed." // the owner agreed, 8125947916; the MD's word is asked
    const val SIGN_IN_SERVICE = "This could not be checked just now. Nothing was changed. Try again." // the owner agreed, 8125947916; the MD's word is asked
    const val SERVER_PERSON = "An administrator has to set this up first. Nothing was changed." // the owner agreed, 8125947916; the MD's word is asked

    /** The words while an open page asks again by itself, as on the other pages. */
    const val NO_ANSWER_YET = PersonalRecords.NO_ANSWER_YET

    private const val UNREADABLE = "The answer could not be read. Read the list again."

    /** Whole on a page: a name is never cut. */
    private fun name(text: String) = address(text)

    /** An address made safe, with places where a long one may go on in the next line: after the "@" and before a dot. */
    fun address(text: String): String = Inbox.clean(text).let { if ('@' in it) it.replace("@", "@\u200B").replace(".", "\u200B.") else it }

    /** MA2: "28-Dec-26, 10:15" at the site, wherever the phone is. */
    fun time(seconds: Long?, zone: ZoneId?): String? = at(seconds, zone)?.let { "${Format.date(it.toLocalDate())}, ${Format.time(it)}" }

    private fun at(seconds: Long?, zone: ZoneId?): LocalDateTime? =
        if (seconds == null || seconds <= 0 || zone == null) null else runCatching { LocalDateTime.ofInstant(Instant.ofEpochSecond(seconds), zone) }.getOrNull()

    /** MA3. */
    fun rowText(row: OpenMailbox, zone: ZoneId?): String {
        val reader = name(row.reader)
        val whose = name(row.whose.orEmpty())
        val until = time(row.until, zone)
        return when (row.kind) {
            MailboxKind.SHARED -> "$reader opens ${address(row.address)}"
            MailboxKind.FOUND -> "$reader could already open ${address(row.address)} before." // the owner agreed, 8125947916; the MD's word is asked
            MailboxKind.EMERGENCY ->
                if (until != null) "$reader reads $whose's mailbox until $until (emergency)"
                else "$reader reads $whose's mailbox (emergency). $BY_ITSELF" // the owner agreed, 8126263374; the MD's word is asked
            MailboxKind.LEFT -> when {
                until == null -> "$whose (left): $reader can read it. $BY_ITSELF" // the owner agreed, 8126263374; the MD's word is asked
                reminds(row) -> "$reader can read the mailbox of $whose, who has left, until $until. Extend it if $reader still needs it."
                else -> "$whose (left): $reader can read it until $until."
            }
        }
    }

    fun reminds(row: OpenMailbox): Boolean = row.kind == MailboxKind.LEFT && row.endsSoon && row.mayExtend

    /** Which mailbox it is, where the sentence only has the person's name: two people may have the same one. */
    fun mailbox(of: String): String = "Mailbox: ${address(of)}" // the owner agreed, 8125947916; the MD's word is asked

    /** Whose account it is: two people may have the same name. */
    fun reader(user: String): String = "For: ${address(user)}" // the owner agreed, 8125947916; the MD's word is asked

    // ---------- choosing ----------

    fun choiceTitle(box: MailboxChoice): String = box.whose?.let { "${name(it)}'s mailbox" } ?: SHARED // the owner agreed, 8125947916; the MD's word is asked

    /** The address, that the person has left, and why it cannot be chosen. */
    fun choiceText(list: MailboxLists, box: MailboxChoice): String = listOfNotNull(
        address(box.address), box.whose?.takeIf { box.left }?.let { "${name(it)} has left." }, // the owner agreed, 8125947916; the MD's word is asked
        if (offered(list, box)) null else if (box.ownerDecides && !list.owner) ONLY_OWNER else NOT_HERE,
    ).joinToString("\n")

    /** MA4. */
    fun offered(list: MailboxLists, box: MailboxChoice): Boolean = box.mayDecide || (list.owner && !box.ownerDecides && list.readers.any { it.ownerMay && fits(it, box) })

    private fun fits(reader: MailboxReader, box: MailboxChoice) = if (box.whose == null) reader.shared else reader.personal

    /** MA5. */
    fun readers(list: MailboxLists, box: MailboxChoice): List<MailboxReader> = list.readers.filter {
        fits(it, box) && mayBe(list, box, it)
    }

    private fun mayBe(list: MailboxLists, box: MailboxChoice, reader: MailboxReader) =
        (box.mayDecide || (list.owner && !box.ownerDecides && reader.ownerMay)) && !reader.user.equals(box.address, ignoreCase = true)

    /** MA11: whose address senders may be told. They read nothing, so an administrator may be named too (marked `shared`); never the caller (unmarked). */
    fun successors(list: MailboxLists, box: MailboxChoice): List<MailboxReader> = if (box.left) list.readers.filter { it.shared && mayBe(list, box, it) } else emptyList()

    /** MA4: nobody decides about their own mailbox. [me]: the signed-in person's user name; null while not known: the server refuses it. */
    fun withoutOwn(list: MailboxLists, me: String?): MailboxLists = if (me == null) list else list.copy(boxes = list.boxes.filterNot { it.address.equals(me.trim(), ignoreCase = true) })

    fun findMailbox(list: MailboxLists, typed: String): List<MailboxChoice> = list.boxes.filter { has(typed, it.address, it.whose) }

    fun findReader(readers: List<MailboxReader>, typed: String): List<MailboxReader> = readers.filter { has(typed, it.name, it.user) }

    private fun has(typed: String, vararg texts: String?) = typed.trim().let { word -> texts.any { it != null && it.contains(word, ignoreCase = true) } }

    // ---------- opening ----------

    /** MA6. */
    fun emergency(box: MailboxChoice, hours: Int?): String = "${name(box.whose.orEmpty())} still works here. Open it only in an emergency. ${after(hours)}"

    private fun after(hours: Int?) = if (hours == null) BY_ITSELF else "It closes by itself after ${if (hours == 1) "1 hour" else "$hours hours"}."

    fun why(box: MailboxChoice, reader: MailboxReader): String = name(box.whose.orEmpty()).let {
        if (box.left) "$it has left. Why does ${name(reader.name)} need this mailbox?" else "Why is it an emergency? $it will read this reason."
    }

    fun takesOver(box: MailboxChoice, reader: MailboxReader): String = name(box.whose.orEmpty()).let {
        "${name(reader.name)} takes over from $it. People who write to $it are told ${name(reader.name)}'s address."
    }

    // ---------- MA11: who takes over, as a step of its own; [who] null: nobody ----------

    fun whoTakesOver(box: MailboxChoice): String = "Who takes over from ${name(box.whose.orEmpty())}?" // the owner agreed, 8125947916; the MD's word is asked

    fun successorLine(box: MailboxChoice, who: MailboxReader?): String =
        if (who == null) NOBODY_TAKES_OVER else "People who write to ${name(box.whose.orEmpty())} will be told to write to ${name(who.name)}." // the owner agreed, 8125947916; the MD's word is asked

    /** The fingerprint question's line: whose mailbox it is, for "nobody" too. */
    fun successorSigns(box: MailboxChoice, who: MailboxReader?): String = signs(if (who == null) "${whoTakesOver(box)} $NOBODY_TAKES_OVER" else successorLine(box, who))

    fun successorArgs(box: MailboxChoice, who: MailboxReader?): Map<String, String?> = buildMap {
        put("mailbox", box.address)
        if (who != null) put("successor", who.user)
    }

    /** MA6: when a personal one closes, said before the fingerprint; null for a shared one, which stays open. [nowMs]: the server's time. */
    fun closes(box: MailboxChoice, list: MailboxLists, nowMs: Long, zone: ZoneId?): String? = when (box.kind) {
        MailboxKind.LEFT -> list.leftDays?.let { at(nowMs / 1000 + it * 86_400L, zone) }?.let { "It closes by itself on ${Format.date(it.toLocalDate())}." } ?: BY_ITSELF
        MailboxKind.EMERGENCY -> after(list.hours)
        else -> null
    }

    fun question(box: MailboxChoice, reader: MailboxReader): String =
        if (box.whose == null) "Let ${name(reader.name)} open ${address(box.address)} next to their own mailbox?"
        else "Let ${name(reader.name)} read ${name(box.whose)}'s mailbox?"

    fun closeQuestion(row: OpenMailbox): String = when (row.kind) {
        MailboxKind.SHARED, MailboxKind.FOUND -> "Close ${address(row.address)} for ${name(row.reader)}?"
        else -> "Close ${name(row.whose.orEmpty())}'s mailbox for ${name(row.reader)}?" // the owner agreed, 8125947916; the MD's word is asked
    }

    fun extendQuestion(row: OpenMailbox): String = "Why does ${name(row.reader)} still need this mailbox?"

    /** The fingerprint question's line: the page's question on one line, with the reason typed. */
    fun signs(question: String, reason: String? = null): String =
        question.replace("\u200B", "") + reason?.let { " Reason: ${Inbox.short(it)}" }.orEmpty()

    fun reason(text: String): String = "Reason: ${text.trim()}"

    /** Whether the tick "takes over" counts: only for a leaver's mailbox. The page, the fingerprint question's line and what is sent all ask here. */
    fun follows(box: MailboxChoice, ticked: Boolean): Boolean = box.kind == MailboxKind.LEFT && ticked

    /** The fingerprint question's line for opening: with who takes over, when that is sent. Before the reason, which may be long. */
    fun openSigns(box: MailboxChoice, reader: MailboxReader, reason: String, ticked: Boolean): String = signs(
        question(box, reader) + if (follows(box, ticked)) " ${takesOver(box, reader)}" else "", reason.takeIf { box.whose != null },
    )

    /** The fingerprint question's line for more time: whose mailbox it is comes first, its address where no person is named. */
    fun extendSigns(row: OpenMailbox, reason: String): String =
        signs("${row.whose?.let { "${name(it)}'s mailbox" } ?: mailbox(row.address)}. ${extendQuestion(row)}", reason)

    /** MA7. */
    fun openArgs(box: MailboxChoice, reader: MailboxReader, reason: String, successor: Boolean): Map<String, String?> = buildMap {
        put("mailbox", box.address)
        put("reader", reader.user)
        if (box.whose != null) put("reason", reason.trim())
        put("emergency", if (box.kind == MailboxKind.EMERGENCY) "1" else "0")
        put("successor", if (follows(box, successor)) "1" else "0")
    }

    fun closeArgs(row: OpenMailbox): Map<String, String?> = mapOf("id" to row.id)

    fun extendArgs(row: OpenMailbox, reason: String): Map<String, String?> = mapOf("id" to row.id, "reason" to reason.trim())

    /** One request ID for one decision: another person, another reason or another tick is another one. */
    fun key(method: String, args: Map<String, String?>): String = method + args.toSortedMap().entries.joinToString("") { "\n${it.key}\n${it.value}" }

    // ---------- MA9: the list read once more before the fingerprint; null: as it was ----------

    fun openMoved(was: MailboxLists, now: MailboxLists, box: MailboxChoice, reader: MailboxReader): String? =
        if (box in now.boxes && reader in readers(now, box) && now.hours == was.hours && now.leftDays == was.leftDays) null else CHANGED

    fun successorMoved(now: MailboxLists, box: MailboxChoice, who: MailboxReader?): String? =
        if (box in now.boxes && (if (who == null) box.mayDecide else who in successors(now, box))) null else CHANGED

    fun closeMoved(now: MailboxLists, row: OpenMailbox): String? {
        val same = now.open.firstOrNull { it.id == row.id } ?: return GONE
        return if (same.address == row.address && same.reader == row.reader && same.user == row.user && same.kind == row.kind) null else CHANGED
    }

    fun extendMoved(now: MailboxLists, row: OpenMailbox): String? {
        val same = now.open.firstOrNull { it.id == row.id } ?: return GONE
        return if (same.copy(endsSoon = row.endsSoon) == row) null else CHANGED
    }

    // ---------- answers ----------

    private fun done(fields: Map<String, String?>, words: String) = if (fields["code"] == "done") true to words else false to UNREADABLE

    /** The end is the one the server set, never the one said before the fingerprint: somebody may have come back or a setting changed. */
    fun opened(reader: MailboxReader, fields: Map<String, String?>, zone: ZoneId?): Pair<Boolean, String> {
        val until = fields["until"]?.trim()?.toLongOrNull()
        val ends = until != null || fields["kind"] == MailboxKind.LEFT.server || fields["kind"] == MailboxKind.EMERGENCY.server
        val end = if (!ends) "" else time(until, zone)?.let { " ${name(reader.name)} can read it until $it." } ?: " $BY_ITSELF"
        return done(fields, "Done. ${name(reader.name)} sees it next to their own mailbox in about a minute.$end")
    }

    fun successorSet(box: MailboxChoice, who: MailboxReader?, fields: Map<String, String?>): Pair<Boolean, String> =
        done(fields, "Done. ${successorLine(box, who)}${if (who == null) "." else ""}") // the owner agreed, 8126263374; the MD's word is asked

    fun closed(row: OpenMailbox, fields: Map<String, String?>): Pair<Boolean, String> = done(fields, "Closed. ${name(row.reader)} can no longer open it.")

    fun extended(row: OpenMailbox, fields: Map<String, String?>, zone: ZoneId?): Pair<Boolean, String> = done(
        fields, time(fields["until"]?.trim()?.toLongOrNull(), zone)?.let { "${name(row.reader)} can read it until $it." }
            ?: "${name(row.reader)} can read it. $BY_ITSELF", // the owner agreed, 8126263374; the MD's word is asked
    )

    /**
     * MA8: the server sends these as the bare code. True after a lost answer too: the server answers a repeated request ID with
     * its first answer before it looks at anything else. `mailbox_second_only` is about a step this page does not have: [NOT_DONE].
     */
    internal val REFUSALS: Map<String, String> = mapOf(
        "mailbox_hr_head_only" to "Only the HR Head decides this.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_no_hr_head" to "There is no HR Head yet. Ask the owner.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_two_roles" to "You are HR Head and administrator. Ask the owner to change one of the two.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_owner_decides" to ONLY_OWNER, // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_not_for_yourself" to "You cannot decide this for yourself. Ask another HR Head or the owner.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_reason" to "Please write why.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_still_here" to "This person still works here. It opens only in an emergency.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_open_already" to "This mailbox is already open for this person.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_own_already" to "This is already the person's own mailbox.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_reader_own" to "This person needs a mailbox of their own first.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_reader_admin" to "An administrator cannot open somebody's personal mailbox.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_of_the_owner" to NOT_HERE, // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_not_one_person" to NOT_HERE, // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_name_waits" to "A name or mail address was changed and the owner has not answered yet. Try again after that.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_not_longer" to "Only the mailbox of somebody who has left can stay open longer.", // the owner agreed, 8126357654; the MD's word is asked
        "mailbox_not_ready" to "This does not work at the moment. Try again in a few minutes.", // the owner agreed, 8126357654; the MD's word is asked
    ).mapValues { "${it.value} Nothing was changed." } + ("mailbox_second_only" to NOT_DONE)

    /** Refused only for its time: an earlier try of the same decision, whose answer was lost, may have been carried out. */
    private val LATE = SignedDecision.STALE_CODES + SignedDecision.EXPIRED_CODE

    /** The refusals of every approval that the app words as on its other pages. */
    private val AS_ELSEWHERE = setOf("no_check_in", "away_today", "key_suspended")

    /** Nothing is wrong with what was chosen, only the time: the page stays for another try. After every other refusal the list is read again. */
    fun stays(code: String?): Boolean = code == "mailbox_not_ready" || code == "signin_service_error"

    /** MA8: a refused step in words. [said]: the server's own sentence; [running]: the step was about one that is open. */
    fun refusal(code: String?, said: String?, running: Boolean = false): String {
        val words = said?.takeIf { ' ' in it.trim() }
        return when (code) {
            null, "server_only", "not_signed_in", "request_too_old", "phone_only", "phone_not_confirmed" -> words
            in REFUSALS -> REFUSALS[code]
            "signin_service_error" -> SIGN_IN_SERVICE
            "not_found" -> if (running) GONE else NOT_FOUND
            in LATE -> TOO_LATE
            in AS_ELSEWHERE -> AdminPhone.refusal(code)
            else -> SignedDecision.sentence(code)?.let { words ?: it } ?: Requests.sentence(code)
        } ?: NOT_DONE
    }

    /** MA8: why the list is not shown; null: no refusal with words of its own. */
    fun listRefusal(code: String?): String? = when (code) {
        "phone_only" -> "Open this on your key phone."
        "server_only" -> SERVER_PERSON
        "signin_service_error" -> SIGN_IN_SERVICE
        else -> REFUSALS[code]
    }?.let(::onlyRead)

    /** The agreed sentence of a refused step for a list that was only read: nobody tried a change, and one whose answer was lost may have been carried out. */
    internal fun onlyRead(words: String): String = words.replace(" Nothing was changed.", "")

    // ---------- MA1: the answer ----------

    /** `mailbox_list`'s lists as plain values; null when it is no such answer. */
    fun read(open: Any?, mailboxes: Any?, readers: Any?, decides: String?, hours: String?, leftDays: String?): MailboxLists? {
        val opened = open as? List<*> ?: return null
        val boxes = mailboxes as? List<*> ?: return null
        val people = readers as? List<*> ?: return null
        val list = MailboxLists(
            opened.mapNotNull(::openRow), boxes.mapNotNull(::choice), people.mapNotNull(::person), decides == "owner",
            // The settings' own limits.
            hours?.trim()?.toIntOrNull()?.takeIf { it in 1..72 }, leftDays?.trim()?.toIntOrNull()?.takeIf { it in 14..365 },
        )
        return list.copy(unread = list.open.size + list.boxes.size + list.readers.size < opened.size + boxes.size + people.size)
    }

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    private fun openRow(item: Any?): OpenMailbox? {
        val row = item as? Map<*, *> ?: return null
        val kind = MailboxKind.entries.firstOrNull { it.server == row["kind"] } ?: return null
        val whose = row.text("whose")
        if (whose == null && (kind == MailboxKind.LEFT || kind == MailboxKind.EMERGENCY)) return null
        return OpenMailbox(
            row.text("id") ?: return null, row.text("mailbox") ?: return null, kind, whose, row.text("name") ?: return null, row.text("user"),
            (row["until"] as? Number)?.toLong(), mayExtend = kind == MailboxKind.LEFT && row["may_extend"] == true, endsSoon = row["ends_soon"] == true,
        )
    }

    private fun choice(item: Any?): MailboxChoice? {
        val row = item as? Map<*, *> ?: return null
        val whose = when (row["kind"]) {
            "shared" -> null
            "personal" -> row.text("whose") ?: return null
            else -> return null
        }
        return MailboxChoice(row.text("address") ?: return null, whose, whose != null && row["left"] == true, row["may_decide"] == true, row["owner_decides"] == true)
    }

    private fun person(item: Any?): MailboxReader? {
        val row = item as? Map<*, *> ?: return null
        return MailboxReader(row.text("user") ?: return null, row.text("name") ?: return null, row["shared"] == true, row["personal"] == true, row["owner_may"] == true)
    }
}
