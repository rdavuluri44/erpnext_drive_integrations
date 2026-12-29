package com.example.erp.core

import java.time.LocalDateTime

/**
 * Inbox: what waits for a person's decision (plan of 28 November 2026, decided by the developer that day).
 *
 * The app shows two decisions, Approve and Reject, and a reason is offered but not required. What a rejection does
 * is the server's to say (the owner's answer of 28 November 2026): an attendance entry goes back to be corrected
 * and presented again; other approvals have the actions their workflow defines, and in some a rejection ends the
 * document. The real connection must show the actions the server gives for the item, not assume these two. A person who does
 * not decide now has two other ways (the developer's decision of 28 November 2026): delegate it, or be reminded
 * in 2 hours. There is no "decide later" with a date of one's own: an approval needs a decision.
 */
enum class ItemKind(val heading: String, val money: Boolean = false) {
    ATTENDANCE_VERIFY("Attendance to verify"),
    ATTENDANCE_APPROVE("Attendance to approve"),
    PURCHASE("Purchases", money = true),
    PAYMENT("Payments", money = true),
    LEAVE("Leave"),
}

/** One step of an item's trail: who did what, and when. */
data class Step(val who: String, val what: String, val at: LocalDateTime, val reason: String? = null)

/** One line of evidence. [unusual] says in words what is out of the ordinary about it, when something is. */
data class Line(val title: String, val text: String, val unusual: String? = null)

/** Someone rejected what I sent; it shows first so I see it. */
data class Rejection(val by: String, val at: LocalDateTime, val reason: String? = null)

enum class Decision(val done: String) { APPROVED("Approved"), REJECTED("Rejected") }

data class Item(
    val id: String,
    val kind: ItemKind,
    val title: String,
    /** Who sent it to me: role and name. */
    val from: String,
    val waitingSince: LocalDateTime,
    val deadline: LocalDateTime? = null,
    /** A plain decimal as the server sends it; shown the Indian way. */
    val amount: String? = null,
    val trail: List<Step> = emptyList(),
    val lines: List<Line> = emptyList(),
    /** I sent this myself, so I may not decide it. */
    val sentByMe: Boolean = false,
    val rejection: Rejection? = null,
    /** The server's mark of the version I am looking at. It goes back with a decision, so the server can refuse one made on an older version. */
    val modified: String = "",
    /** Someone delegated this to me: their role and name. I decide it; I cannot delegate it again. */
    val delegatedBy: String? = null,
    /** I delegated this to someone: their role and name. I can still decide it myself. */
    val delegatedTo: String? = null,
    val delegationReason: String? = null,
    /** The sender's number, as the server knows the person. A written name can change or repeat; this cannot. */
    val fromId: String? = null,
    /** An attendance sheet's workers, each reviewed on its own (see [Reviews]). Empty for everything else. */
    val entries: List<Entry> = emptyList(),
    /** The server's mark of this waiting thing, as in its alert: how an alert finds the thing it is about. */
    val mark: String? = null,
)

/** Something I decided, for "Decided by me". [since] says what became of it afterwards. */
/** [latest]: what became of it after my decision (presented again and decided), shown instead of my own decision. */
data class Decided(val item: Item, val decision: Decision, val at: LocalDateTime, val reason: String? = null, val since: String? = null, val latest: Decision? = null)

enum class SentState { WAITING, APPROVED, REJECTED }

/** Something I sent, for "Sent by me": who has it now and since when. */
data class Sent(
    val id: String,
    val title: String,
    val holder: String,
    val since: LocalDateTime,
    val state: SentState,
    val reason: String? = null,
)

/** What the server said to a decision. Nothing counts as decided until it said so. */
sealed interface DecisionResult {
    data class Done(val sentence: String) : DecisionResult

    /** Someone else decided first. */
    data class Taken(val by: String, val at: LocalDateTime, val decision: Decision) : DecisionResult

    /** The item changed since it was opened; the person looks again before deciding. */
    data object Changed : DecisionResult
    data object NotAllowed : DecisionResult
    data object NoConnection : DecisionResult
    data class Failed(val sentence: String) : DecisionResult
}

data class Section(val heading: String, val items: List<Item>)

object Inbox {
    const val MAX_REASON = 500
    private const val MAX_TITLE = 80

    /**
     * What cannot be seen, or looks blank: control and format characters (also those that turn text around), every
     * kind of space and line break, the Hangul and Braille blanks, the combining grapheme joiner and the variation
     * selectors. Plain steps on code points, no regular expression (PC and phone differ, E20).
     */
    private val BLANK_LOOKING = setOf(0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0x034F)

    private fun unseen(cp: Int): Boolean = when (Character.getType(cp)) {
        Character.CONTROL.toInt(), Character.FORMAT.toInt(), Character.SPACE_SEPARATOR.toInt(), Character.LINE_SEPARATOR.toInt(),
        Character.PARAGRAPH_SEPARATOR.toInt() -> true
        else -> Character.isWhitespace(cp) || cp in BLANK_LOOKING || cp in 0xFE00..0xFE0F || cp in 0xE0100..0xE01EF
    }


    private fun dueNow(item: Item, now: LocalDateTime) = item.deadline != null && !item.deadline.toLocalDate().isAfter(now.toLocalDate())

    /**
     * "Waiting for me" ([forMe]), in order: what is due today or already missed, then each kind with its oldest first, then what I delegated (someone else has it, I still
     * can decide it).
     */
    fun sections(items: List<Item>, now: LocalDateTime): List<Section> {
        val rest = forMe(items)
        val passed = rest.filter { it.delegatedTo != null }.sortedBy { it.waitingSince }
        val open = rest.filter { it.delegatedTo == null }
        val due = open.filter { dueNow(it, now) }.sortedBy { it.deadline }
        val byKind = ItemKind.entries.map { kind -> Section(kind.heading, open.filter { it.kind == kind && !dueNow(it, now) }.sortedBy { it.waitingSince }) }
        return (listOf(Section("Due today", due)) + byKind + Section("Delegated by you", passed))
            .filter { it.items.isNotEmpty() }
            .map { it.copy(heading = "${it.heading} (${it.items.size})") }
    }

    /**
     * "Waiting for me" holds only what others sent me (walk F6): what I sent, and what was rejected back to me, are
     * under "Sent by me".
     */
    fun forMe(items: List<Item>): List<Item> = items.filter { !it.sentByMe && it.rejection == null }

    /** The number on Inbox: exactly the items "Waiting for me" lists (walk F6). */
    fun count(items: List<Item>): Int = forMe(items).size

    /** I never decide what I sent myself, and what was rejected is mine to read, not to decide. */
    fun canDecide(item: Item): Boolean = !item.sentByMe && item.rejection == null && !amountUnreadable(item) && !workersMissing(item)

    /** R14: what an attendance sheet without its workers says (never a web pointer): read it again. */
    const val WORKERS_NOT_READ = "The workers of this sheet are not all read yet, so nothing can be decided. Read it again."

    /** An attendance sheet without its workers: there is nothing to look at, so nothing is decided as a whole. */
    fun workersMissing(item: Item): Boolean = item.entries.isEmpty() && (item.kind == ItemKind.ATTENDANCE_VERIFY || item.kind == ItemKind.ATTENDANCE_APPROVE)

    fun amount(item: Item): String? = item.amount?.let { runCatching { Money.rupeesExact(Money.parse(it)) }.getOrNull() }

    /**
     * The server sent an amount this app cannot read, or none for a payment or a purchase. Nobody signs an amount
     * they cannot see, and a title must not be able to stand in for a missing one.
     */
    fun amountUnreadable(item: Item): Boolean = if (item.amount == null) item.kind.money else amount(item) == null

    /**
     * What the fingerprint question says: the touch signs exactly this. The amount comes first and the title is one
     * short line, because the sender wrote the title: it must not be able to push the amount away or imitate one.
     */
    fun question(decision: Decision, item: Item): String =
        (if (decision == Decision.APPROVED) "Approve" else "Reject") + amount(item)?.let { " $it" }.orEmpty() + ": " + short(item.title)

    // At most this many combining marks after one character (Hindi needs 3: पढ़ें); more could draw over nearby lines.
    private const val MAX_MARKS = 3

    /** A text someone else wrote, made safe for the fingerprint question: one short line, no invisible characters. */
    fun short(text: String): String = cut(clean(text), MAX_TITLE)

    /** [short] without its cut, for a page with room: what must be read whole there. */
    fun clean(text: String): String {
        val out = StringBuilder()
        var gap = false
        // Combining marks after one base character: at most [MAX_MARKS], so a text cannot draw over the lines near it.
        var marks = 0
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            i += Character.charCount(cp)
            // 3.30 (b77): a zero-width joiner or non-joiner is kept only alone between two characters that are seen
            // (joined emoji, Indic half forms), so it can join them but never hide, add or move text; else it is a gap.
            if ((cp == ZWJ || cp == ZWNJ) && joins(text, i, out, gap)) {
                out.appendCodePoint(cp)
                continue
            }
            // A lone half of a surrogate pair is not a character: unseen.
            if (unseen(cp) || cp in 0xD800..0xDFFF) {
                gap = true
                continue
            }
            val type = Character.getType(cp)
            if (type == Character.NON_SPACING_MARK.toInt() || type == Character.ENCLOSING_MARK.toInt()) {
                if (gap || out.isEmpty() || marks >= MAX_MARKS) continue
                marks++
                out.appendCodePoint(cp)
                continue
            }
            if (gap && out.isNotEmpty()) out.append(' ')
            gap = false
            marks = 0
            out.appendCodePoint(cp)
        }
        return out.toString()
    }

    /** [text] at most [max] UTF-16 units, cut at a whole character: never half of a pair that makes one, never a joiner left at the end. */
    fun cut(text: String, max: Int): String {
        if (text.length <= max) return text
        return text.substring(0, if (Character.isHighSurrogate(text[max - 1])) max - 1 else max).trimEnd(ZWJ.toChar(), ZWNJ.toChar())
    }

    private const val ZWJ = 0x200D
    private const val ZWNJ = 0x200C

    /** A joiner at [next] in [text] stays: after a seen character (not a gap, not another joiner), before a seen base character. */
    private fun joins(text: String, next: Int, out: StringBuilder, gap: Boolean): Boolean {
        if (gap || out.isEmpty() || next >= text.length) return false
        val last = out.codePointBefore(out.length)
        if (last == ZWJ || last == ZWNJ) return false
        val after = text.codePointAt(next)
        val type = Character.getType(after)
        return !unseen(after) && after !in 0xD800..0xDFFF && type != Character.NON_SPACING_MARK.toInt() && type != Character.ENCLOSING_MARK.toInt()
    }

    fun rowLine(item: Item, now: LocalDateTime): String =
        listOfNotNull("From ${item.from}", "waiting ${Format.waiting(item.waitingSince, now)}", amount(item)).joinToString(" · ")

    /** The deadline in words, with how urgent it is; null when the item has none. */
    fun deadline(item: Item, now: LocalDateTime): Pair<Tone, String>? {
        val deadline = item.deadline ?: return null
        return when {
            now.isAfter(deadline) -> Tone.WRONG to "Was due ${Format.dateTime(deadline, now)}"
            deadline.toLocalDate() == now.toLocalDate() -> Tone.CARE to "Due ${Format.time(deadline)}"
            else -> Tone.PLAIN to "Due ${Format.dateTime(deadline, now)}"
        }
    }

    fun rejectionLine(rejection: Rejection, now: LocalDateTime): String =
        "Rejected by ${rejection.by}, ${Format.dateTime(rejection.at, now)}. " + (rejection.reason ?: "No reason given.")

    fun sentLine(sent: Sent, now: LocalDateTime): String = when (sent.state) {
        SentState.WAITING -> "With ${sent.holder} for ${Format.waiting(sent.since, now)}."
        SentState.APPROVED -> "Approved by ${sent.holder}, ${Format.dateTime(sent.since, now)}."
        SentState.REJECTED -> "Rejected by ${sent.holder}, ${Format.dateTime(sent.since, now)}. " + (sent.reason ?: "No reason given.")
    }

    /** The reason as it is sent: the quick choice, the person's own words, both, or nothing. One line, limited length. */
    fun reason(quick: String?, typed: String): String? =
        Mails.oneLine(listOfNotNull(quick, typed.trim().ifEmpty { null }).joinToString(": ")).take(MAX_REASON).ifEmpty { null }
}

/**
 * The real Inbox of Release 1 (MD, 1 December 2026; plan `inbox-plan.md`): what waits for the person, from the
 * server's `notifications.api.waiting`, and the one kind the server can open and decide on the phone, an attendance
 * entry (`custom_hr.api.entry`, `review`, `verify`). Every other kind opens on its own page in the app (OtherApprovals,
 * R12, and the app's own tools), never on the web. Nothing here is kept on the
 * phone, and no amount is read: no call gives one yet.
 *
 * Path table (one test per row in InboxTest):
 *
 * | Row | What happens                                               | The app                                                             |
 * |:----|:-----------------------------------------------------------|:--------------------------------------------------------------------|
 * | W1  | `waiting` answers its items                                | one row each, oldest first; a damaged row makes the list unreadable, never shorter |
 * | W2  | an attendance entry, `approval` or `verify`                | it opens on the phone ([Approvals.opensHere])                       |
 * | W3  | any other kind (payment, leave, exception, task, ...)      | what is known, in plain words; it stays in the list; never the web (MD, 13 Dec) |
 * | W4  | an alert's mark                                            | the row with that mark; none: "already decided, or no longer waits" |
 * | W5  | the app's own place for a document type ([Approvals.lead]) | `Presence Incident`: the Away-day incidents tool, never the web; `Field Attendance Exception`: the Attendance exceptions tool (AD3); `Field Attendance Entry`: Inbox; `Field Face Enrolment` (P290): Faces to check; anything else: none. The one rule for an Inbox row and a Cockpit card alike |
 * | B1  | `approval` and the server's `can_review`                   | Approve, Reject                                                     |
 * | B2  | `verify` and the server's `can_verify`                     | Verify, Flag (no Return)                                            |
 * | B3  | neither                                                    | no button: [Approvals.NOTHING_FOR_YOU] and "Read it again" (R10, no web pointer) |
 * | B4  | the entry came without a readable `revision`               | no button, only "Read it again": a decision names the version seen  |
 * | B5  | any decision                                               | offered only after "I have looked at everything above" (a rejection is final) |
 * | L1  | the entry's lines                                          | marked, machine, in, out, recorded, remarks; nothing else           |
 * | L2  | what is out of the ordinary                                | the engineer's flag and remark, no location, by hand or picked, the photo check, each with a warning |
 * | F1  | the fingerprint question                                   | the decision, the worker, the site's name, the day, the shift; a flag's remark, shortened; no hidden characters |
 * | F2  | the fields sent                                            | name, decision, revision, request_id; a remark only with Flag, or a reason with a Reject the server asked one for (A6) |
 * | F5  | P316: the optional "Why?" at Reject                        | `cause` (a server value) only with Reject and only to a server that takes it ([Exceptions.takesCause]); in the question as our words; the answer says closed or open |
 * | F3  | Flag without a remark, or longer than 2,000 characters     | not sent; the rule says why                                         |
 * | F4  | N26: a reason asked for a Reject, under 5 visible characters | not sent; Presence's rule sentence ([Presence.REASON_SHORT])       |
 * | A1  | accepted                                                   | the decision's own sentence; the ID is spent                        |
 * | A2  | no connection, a lost answer, signed out, a server failure | Saver's sentence; the ID is kept, so a retry is the same request    |
 * | A3  | 409 `in_progress`                                          | send again with the same ID                                         |
 * | A4  | `changed` (the entry changed since it was opened)          | look at it again; the ID is spent                                   |
 * | A5  | 403 / `not_allowed`                                        | not allowed; nothing decided                                        |
 * | A6  | `reason_needed`, `remarks_too_long`                        | the remark rule's sentence; on a Reject (N26, 5 Dec): a reason is typed here and the Reject goes again with it in `remarks` |
 * | A11 | N26 (5 Dec): `phone_only`, `sent_to_phone`, `no_check_in`, `away_today`, `key_suspended` on `review` or `hr_confirm` | the approval pages' fixed sentences ([OtherApprovals]); nothing decided; the ID is spent |
 * | A12 | IN-2 (the owner, 6 Dec): `review`'s codes `not_approver`, `own_record` (also a 403), `not_ready`, `attendance_exists`, `not_found`, `employee_inactive`, on `review` or `hr_confirm` (which never answers `reason_needed`) | each its own sentence; nothing decided; `not_ready`, `not_found`, `employee_inactive`: back to the list, read again |
 * | A7  | `return_off`, `decision_unknown`                           | update the app                                                      |
 * | A8  | `request_id_used`                                          | open it again; the ID is spent                                      |
 * | A9  | `request_id_mismatch`, `request_id_needed` (P157)          | Requests' plain sentence; the ID is spent: a new one next time      |
 * | A10 | a repeat (`repeated: true`, P157)                          | the first answer: the decision's own sentence, as A1                |
 * | H1  | a `waiting` item with reason `hr_confirm` (4.5, ead47fb)   | listed once, from `waiting` only: "Check-in to confirm", or "Check-out to confirm" for `checkout_only`, from the matching `hr_confirmations` row (the same `name` as the item's `docname`); the rows are never listed a second time; no matching row: "Attendance to confirm", nothing to decide here |
 * | H2  | a row and the server's `can_confirm`                       | Approve, Reject (`hr_confirm`); without it no button                |
 * | H3  | `hr_confirm`'s answer                                      | `checkout_confirmed` true: "Check-out confirmed."; false: kept approved, an exception opened |
 * | H4  | `not_for_hr`, `already_decided`                            | nothing decided now; back to the list, which is read again          |
 * | H5  | `hr_confirmations` cannot be read, `waiting` can           | the waiting rows, and "Check-ins waiting for HR could not be read." with its own Try again |
 * | L4  | `other_team_mark` (P159)                                   | "Marked from another team: waits for the PM."                       |
 * | L5  | `outside_zones` (P215, S8)                                 | "Outside every zone of the site." in place of "Checked in outside the site." |
 * | L3  | `captured_by_removed` (G4), `outside_fence`,               | "Marked by <`captured_by_name` (3.5), else the name in `sites[].supervisors[]`>, who no longer marks at this site.", else "Marked by someone who no longer marks here." (never the user ID); "Checked in outside the site."; "Checked out outside the site." |
 * |     | `checkout_outside_fence` (Q5)                              | HR's fingerprint question names the outside check-in and check-out |
 * | O1  | (removed 14 Dec, MD: everything in the app) an item never opens on the web; `path` is read and kept, never opened |
 * | PP1 | `phone_pending` (P183): `items` with mark, doctype, name, action (verify, approve, pay), about, version, pushed_at, from (qr, tablet) | mark, version and action read strictly, in the server's order (oldest first); a damaged row or an unknown action: the list is unreadable, never shorter; `from` null or unknown: no source, the row stays |
 * | PP2 | a `waiting` row whose mark `phone_pending` lists         | shown first in Waiting, in `phone_pending`'s order, with the chip "From your computer"; the rest as before |
 * | PP3 | its `version` differs from the version last shown for it, or (U1-a, 5 Dec) from its `pressed_version` | "This item changed; review it again." under the row and on the item's own page, above its buttons, by a row's tap and by an alert's, also at the first look for `pressed_version`; the version counts as shown once that page has loaded (deciding happens only on the open item, which is read live) |
 * | PP4 | never shown yet (or the same version) and `pressed_version` null or the same | no notice; a `pressed_version` that is not text, or blank: the list is unreadable |
 */
data class WaitingItem(
    /** The mark the alert carried: how a tap finds its thing. */
    val mark: String,
    /** Why it waits: `approval`, `verify` or (from before 1 Dec) `returned`. */
    val reason: String,
    val about: About?,
    val doctype: String,
    val name: String,
    val since: LocalDateTime?,
    val deadline: LocalDateTime?,
    /** The server's own place of the thing on its web (`/desk/...`, `team_tasks/inbox.py` `path()`), when it sends one. */
    val path: String? = null,
    /** H1: the matching row of `hr_confirmations` for an item with reason [Approvals.HR_REASON]; null otherwise. */
    val hr: HrRow? = null,
    /** The state the item was made for (`notifications` record `state`), when the row carries it; wording only (P230). */
    val state: String? = null,
    /** The `about` code as the server sent it (R12): set while [about] is null means a kind this app does not know. */
    val aboutCode: String? = null,
    /** The site it is about (`site`, the site's ID), when the server sends one: opened with it, never shown. */
    val site: String? = null,
)

/**
 * H1, H2: what `hr_confirmations` says of one row beside the entry: only the check-out waits, and whether I may decide.
 * [found] false: the list was read and has no row for me to decide (`not_allowed`, or `can_confirm` false).
 */
data class HrRow(val checkoutOnly: Boolean, val canConfirm: Boolean, val found: Boolean = true)

/**
 * PP1 (P183): one approval pressed on a computer (a `qr` or `tablet` session) and sent to this phone. [version] is the
 * document's version now; [pushedAt] when it was last sent; [from] where it was started. Decided with the usual calls.
 */
data class PhonePending(
    val mark: String,
    val doctype: String,
    val name: String,
    /** `verify`, `approve` or `pay`: what the person pressed on the computer. */
    val action: String,
    val about: About?,
    val version: String,
    val pushedAt: LocalDateTime?,
    /** `qr` or `tablet`; null: the server named no source, or one this app does not know. */
    val from: String?,
    /** U1-a: the version when the button was pressed on the computer; null for an item sent before the field existed. */
    val pressedVersion: String? = null,
)

/** The decisions on an attendance entry, each with the call it goes to and the word the server takes. */
enum class Verdict(val word: String, val server: String, val method: String) {
    APPROVE("Approve", "Approve", Approvals.REVIEW),
    REJECT("Reject", "Reject", Approvals.REVIEW),
    VERIFY("Verify", "Verify", Approvals.VERIFY),
    FLAG("Flag", "Flag", Approvals.VERIFY),

    /** H2: HR's or the admin's confirmation of a PM's own day away from the site (`hr_confirm`). */
    HR_APPROVE("Approve", "Approve", Approvals.HR_CONFIRM),
    HR_REJECT("Reject", "Reject", Approvals.HR_CONFIRM),
}

/**
 * What the person reads after a decision. [keepId]: a retry is the same request. [lookAgain]: read the entry anew.
 * [reason]: N26, the server asks a reason for this rejection: it is typed on the page and the rejection goes again.
 */
/** [kept] (S10, SD6): a signed decision kept on the phone, sent by itself: its ID stays, and no Try again is offered. */
/** [unknown] (b137): whether it was done is not known yet; the page asks `request_status` by itself, never a button first. [busy] (P319): another approver at that moment; the page sends the same request again by itself. [arrived] (P319): it reached the server; good news, no refusal. */
data class Said(val sentence: String, val done: Boolean, val keepId: Boolean = false, val lookAgain: Boolean = false, val web: Boolean = false, val reread: Boolean = false, val reason: Boolean = false, val kept: Boolean = false, val unknown: Boolean = false, val busy: Boolean = false, val arrived: Boolean = false)

object Approvals {
    const val WAITING = "erpnext_drive_integrations.notifications.api.waiting"
    const val ENTRY = "erpnext_drive_integrations.custom_hr.api.entry"
    const val REVIEW = "erpnext_drive_integrations.custom_hr.api.review"
    const val VERIFY = "erpnext_drive_integrations.custom_hr.api.verify"
    const val HR_CONFIRMATIONS = "erpnext_drive_integrations.custom_hr.api.hr_confirmations"
    const val HR_CONFIRM = "erpnext_drive_integrations.custom_hr.api.hr_confirm"

    /** P183: the approvals pressed on a computer and sent to this phone (GET, the key phone only). */
    const val PHONE_PENDING = "erpnext_drive_integrations.custom_hr.api.phone_pending"

    /** PP2: the chip on a row that came from the person's computer. */
    const val FROM_COMPUTER = "From your computer"

    /** PP3: the row's version moved on since the item was last shown here. */
    const val CHANGED_SINCE = "This item changed; review it again."
    private val PHONE_ACTIONS = setOf("verify", "approve", "pay")
    private val PHONE_FROM = setOf("qr", "tablet")

    /** H1: the reason of an `hr_confirmations` row; its mark is never an alert's (those are 32 hex digits). */
    const val HR_REASON = "hr_confirm"
    const val ATTENDANCE = "Field Attendance Entry"
    const val EXCEPTION = "Field Attendance Exception"

    /** P215 (S8): a new zone of a site waiting for the zone approver (`decide`, reason `approval`). */
    const val ZONE = "Field Site Zone"

    /** P290: a waiting first face registration, confirmed in Faces to check (`decide`, reason `approval`, about `face`). */
    const val FACE = "Field Face Enrolment"

    /** A question about one personal record (`decide`, reason `approval`, no kind), answered on its own page (core PersonalRecords). */
    const val PERSONAL_CASE = "Personal Data Case"

    /** The reason of a row left over from before 1 December, when entries could still be returned (P156). */
    const val RETURNED = "returned"

    /** A waiting list this long is not promised whole (the web's Inbox is cut at this many), so nothing is claimed about what else waits. */
    const val WAITING_LIMIT = 50

    /** R9: an entry returned before 1 Dec (old test data, the owner's 4.7); HR closes it, nothing is asked of the person. */
    const val RETURNED_HEADING = "Returned before 1 December"

    /** R9 (b125): such an entry's state word on its Inbox row: information, never "Needs fix". */
    const val RETURNED_WORD = "HR closes it"

    /**
     * b125: a row the person can act on, counted by the bar's Inbox number and the green card alike (one number per
     * thing). An entry returned before 1 December (R9) is listed as information only.
     */
    fun counted(item: WaitingItem): Boolean = item.reason != RETURNED
    private val MARK = Regex("[0-9a-f]{32}")
    private val HERE = setOf("approval", "verify", HR_REASON)
    private const val REMARK_SHOWN = 60

    /** A remark as the fingerprint question shows it: made safe ([Inbox.short]) and cut at [REMARK_SHOWN] characters. */
    fun shownRemark(remark: String): String = Inbox.short(remark).let { if (it.length > REMARK_SHOWN) Inbox.cut(it, REMARK_SHOWN).trimEnd() + "..." else it }

    /** A rejection's words (P159, 1 Dec): the site's project manager reviews the exception it opens. */
    const val REJECTED = "Rejected. The day is not counted. The project manager reviews it."

    /** B4: what the detail says when the entry came without the version a decision must name. */
    const val NO_VERSION = "This entry came without its version, so it cannot be decided now. Read it again."

    private fun Map<*, *>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** W1: `waiting`'s items, oldest first; null when the answer or any row cannot be read. */
    fun waiting(answer: Map<String, Any?>): List<WaitingItem>? {
        val rows = answer["items"] as? List<*> ?: return null
        return rows.map { row ->
            row as? Map<*, *> ?: return null
            WaitingItem(
                row.text("mark")?.takeIf { MARK.matches(it) } ?: return null, row.text("reason") ?: return null, About.of(row.text("about")),
                row.text("doctype") ?: return null, row.text("docname") ?: return null, Attendance.time(row.text("waiting_since")), Attendance.time(row.text("deadline")),
                row.text("path"), state = row.text("state"), aboutCode = row.text("about"), site = row.text("site"),
            )
        }.sortedBy { it.since ?: LocalDateTime.MAX }
    }

    /** PP1: `phone_pending`'s items in the server's order (oldest first); null when the answer or any row cannot be read. */
    fun phonePending(answer: Map<String, Any?>): List<PhonePending>? {
        val rows = answer["items"] as? List<*> ?: return null
        return rows.map { row ->
            row as? Map<*, *> ?: return null
            // U1-a: text or null; anything else, a blank text included, is a damaged row (fail closed).
            if (row["pressed_version"].let { it != null && (it !is String || it.isBlank()) }) return null
            PhonePending(
                row.text("mark")?.takeIf { MARK.matches(it) } ?: return null, row.text("doctype") ?: return null, row.text("name") ?: return null,
                row.text("action")?.takeIf { it in PHONE_ACTIONS } ?: return null, About.of(row.text("about")),
                row.text("version") ?: return null, Attendance.time(row.text("pushed_at")), row.text("from")?.takeIf { it in PHONE_FROM },
                row.text("pressed_version"),
            )
        }
    }

    /** PP2: the rows the computer sent first, in `phone_pending`'s order; then the rest in their own order. */
    fun fromComputer(items: List<WaitingItem>, pending: List<PhonePending>): List<WaitingItem> {
        val first = pending.mapNotNull { p -> items.firstOrNull { it.mark == p.mark } }.distinct()
        return first + items.filter { it !in first }
    }

    /**
     * PP3, PP4: the notice is due when the item was shown here before on another version, or (U1-a) when it changed
     * after the button was pressed on the computer: then also at the first look. A null `pressed_version` says nothing.
     */
    fun changedSince(pending: PhonePending, lastShown: String?): Boolean =
        (pending.pressedVersion != null && pending.pressedVersion != pending.version) || (lastShown != null && lastShown != pending.version)

    /** H1: `hr_confirmations`' rows (plain values), oldest first; null when the answer or any row cannot be read. */
    fun hrRows(rows: Any?): List<WaitingItem>? = (rows as? List<*>)?.map { row ->
        row as? Map<*, *> ?: return null
        val name = row.text("name") ?: return null
        fun yes(key: String) = row[key] == true || row[key] == 1 || row[key]?.toString() in setOf("1", "true")
        val checkoutOnly = yes("checkout_only")
        WaitingItem(
            "hr:$name", HR_REASON, About.ATTENDANCE, ATTENDANCE, name,
            Attendance.time(row.text(if (checkoutOnly) "check_out_time" else "check_in_time")), null, hr = HrRow(checkoutOnly, yes("can_confirm")),
        )
    }?.sortedBy { it.since ?: LocalDateTime.MAX }

    /** P173: an away-day incident is decided in the app's own tool (HR and the admin), never on the web. */
    const val PRESENCE = "Presence Incident"

    /** P184: a number the project manager verifies in person (reason `verify`); the Verify my number tool lists it. */
    const val NUMBER_CHECK = "Phone Number Check"

    /**
     * H1 (4.5, ead47fb): each `waiting` item with reason `hr_confirm` gets its matching `hr_confirmations` row (by name);
     * nothing else is added. [rows] null (not readable): the items stay without one, and cannot be decided here.
     */
    fun withHr(items: List<WaitingItem>, rows: List<WaitingItem>?): List<WaitingItem> = items.map { item ->
        if (item.reason != HR_REASON) item
        else item.copy(hr = rows?.let { read -> read.firstOrNull { it.name == item.name }?.hr ?: HrRow(checkoutOnly = false, canConfirm = false, found = false) })
    }

    /** W2, W3: only an attendance entry to approve or to verify (or, H1, to confirm) is opened and decided on the phone. */
    fun opensHere(item: WaitingItem): Boolean = item.doctype == ATTENDANCE && item.reason in HERE

    /** W5: the app's own place for a document type (an Inbox row's, a Cockpit card's); null when the app has none. */
    fun lead(doctype: String?): Lead? = when (doctype) {
        PRESENCE -> Lead.PRESENCE
        NUMBER_CHECK -> Lead.NUMBER
        EXCEPTION -> Lead.EXCEPTIONS
        ZONE -> Lead.ZONES
        FACE -> Lead.FACE_CHECKS
        PERSONAL_CASE -> Lead.READ_RECORD
        ATTENDANCE -> Lead.INBOX
        else -> null
    }

    /**
     * Whether the row waits for this person's fingerprint on the phone: an attendance entry to approve or to verify, a
     * day HR confirms and the server lets this person confirm, or one of the other approvals the phone opens. Not: an
     * entry returned before 1 December (HR closes it), an attendance exception or a phone sign-up (each on its own page),
     * an HR row this person cannot confirm, and an away-day incident (only HR decides it, with its own tool,
     * which Cockpit does not know about).
     */
    fun signedHere(item: WaitingItem): Boolean = when {
        item.reason == HR_REASON -> opensHere(item) && item.hr?.canConfirm == true
        // R12 (Opus review): a document without a kind opens here but may be refused for its amount, so it promises no fingerprint.
        else -> opensHere(item) || (OtherApprovals.opensHere(item) && !OtherApprovals.generic(item)) || TeamDecisions.isTeam(item)
    }

    /** W4: the row an alert's mark stands for. */
    fun find(items: List<WaitingItem>, mark: String): WaitingItem? = items.firstOrNull { it.mark == mark }

    /** What a row is, in the app's own words. [presenceTool]: this person has the tool that decides away-day incidents; [numberTool]: the one that confirms numbers. */
    fun heading(item: WaitingItem, presenceTool: Boolean = false, numberTool: Boolean = false, zonesTool: Boolean = false, faceTool: Boolean = false): String {
        if (item.doctype == PERSONAL_CASE) return PersonalRecords.TITLE
        if (item.doctype == FACE) return if (faceTool) "New face to confirm" else "New face"
        if (item.reason == RETURNED) return RETURNED_HEADING
        if (item.doctype == EXCEPTION) return "Attendance problem to answer"
        if (SignupChecks.isSignup(item)) return SignupChecks.heading(item)
        if (item.doctype == PRESENCE) return if (presenceTool) "Away-day incident to decide" else "Away-day incident"
        if (item.doctype == NUMBER_CHECK) return if (numberTool) "Number check to confirm" else "Number check"
        if (item.doctype == ZONE) return if (zonesTool) "Site zone to decide" else "Site zone"
        if (TeamDecisions.isTeam(item)) return TeamDecisions.HEADING
        item.hr?.takeIf { it.found }?.let { return if (it.checkoutOnly) "Check-out to confirm" else "Check-in to confirm" }
        if (item.reason == HR_REASON) return "Attendance to confirm"
        val noun = item.about?.noun ?: return "Approval waiting"
        return when (item.reason) {
            "verify" -> "$noun to verify"
            else -> "$noun to approve"
        }
    }

    fun rowLine(item: WaitingItem, now: LocalDateTime): String =
        listOfNotNull(item.since?.let { "Waiting ${Format.waiting(it, now)}" }, item.deadline?.let { "due ${Format.dateTime(it, now)}" }).joinToString(", ").ifEmpty { "Waiting" }

    /** W3, B3: why it cannot be decided here; null when it can. */
    fun notHere(item: WaitingItem, page: EntryPage?): String? = when {
        // R9 (MD, 13 Dec: no web pointer): old test data; HR closes it (server need: the owner's one-off cleanup).
        item.reason == RETURNED -> RETURNED_OLD
        item.doctype == PRESENCE -> "Only HR decides this, in the app."
        item.doctype == NUMBER_CHECK -> "Only the person's project manager confirms this, in the app."
        item.doctype == ZONE -> "A site zone is decided under More, Site zones."
        item.doctype == FACE -> "A new face is confirmed under More, Faces to check."
        item.doctype == PERSONAL_CASE -> PersonalRecords.ANSWERED_THERE
        !opensHere(item) -> "${what(item).replaceFirstChar { it.uppercase() }} cannot be decided in the app yet. It stays in your list until the app can open it, or until someone else decides it."
        item.reason == HR_REASON && item.hr == null -> "The check-ins waiting for HR could not be read, so this cannot be decided here now. Read the list again."
        // R10 (MD, 13 Dec: no web pointer): the server gives this person no decision on it now; it is read again.
        item.reason == HR_REASON && item.hr?.found == false -> NOTHING_FOR_YOU
        page != null && choices(item, page).isEmpty() -> NOTHING_FOR_YOU
        else -> null
    }

    /** R9: an entry returned before 1 December (old rules): nothing is asked of the person; HR closes it. */
    const val RETURNED_OLD = "This entry was returned before 1 December, under the old rules. Nothing more is needed from you: HR closes such old entries."

    /** R10: listed as waiting, read again, and the server gives this person no decision on it now. */
    const val NOTHING_FOR_YOU = TeamDecisions.NOTHING_FOR_YOU

    /** W3 (walk R1): what a row the phone does not open is, in plain words; never its record name. */
    private fun what(item: WaitingItem): String = when {
        item.doctype == EXCEPTION -> "an attendance problem"
        else -> item.about?.noun?.lowercase()?.let { (if (it.first() in "aeiou") "an " else "a ") + "$it approval" } ?: "this kind of approval"
    }

    /** B1 to B3: the buttons are the server's word for this person, never the app's guess. */
    fun choices(item: WaitingItem, page: EntryPage): List<Verdict> = when {
        item.reason == "approval" && page.canReview -> listOf(Verdict.APPROVE, Verdict.REJECT)
        item.reason == "verify" && page.canVerify -> listOf(Verdict.VERIFY, Verdict.FLAG)
        item.reason == HR_REASON && item.hr?.canConfirm == true -> listOf(Verdict.HR_APPROVE, Verdict.HR_REJECT)
        else -> emptyList()
    }

    /** L1: what the entry says, line by line, as the person reads it before deciding. */
    fun lines(page: EntryPage): List<String> = listOfNotNull(
        page.status?.let { "Marked: ${it.lowercase()}" },
        page.workMode?.takeIf { it != Attendance.NOT_APPLICABLE }?.let { "Machine: ${it.lowercase()}" + page.asset?.let { asset -> ", $asset" }.orEmpty() },
        page.checkInTime?.let { "In: ${Attendance.clock(it)}" },
        page.checkOutTime?.let { "Out: ${Attendance.clock(it)}" },
        page.capturedAt?.let { "Recorded: ${Format.date(it.toLocalDate())}, ${Attendance.clock(it)}" },
        page.remarks?.let { "Remarks: $it" },
    )

    /** Every value the server can store in `face_chosen_by` and `hand_photo_check` today; any other one is a warning. */
    private val CHOSEN_KNOWN = setOf(null, "", "matched", "picked", "by_hand")
    private val PHOTO_KNOWN = setOf(null, "", "Matches", "Does not match", "No clear face", "Not checked")

    /** One of the two has a value this app does not know. */
    const val VALUE_NOT_KNOWN = "Its warnings could not all be read."

    /** The entry changed since the person saw it. */
    const val CHANGED = "This changed after you opened it. Nothing was decided. Look at it again."

    /** L2: what is out of the ordinary about it, in words: each shown with a warning mark. */
    fun cautions(page: EntryPage, sites: List<TeamSite> = emptyList()): List<String> = listOfNotNull(
        page.flagged.takeIf { it }?.let { "Flagged by the engineer: " + (page.flagRemarks ?: "no remark.") },
        "No location was recorded.".takeIf { page.locationMissing },
        when (page.chosenBy) {
            "by_hand" -> "Marked by hand, not by face."
            "picked" -> "The name was picked after the face was not recognised."
            else -> null
        },
        "The photo does not match the registered face.".takeIf { page.photoCheck == "Does not match" },
        "The photo shows no clear face.".takeIf { page.photoCheck == "No clear face" },
        // A value this app does not know is never taken as plain.
        VALUE_NOT_KNOWN.takeIf { page.chosenBy !in CHOSEN_KNOWN || page.photoCheck !in PHOTO_KNOWN },
        // L3 (G4): `captured_by` is a user ID (a mail address): only the name the site gives for it is shown.
        madeBy(page, sites).takeIf { page.capturedByRemoved },
        // L4 (P159): another team's worker of the marker's department.
        Attendance.OTHER_TEAM.takeIf { page.otherTeamMark },
    ) + place(page)

    /**
     * L3: who made it, by the name in the site's `supervisors[]`; never the user ID itself. A supervisor or an engineer
     * no longer listed: "someone who no longer marks here".
     */
    private fun madeBy(page: EntryPage, sites: List<TeamSite>): String = (page.capturedByName ?: page.capturedBy
        ?.let { user -> sites.firstOrNull { it.name == page.site }?.supervisors?.get(user)?.takeIf { it != user } })
        // 3.5: a name the server sends is a name, never an ID; one that looks like a mail address is not shown.
        ?.takeIf { '@' !in it }
        ?.let { "Marked by ${Inbox.short(it)}, who no longer marks at this site." } ?: "Marked by someone who no longer marks here."

    /** L3: a check-in or check-out outside the site (a PM's own day, which HR confirms). */
    private fun place(page: EntryPage): List<String> = listOfNotNull(
        // L5 (P215, S8): outside every zone carries `outside_fence` too; it is said once, in the zone's words.
        Attendance.OUTSIDE_ZONES.takeIf { page.outsideZones },
        "Checked in outside the site.".takeIf { page.outsideFence && !page.outsideZones },
        "Checked out outside the site.".takeIf { page.checkoutOutsideFence },
    )

    /** The site's name as `bootstrap` gives it; the site's ID when the person's sites do not name it. */
    fun siteLabel(page: EntryPage, sites: List<TeamSite>): String = sites.firstOrNull { it.name == page.site }?.label ?: page.site

    /** The shift's name ("Day shift"); its ID when the site does not name it. */
    fun shiftLabel(page: EntryPage, sites: List<TeamSite>): String? {
        val shift = page.shift ?: return null
        return sites.firstOrNull { it.name == page.site }?.shifts?.firstOrNull { it.name == shift }?.label?.let { "$it shift" } ?: shift
    }

    /** B4: a decision names the version the person saw; without one nothing is offered. */
    fun decidable(page: EntryPage): Boolean = page.revision != null

    /** F1: exactly what the fingerprint signs: who, where, which day and shift, and for a flag what it says. */
    fun question(verdict: Verdict, page: EntryPage, sites: List<TeamSite> = emptyList(), remark: String = "", checkoutOnly: Boolean = false, cause: String? = null): String {
        val said = shownRemark(remark)
        return "${verdict.word} ${if (checkoutOnly) "check-out" else "attendance"}: " + listOfNotNull(
            Inbox.short(page.employeeName), Inbox.short(siteLabel(page, sites)), Format.date(page.attendanceDate), shiftLabel(page, sites)?.let(Inbox::short),
        ).joinToString(", ") + (if (verdict == Verdict.FLAG && said.isNotEmpty()) ". Remark: $said" else "") +
            // N26: the reason of a rejection the server asked one for (empty otherwise).
            (if (verdict in REJECTS && said.isNotEmpty()) ". Reason: $said" else "") +
            // F5 (P316): the optional Why of a Reject, in our words.
            (if (verdict == Verdict.REJECT && cause != null) ". Why: ${Exceptions.causeWord(cause)}" else "") +
            // L3: what HR confirms is where the PM was.
            (if (verdict == Verdict.HR_APPROVE || verdict == Verdict.HR_REJECT) place(page).joinToString("") { ". " + it.removeSuffix(".") } else "")
    }

    /** The two rejections (`review`, `hr_confirm`): a reason goes with one only when the server asked for it (N26). */
    private val REJECTS = setOf(Verdict.REJECT, Verdict.HR_REJECT)

    /** N26: the server asked a reason for a rejection (`reason_needed`): it is typed on the page, then sent. */
    const val REASON_ASKED = "The company system asks for a reason. Write it below, then reject again."

    /**
     * F3, F4: why a remark cannot go; null when it can. A flag needs one; a rejection only when the server asked for a
     * reason ([reasonAsked]), and then with Presence's rule (5 visible characters).
     */
    fun remarkProblem(verdict: Verdict, remark: String, reasonAsked: Boolean = false): String? = when {
        verdict == Verdict.FLAG && remark.isBlank() -> "Write what is wrong. A flag needs a remark."
        reasonAsked && verdict in REJECTS && Presence.visible(remark) < Presence.REASON_MIN -> Presence.REASON_SHORT
        remark.trim().length > Attendance.MAX_REMARKS -> "At most 2,000 characters."
        else -> null
    }

    /** Whether [remark] goes with [verdict]: a flag's, or a rejection's reason (N26); the caller passes "" when none was asked. */
    private fun carries(verdict: Verdict) = verdict == Verdict.FLAG || verdict in REJECTS

    /** F2: the fields of one decision. A remark goes with a flag, and with a rejection only when a reason was typed (N26). */
    fun args(verdict: Verdict, page: EntryPage, remark: String, requestId: String, cause: String? = null): Map<String, String?> = listOfNotNull(
        "name" to page.name, "decision" to verdict.server, "request_id" to requestId,
        page.revision?.let { "revision" to it.toString() },
        remark.trim().takeIf { carries(verdict) && it.isNotEmpty() }?.let { "remarks" to it },
        // F5 (P316): the caller passes a cause only to a server that takes it.
        cause?.takeIf { verdict == Verdict.REJECT && it in Exceptions.REJECT_CAUSES }?.let { "cause" to it },
    ).toMap()

    /** Which request ID a retry of the same decision uses: one per entry, version, decision, remark and Why. */
    fun idKey(verdict: Verdict, page: EntryPage, remark: String, cause: String? = null): String =
        listOf(page.name, page.revision?.toString().orEmpty(), verdict.name, if (carries(verdict)) remark.trim() else "", if (verdict == Verdict.REJECT) cause.orEmpty() else "").joinToString("\n")

    /** A1 to A8: the answer, for the person. */
    fun said(verdict: Verdict, result: SaveResult, code: String?, cause: String? = null): Said = when {
        result.kept -> Said(result.sentence, false, keepId = true, kept = true)
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY -> Said(
            when (verdict) {
                Verdict.APPROVE -> "Approved."
                Verdict.REJECT -> Exceptions.rejectedSaid(result.fields["exception_state"], cause) ?: REJECTED
                Verdict.VERIFY -> "Verified. It goes on to the project manager."
                Verdict.FLAG -> "Flagged. The project manager is told to look at it."
                // H3: `checkout_confirmed` comes only for a day already approved (`checkout_only`).
                Verdict.HR_APPROVE -> if (result.fields["checkout_confirmed"] == "true") "Check-out confirmed." else "Confirmed. The day is counted."
                Verdict.HR_REJECT -> if (result.fields["checkout_confirmed"] == "false") "Check-out not accepted. The day stays approved; HR puts it right in the exception opened for it."
                    // The PM's own day: nobody reviews an exception about their own attendance (API.md), so no reviewer is named.
                    else "Rejected. The day is not counted. An exception is opened for it."
            },
            done = true,
        )
        code == "not_for_hr" || code == "already_decided" -> Said("This no longer waits for your confirmation. Nothing was decided now.", false, reread = true)
        // b137 (G5): still being carried out, or another approver at the same moment: checked by itself, never a button first.
        code == "in_progress" -> Said("This is still being carried out. The app checks by itself; it is the same request, so it happens once.", false, keepId = true, unknown = true)
        code == SignedDecision.BUSY -> Said(SignedDecision.BUSY_AGAIN, false, keepId = true, unknown = true, busy = true)
        // A kind set to 0 hours, as a payment: not kept; looked at and decided again.
        code == SignedDecision.BUSY_NOT_KEPT_CODE -> Said(SignedDecision.BUSY_NOT_KEPT, false, lookAgain = true)
        code == "changed" -> Said(CHANGED, false, lookAgain = true)
        // A12 (IN-2, the owner 6 Dec): `review`'s own codes, which `hr_confirm` answers too. `own_record` may come as a 403.
        code == "not_approver" -> Said("You are not an approver of this site. Nothing was decided.", false)
        code == "own_record" -> Said("You cannot decide your own attendance, or an entry you recorded or verified. Nothing was decided.", false)
        code == "not_ready" -> Said("This is not ready for a decision yet. Nothing was decided.", false, reread = true)
        code == "attendance_exists" -> Said("HR attendance for this worker, day and shift already exists. Nothing was decided or overwritten. Ask HR.", false)
        code == "not_found" -> Said("This could not be found. It may be gone. Nothing was decided.", false, reread = true)
        code == "employee_inactive" -> Said("This worker is no longer active. Nothing was decided.", false, reread = true)
        // P315: one entry of a sheet moved to another site after the list was checked (the whole list: SheetReview.whole).
        code == "mixed_sites" -> Said(SheetReview.MOVED_SITE, false, reread = true)
        // A11 (N26, 5 Dec): `review` and `hr_confirm` are guarded like every approval (P173, P183).
        code == "phone_only" || code == "sent_to_phone" -> Said(OtherApprovals.PHONE_ONLY, false)
        code == "no_check_in" -> Said(OtherApprovals.CHECK_IN_FIRST, false)
        code == "away_today" -> Said(OtherApprovals.AWAY_TODAY, false)
        code == "key_suspended" -> Said(OtherApprovals.KEY_SUSPENDED, false)
        result.outcome == Outcome.NOT_ALLOWED || code == "not_allowed" -> Said("You may not decide this one. Nothing was decided.", false)
        // A6 (N26): the app asks no reason first (P155); when the server asks one, it is typed here and sent in `remarks`.
        code == "reason_needed" && verdict in REJECTS -> Said(REASON_ASKED, false, reason = true)
        code == "reason_needed" -> Said("Write what is wrong. A flag needs a remark.", false)
        code == "remarks_too_long" -> Said("The remark is too long: at most 2,000 characters.", false)
        // F5 (P316): the Why was refused; nothing was decided.
        code == "cause_not_for_approve" || code == "cause_unknown" -> Said(Exceptions.refusal(code)!!, false)
        code == "return_off" || code == "decision_unknown" -> Said("The company system does not take this decision. Nothing was decided. Update the app.", false)
        // P157: the ID is spent or belongs to other content: a new one next time (keepId false); needed: update.
        code == "request_id_used" -> Said("The company system could not take this request. Open it again and decide again.", false)
        code == "request_id_mismatch" || code == "request_id_needed" || code == "request_id_invalid" -> Said(Requests.sentence(code)!!, false)
        result.outcome == Outcome.REFUSED -> Said(result.sentence, false)
        // No connection, a lost answer, signed out, a server failure: it may have been done, so a retry is the same request.
        // b137 (G5): a lost answer or a server failure is checked by itself (signed out: the person signs in first).
        // Its words say so: never "Tap Try again" where no such button shows yet.
        else -> Said(if (result.sentence == NO_ANSWER) NO_ANSWER_CHECKED else result.sentence, false, keepId = true, unknown = result.outcome == Outcome.NO_CONNECTION || result.outcome == Outcome.SERVER_FAILED)
    }

    /** P319: [NO_ANSWER] on the pages that check by themselves (attendance entry, team request, whole sheet). */
    const val NO_ANSWER_CHECKED = "No answer came back, so the app cannot tell yet whether it was done. It checks by itself: it is the same request, so it is done only once."

    /** b137 (G5): `request_status` says the decision arrived: the list is read again to show where it stands. */
    const val ARRIVED = "Your decision reached the company system. The list is read again to show where it stands."
    val HAS_ARRIVED = Said(ARRIVED, false, reread = true, arrived = true)
}

/**
 * b129: one thing decided on this phone, for Inbox's "Done today": read only, in memory only (gone at sign-out and at
 * midnight). [ok] true: a tick; false (a rejection, a negative intent): a cross; null (no intent known): a neutral mark.
 */
data class DoneHere(val mark: String, val heading: String, val word: String, val ok: Boolean?, val at: LocalDateTime) {
    /** "Approved 10:42" */
    val line: String get() = "$word ${Format.time(at)}"
}

object DoneToday {
    /** The most kept: a day's decisions on one phone; the oldest go first. */
    const val MAX = 200

    /** The words of an attendance decision done. */
    fun word(verdict: Verdict): Pair<String, Boolean> = when (verdict) {
        Verdict.APPROVE, Verdict.HR_APPROVE -> "Approved" to true
        Verdict.REJECT, Verdict.HR_REJECT -> "Rejected" to false
        Verdict.VERIFY -> "Verified" to true
        Verdict.FLAG -> "Flagged" to false
    }

    /**
     * The words of another approval's action done (the server's action name, "Submit: done") and its mark, taken from
     * the server's `intents` ([intent], [OtherApprovals.POSITIVE] / [OtherApprovals.NEGATIVE]), never from the label:
     * none known: a neutral mark. "Approved" / "Rejected" only where the intent agrees with the word.
     */
    fun word(action: String, intent: String?): Pair<String, Boolean?> {
        val ok = when (intent) {
            OtherApprovals.POSITIVE -> true
            OtherApprovals.NEGATIVE -> false
            else -> null
        }
        val name = action.trim().lowercase()
        return when {
            ok == true && name == "approve" -> "Approved"
            ok == false && name == "reject" -> "Rejected"
            else -> "${Inbox.short(action)}: done"
        } to ok
    }

    /** [kept] with [done] added (the same thing again replaces its row); only today's are kept. */
    fun add(kept: List<DoneHere>, done: DoneHere): List<DoneHere> =
        (kept.filter { it.mark != done.mark && it.at.toLocalDate() == done.at.toLocalDate() } + done).takeLast(MAX)

    /** Today's, the newest first. */
    fun of(kept: List<DoneHere>, now: LocalDateTime): List<DoneHere> = kept.filter { it.at.toLocalDate() == now.toLocalDate() }.sortedByDescending { it.at }
}
