package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDateTime

/**
 * The other approvals in the Inbox (the owner's P118, API.md "Other approvals in the app", contract `301c914b7eed`):
 * payments, purchases, leave, petty cash and the store, from `notifications.api.approvals` (the list, pages of 100),
 * `approval` (one item, read live) and `approval_decide` (one workflow action, on the version and state the person
 * saw, once per request ID). ERPNext's workflow decides who may act; the buttons are exactly the item's `actions`.
 * Nothing here is kept on the phone. R12 (MD, 13 Dec: everything in the app): any workflow document the server lists
 * opens and is decided here; only a kind code this app does not know, or a document without a kind that waits for
 * another reason than an approval (P3c), is not decided, never a guess.
 *
 * Path table (one test per row in OtherApprovalsTest; the screen's side in ServerApprovalsTest):
 *
 * | Row | What comes                                                   | The app                                                            |
 * |:----|:-------------------------------------------------------------|:-------------------------------------------------------------------|
 * | P1  | `approvals`: `items`, `more`, `next`                         | each item read strictly; one damaged item or field: the page is unreadable, never shorter |
 * | P2  | `more` true with `next`                                      | the next page with `after` = `next`, until `more` is false (at most [MOST_PAGES]) |
 * | P3  | a `waiting` row about payment, purchase, leave, petty cash, store | opens on the phone: `approval` read live ([opensHere])         |
 * | P3b | R12: a `waiting` row with no `about` (any other workflow document: Journal Entry, Sales Order, ...) that is none of the app's own kinds ([generic]) | opens on the phone the same way; the server's `approval` decides whether it is one (`own_screen` otherwise) |
 * | P3c | a `waiting` row with no `about` whose `reason` is neither `approval` nor empty (a newer server's new kind of record) | never opened as an approval: listed, and [Approvals.notHere] says it cannot be decided here yet |
 * | P4  | `about` a code this app does not know (in `approval`'s answer) | [NOT_KNOWN], never a guess (the last guard: a newer server's kind) |
 * | P5  | `amount` decimal text with `currency`                        | through Money.shown: ₹1,50,000.00; another currency by its code with its own decimals; never rounded (R14) |
 * | P6b | `amount` with `currency` null on a money document             | "Currency not sent", never rupees; the last guard: no decision ([CURRENCY_MISSING]) |
 * | P6  | `amount` null where the server says `money` true (P238, every money type), on a type that has one (Payment Entry, Purchase Order, Purchase Invoice, Expense Claim), on another money type of ERPNext ([MONEY_TYPES]), on a document without a kind unless the server says `money` false (R12, fail closed), or on any payment, petty cash or purchase but a Material Request | "Amount hidden from you", never 0; the last guard only: no decision (leave, the store and a Material Request have none by design) |
 * | P7  | `amount` that is not a decimal                               | the item is unreadable                                             |
 * | P8  | `own` true, or no `actions`                                  | no button; the sentence says why                                   |
 * | P8b | two `actions` that read the same once made one short line    | the item is unreadable: a button must name one action only         |
 * | P8c | a control character in `doctype`, `name`, `version`, `state` or an action | the item is unreadable (they are sent back, and kept in the request's key) |
 * | P9  | the buttons                                                  | exactly `actions`, in their order, only after "I have looked at everything above" |
 * | P10 | the fingerprint question                                     | the action, the kind, the amount, the title (one short line, no hidden characters) |
 * | P11 | the fields sent                                              | `doctype`, `name`, `action`, `version`, `state` (when known), `request_id` |
 * | P12 | `code: done`                                                 | "Done: <action>. It is now <state>."; the ID is spent; the list is read again |
 * | P13 | `code: queued`                                               | what happens next: ERPNext finishes it in the background into `next_state` |
 * | P14 | 417 `decided` with `now`                                     | who decided first and when, the state now; nothing decided; the list is read again |
 * | P15 | 417 `changed` with `now`                                     | read again and asked again ("I have looked" anew); the ID is spent |
 * | P16 | 409 `busy`, 409 `in_progress`                                | nothing decided yet; the SAME request ID: busy again by itself,    |
 * |     |                                                              | `in_progress` by Try again; a busy payment: read again, a new one  |
 * | P17 | `own_document`, `raised_by_you`, `not_allowed`, `not_through_workflow`, `refused`, `own_screen`, `no_workflow`, `not_found`, `action_missing`, `version_needed`, `request_id_needed`, `request_id_mismatch`, `request_id_used`, `request_id_invalid` | each its plain sentence; nothing decided; the ID is spent |
 * | P18 | no connection, a lost answer, a server failure, a damaged 200 | it may have been done: the ID is kept with what was sent ([OtherDecision]); Try again asks `request_status` first and resends exactly that |
 * | P18c| the same document reopened (any version) with kept IDs       | `request_status` of every kept ID before any button: done (the right action named), still running, could not be checked (Try again, same ID), refused at the time (why, in the past; every refused ID is spent; `no_check_in` with Check in), or not received (decide again) |
 * | P18b| signed out (401, a redirect to the sign-in page)              | "Sign in again"; no Try again (the request was not carried out)    |
 * | P19 | `request_status` `done` with the first answer                | that answer stands (P12, P13); nothing is sent again               |
 * | P20 | `request_status` anything else, or unreadable                | the same call again with the same ID: the server carries it out once |
 * | P23 | P173: `phone_only`, `apple_pay_limit`                         | not this phone: the phone that holds the key decides; nothing decided |
 * | P24 | P173: `no_check_in`                                          | "Check in first", with a button to My attendance; without it, that the app cannot check them in here and to ask the admin |
 * | P25 | P173: `away_today`, `key_suspended` (a decision or a reading) | the sessions end: said, and "Sign out"                             |
 * | P26 | P173, R11: the web decides nothing (web sessions are `phone_only`) | no sentence sends anyone to the web; the whole document (`ApprovalDocument`) opens in the app |
 * | P21 | `approval` refused                                           | `not_allowed`/404: may be decided already; `own_screen`/`no_workflow`: nothing to decide here (the whole document opens in the app); signed out: sign in again; unreadable: Try again |
 * | P22 | `others`                                                     | "Also waiting for: <names>" (names only, never a user ID)          |
 * | P27 | `project_count` 1 with `project_label`; 2 or more with `project_labels` | the project's name (on the page "Project: <name>"); "Multiple projects (N)", never only the first, and on the page each name the person may see |
 * | P28 | `project_count` 0                                            | "Not tied to a project": only this count says so. No count (an older server, a type with no place for a project, a field the person may not read) or 1 without a name (a project the person may not see): nothing |
 * | P29 | `site_label`, `department`, `cost_center`, `party_label`     | each by its name, on the page; the row has the project, the department and the party (not when the title says the same) |
 * | P29b| `project_partial`, `cost_center_partial` true with one name    | " (some lines)" after the name; never beside several, none or a hidden one |
 * | P30 | one of these damaged                                         | as if it was not sent; the item still opens. They are drawn only: never sent back, signed or kept |
 */
data class Actor(val user: String?, val name: String?) {
    /** The name to show; never the user ID (a mail address), so null when the server gave no other name. */
    val shown: String? get() = name?.takeIf { it != user }?.let(Inbox::short)
}

data class OtherItem(
    val doctype: String,
    val name: String,
    val path: String?,
    /** The kind; null when the server sent none or one this app does not know ([aboutCode] keeps what it sent). */
    val about: About?,
    val aboutCode: String?,
    val title: String,
    val state: String?,
    /** The document's `modified`, sent back with a decision. */
    val version: String,
    val sentBy: Actor?,
    val since: LocalDateTime?,
    val amount: BigDecimal?,
    val currency: String?,
    /** P238: the server says this is a money document type (null: an older server that does not say). */
    val money: Boolean?,
    val actions: List<String>,
    val own: Boolean,
    val others: List<Actor>,
    val mark: String?,
    /** b132 (review): the server's `intents`, action -> [OtherApprovals.POSITIVE] / [OtherApprovals.NEGATIVE]; empty when it sends none. */
    val intents: Map<String, String> = emptyMap(),
    /** P27: the name of the one project it is for. */
    val projectLabel: String? = null,
    /** P27, P28: how many different projects it names; null: the server did not say. */
    val projectCount: Int? = null,
    /** P27: of several projects, the names this person may see. */
    val projectLabels: List<String> = emptyList(),
    /** P29b: the one project, or the cost centre, is not for every line. */
    val projectPartial: Boolean = false,
    val costCenterPartial: Boolean = false,
    val siteLabel: String? = null,
    val department: String? = null,
    val costCenter: String? = null,
    /** P29: the supplier, customer or employee. */
    val partyLabel: String? = null,
)

/** P24, P25: the one way on after a refusal: My attendance to check in, or signing out. */
enum class ThenStep { CHECK_IN, SIGN_OUT }

/** What one decision sends (P11), and how a retry finds it again (P18). */
data class OtherDecision(val doctype: String, val name: String, val version: String, val state: String?, val action: String)

/**
 * P18c: the kept decision the reopened page is about; [said] null: never received, the person decides again.
 * [refused]: the known refusal code the server first answered it with; [spent]: every kept decision so refused
 * (their request IDs are spent).
 */
data class Reopened(val decision: OtherDecision, val said: Said?, val refused: String? = null, val spent: List<OtherDecision> = emptyList())

/** One page of `approvals`. */
data class OtherPage(val items: List<OtherItem>, val more: Boolean, val next: String?)

/** `approval`'s answer for one item. */
sealed interface OtherOpen {
    data class Shown(val item: OtherItem) : OtherOpen

    /** The server would not show it here: the sentence, and whether the whole document (R11) is the way on. */
    data class Refused(val sentence: String, val document: Boolean, val next: ThenStep? = null) : OtherOpen

    /** No connection, a failure, or an answer that cannot be read: nothing is shown, and Try again reads it again. */
    data class Unreadable(val sentence: String) : OtherOpen
}

object OtherApprovals {
    /** b132 (review): the server's `intents` values this app knows; any other word is kept as neutral. */
    const val POSITIVE = "positive"
    const val NEGATIVE = "negative"

    /**
     * The optional `intents` of an item: a map of action -> "positive" / "negative" / "neutral". Absent or not a map:
     * none. They only choose a mark and a colour, so one for an action not in [actions], or a value that is not a word, is
     * left out: that action is neutral, and the item still opens (review of #552).
     */
    internal fun intents(raw: Any?, actions: List<String>): Map<String, String> =
        (raw as? Map<*, *>).orEmpty().entries.mapNotNull { (k, v) ->
            val intent = (v as? String)?.takeUnless { it.any(Char::isISOControl) }
            if (k is String && k in actions && intent != null) k to intent else null
        }.toMap()

    /** P30: a name of what the document is for; anything but a text that can be seen: not sent. */
    private fun label(raw: Any?): String? = (raw as? String)?.trim()?.takeIf { Inbox.short(it).isNotBlank() }

    /** P28, P30: a count, as a number (in the list) or as its text (one item); anything else: not sent. */
    private fun count(raw: Any?): Int? = raw?.toString()?.trim()?.toIntOrNull()?.takeIf { it >= 0 }

    /** P29b, P30: true, as a boolean (in the list) or as its text (one item); anything else: not sent. */
    private fun flag(raw: Any?): Boolean = raw?.toString() == "true"

    /** P29b: after a name that is not for the whole document; the name is shortened before it, never this. */
    private const val SOME_LINES = " (some lines)"

    /** P28. */
    const val NO_PROJECT = "Not tied to a project"

    private const val API = "erpnext_drive_integrations.notifications.api."
    const val LIST = API + "approvals"
    const val ONE = API + "approval"
    const val DECIDE = API + "approval_decide"

    /** ponytail: pages read for one list (100 each); past this the rows still show from `waiting`, without details. */
    const val MOST_PAGES = 10

    /** P4, P26: the last guard for a kind code this app does not know (a newer server's); never a web pointer. */
    const val NOT_KNOWN = "This app does not know this kind of approval, so it cannot decide it. Update the app, or ask your admin."
    const val NO_ANSWER_READ = "The answer could not be read, so the app cannot tell yet whether it was done. It checks by itself: it is the same request, so it is done only once."
    const val PHONE_ONLY = "Decisions are made only on the phone that holds your key, and this is not it. Nothing was decided."
    const val CHECK_IN_FIRST = "Check in first: a decision needs today's check-in. Nothing was decided."
    const val AWAY_TODAY = "You are marked absent or on leave today, so the company system ended your sign-in. Nothing was decided. Sign out; ask HR if this is wrong."
    const val KEY_SUSPENDED = "Your key is suspended, so the company system refuses every request. Nothing was decided. Sign out, and ask HR or the administrator."

    /** P24, P25: what the person can do next after a refusal by [code]; null when there is nothing beyond the sentence. */
    fun next(code: String?): ThenStep? = when (code) {
        "no_check_in" -> ThenStep.CHECK_IN
        "away_today", "key_suspended" -> ThenStep.SIGN_OUT
        else -> null
    }

    const val SIGNED_OUT = "You are signed out. Sign in again; nothing was decided."
    const val UNREADABLE = "This could not be read: no connection, or the answer was damaged. Nothing was decided."

    /** P3: the kinds with their own `about` code that this app opens and decides; P3b: also every document without one. */
    private val PHONE = setOf(About.PAYMENT, About.PURCHASE, About.LEAVE, About.PETTY_CASH, About.STORE)

    /**
     * P6, R12: ERPNext's other document types that carry money: until the server sends their amount (R13), a null amount
     * on one is "hidden from you" and nothing is decided (fail closed), never "no amount".
     */
    private val MONEY_TYPES = setOf(
        "Journal Entry", "Sales Invoice", "Sales Order", "Quotation", "Supplier Quotation", "Payment Request", "Employee Advance",
        "Purchase Receipt", "Delivery Note", "Loan", "Loan Disbursement", "Salary Slip", "Payroll Entry", "Additional Salary",
    )

    /** P6: the types whose amount the server reads (API.md `approvals`): a null amount on these is hidden from the person. */
    private val WITH_AMOUNT = setOf("Payment Entry", "Purchase Order", "Purchase Invoice", "Expense Claim")

    /**
     * P6, R13: the last guard, for a money document whose amount the server did not send (the approver's role cannot
     * read the amount field). The normal path is the amount, sent for every money type (P238).
     */
    const val AMOUNT_MISSING = "The company system did not send this document's amount, so it cannot be approved on the phone yet."

    /** P6b: the last guard for an amount without its currency: never shown as rupees, never decided. */
    const val CURRENCY_MISSING = "The company system did not send the currency of this amount to you, so it cannot be decided. Ask your admin to let your role read the currency."

    /** P6: kinds that are always about money, whatever the document type (fail closed), but a Material Request. */
    private val MONEY = setOf(About.PAYMENT, About.PETTY_CASH, About.PURCHASE)
    private const val NO_AMOUNT = "Material Request"

    const val CHECK_FAILED = "The app could not check yet whether your earlier decision went through. It checks again by itself: it is the same request, so it is done only once."

    private val MARK = Regex("[0-9a-f]{32}")

    /** A thrown "unreadable": every parser below turns one damaged field into a null result, never a default. */
    private class Damaged : RuntimeException()

    private fun Map<*, *>.text(key: String): String? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().ifEmpty { null }
        else -> throw Damaged()
    }

    private fun Map<*, *>.must(key: String): String = text(key) ?: throw Damaged()

    private fun Map<*, *>.yes(key: String): Boolean = when (this[key]) {
        true, "true" -> true
        false, "false" -> false
        else -> throw Damaged()
    }

    private fun person(value: Any?): Actor? = when (value) {
        null -> null
        is Map<*, *> -> Actor(value.text("user"), value.text("name"))
        else -> throw Damaged()
    }

    private fun parse(row: Any?): OtherItem {
        val map = row as? Map<*, *> ?: throw Damaged()
        val code = map.text("about")
        val actions = (map["actions"] as? List<*> ?: throw Damaged()).map { it as? String ?: throw Damaged() }.filter { it.isNotBlank() }
        // P8b: what a button says is the short line; two the same could not be told apart.
        if (actions.map(Inbox::short).toSet().size != actions.size) throw Damaged()
        // P8c: these go back to the server and into the request's key: no control characters.
        if ((actions + listOfNotNull(map.text("doctype"), map.text("name"), map.text("version"), map.text("state"))).any { t -> t.any(Char::isISOControl) }) throw Damaged()
        val others = when (val list = map["others"]) {
            null -> emptyList()
            is List<*> -> list.map { person(it) ?: throw Damaged() }
            else -> throw Damaged()
        }
        return OtherItem(
            map.must("doctype"), map.must("name"), map.text("path"), About.of(code), code, map.must("title"), map.text("state"), map.must("version"),
            person(map["sent_by"]), map.text("since")?.let { Attendance.time(it) ?: throw Damaged() },
            map.text("amount")?.let(Money::parse), map.text("currency")?.let(Inbox::short)?.trim()?.ifEmpty { null }, map["money"]?.let { map.yes("money") },
            actions, map.yes("own"), others, map.text("mark")?.also { if (!MARK.matches(it)) throw Damaged() },
            intents = intents(map["intents"], actions),
            projectLabel = label(map["project_label"]), projectCount = count(map["project_count"]),
            projectLabels = (map["project_labels"] as? List<*>).orEmpty().mapNotNull(::label),
            projectPartial = flag(map["project_partial"]), costCenterPartial = flag(map["cost_center_partial"]),
            siteLabel = label(map["site_label"]), department = label(map["department"]), costCenter = label(map["cost_center"]), partyLabel = label(map["party_label"]),
        )
    }

    private fun <T> readable(block: () -> T): T? = try {
        block()
    } catch (e: Damaged) {
        null
    } catch (e: IllegalArgumentException) {
        null // Money.parse refused it: not an amount
    }

    /** P1: one page; null when the page or any item in it cannot be read. */
    fun page(answer: Map<*, *>): OtherPage? = readable {
        val items = (answer["items"] as? List<*> ?: throw Damaged()).map(::parse)
        val more = answer.yes("more")
        OtherPage(items, more, answer.text("next").also { if (more && it == null) throw Damaged() })
    }

    /** One item (`approval`'s answer); null when it cannot be read. */
    fun item(answer: Map<*, *>): OtherItem? = readable { parse(answer) }

    /** P2: `approvals`' arguments for the page after [next] (none for the first). */
    fun listArgs(next: String?): Map<String, String?> = if (next == null) emptyMap() else mapOf("after" to next)

    /**
     * P3b (R12): a row without an `about` code that is none of the app's own kinds (attendance and its exceptions, a
     * sign-up, a team request, an incident, a number check, a zone, an entry returned before 1 December): a workflow
     * document of ERPNext or Frappe HR, decided through the same generic calls. P3c: only when it waits as an approval
     * (reason `approval`, or none on an old record); any other reason is a kind of record this app does not know yet.
     */
    fun generic(item: WaitingItem): Boolean = item.about == null && item.aboutCode == null && (item.reason == "approval" || item.reason.isEmpty()) && Approvals.lead(item.doctype) == null &&
        !SignupChecks.isSignup(item) && !TeamDecisions.isTeam(item)

    /** P3, P3b: a `waiting` row this app opens as one of these approvals. */
    fun opensHere(item: WaitingItem): Boolean = (item.about in PHONE || generic(item)) && !Approvals.opensHere(item)

    /** P4: a kind this app knows how to show: one of [PHONE], or a document the server sent without a kind (P3b). */
    fun known(item: OtherItem): Boolean = item.about in PHONE || item.aboutCode == null

    /** P3b: what the document is, in the server's own word for its type, for a document without a kind. */
    fun kind(item: OtherItem): String? = item.doctype.takeIf { item.about == null }?.let(Inbox::short)

    /** P5: the amount as the person reads it; null when there is none. */
    fun amount(item: OtherItem): String? = item.amount?.let { a -> item.currency?.let { Money.shown(a, it) } ?: if (isMoney(item)) null else Money.indian(a, a.scale().coerceIn(0, Money.MOST_DECIMALS)) }

    /** P6, R13: a money document by the server's word (`money`) or the app's own fail-closed list. */
    fun isMoney(item: OtherItem): Boolean = item.money == true || item.doctype in WITH_AMOUNT || item.doctype in MONEY_TYPES || (item.about in MONEY && item.doctype != NO_AMOUNT) ||
        // R12 (Opus review of 25f51599): a document of any other kind is money unless the server says it is not (fail closed).
        (item.about == null && item.money != false)

    /** P6b: a money document's amount came without its currency (or one that is only hidden characters, read as none) (the server leaves it out when the person may not read it). */
    fun currencyMissing(item: OtherItem): Boolean = item.amount != null && item.currency == null && isMoney(item)

    /** P6. */
    fun amountHidden(item: OtherItem): Boolean = item.amount == null && isMoney(item)

    /** P5, P6: the amount's line on the page and in the row. */
    fun amountLine(item: OtherItem): String? = if (amountHidden(item)) "Amount hidden from you" else if (currencyMissing(item)) "Currency not sent" else amount(item)

    /** The row's second line: the amount first (a title cannot push it away or pose as it), the title, who, how long. */
    fun rowLine(item: OtherItem, now: LocalDateTime): String = listOfNotNull(
        amountLine(item), Inbox.short(item.title), item.sentBy?.shown?.let { "From $it" }, item.since?.let { "waiting ${Format.waiting(it, now)}" },
    ).joinToString(" · ")

    /** P27, P28: the project it is for, or how many; null when there is nothing to say. By the count, never by a name's words. */
    fun projectLine(item: OtherItem): String? = when (val n = item.projectCount) {
        null -> null
        0 -> NO_PROJECT
        1 -> item.projectLabel?.let { Inbox.short(it) + if (item.projectPartial) SOME_LINES else "" }
        else -> "Multiple projects ($n)"
    }

    /** P29: the row's line: the project, the department and the party, only what came; the party not when it is the title. */
    fun contextLine(item: OtherItem): String? = listOfNotNull(
        projectLine(item), item.department?.let(Inbox::short), item.partyLabel?.takeIf { it != item.title.trim() }?.let(Inbox::short),
    ).takeIf { it.isNotEmpty() }?.joinToString(" · ")

    /** P27, P29: the lines of the page's card: each of several projects, the department, the cost centre, the party. */
    fun contextLines(item: OtherItem): List<String> =
        (if ((item.projectCount ?: 0) > 1) item.projectLabels else emptyList()).map { "Project: ${Inbox.short(it)}" } +
            listOfNotNull(
                item.department?.let { "Department: ${Inbox.short(it)}" }, item.costCenter?.let { "Cost centre: ${Inbox.short(it)}" + if (item.costCenterPartial) SOME_LINES else "" },
                item.partyLabel?.let { "Party: ${Inbox.short(it)}" },
            )

    /** P22. */
    fun othersLine(item: OtherItem): String? = item.others.mapNotNull { it.shown }.takeIf { it.isNotEmpty() }?.let { "Also waiting for: " + it.joinToString(", ") }

    /** P4, P6, P8: why nothing of it may be sent from the app, on any path (a Try again too); null when it may. */
    fun blocked(item: OtherItem): String? = when {
        !known(item) -> NOT_KNOWN
        item.own -> "You sent this. Someone else must decide it."
        amountHidden(item) -> AMOUNT_MISSING
        currencyMissing(item) -> CURRENCY_MISSING
        else -> null
    }

    /** P4, P6, P8: why no button is offered; null when the server's actions are. */
    fun notHere(item: OtherItem): String? = blocked(item)
        ?: if (item.actions.isEmpty()) "You cannot decide this one now. If you think you should, ask your admin." else null

    /** P10: exactly what the fingerprint signs. The amount comes before the title, which the sender wrote. */
    fun question(action: String, item: OtherItem): String =
        Inbox.short(action) + " " + (item.about?.noun ?: kind(item) ?: "approval").lowercase() + " " + (amount(item) ?: "(no amount)") + ": " + Inbox.short(item.title)

    /** What one decision sends, apart from its request ID: a retry resends exactly this (P18). */
    fun decision(item: OtherItem, action: String): OtherDecision = OtherDecision(item.doctype, item.name, item.version, item.state, action)

    /** P11. */
    fun args(decision: OtherDecision, requestId: String): Map<String, String?> = listOfNotNull(
        "doctype" to decision.doctype, "name" to decision.name, "action" to decision.action, "version" to decision.version, "request_id" to requestId,
        decision.state?.let { "state" to it },
    ).toMap()

    fun args(item: OtherItem, action: String, requestId: String): Map<String, String?> = args(decision(item, action), requestId)

    /** The start of every kept key of one document, whatever its version (P18c). */
    fun keyPrefix(doctype: String, name: String): String = listOf("approval", doctype, name).joinToString("\n") + "\n"

    /** One request ID per decision as sent: document, version, state and action. The parts hold no control character (P8c). */
    fun key(decision: OtherDecision): String = keyPrefix(decision.doctype, decision.name) + listOf(decision.version, decision.state.orEmpty(), decision.action).joinToString("\n")

    fun idKey(item: OtherItem, action: String): String = key(decision(item, action))

    /** The decision a kept key stands for; null for a key that is not one of these. */
    fun decisionOf(key: String): OtherDecision? {
        val parts = key.split("\n")
        if (parts.size != 6 || parts[0] != "approval") return null
        return OtherDecision(parts[1], parts[2], parts[3], parts[4].ifEmpty { null }, parts[5])
    }

    /**
     * P18c: what the page says on reopening, from `request_status` of every kept decision of the document (in the order
     * kept). Done wins (the right action named); then still running; then could not be checked; else not received.
     */
    fun reopened(checks: List<Pair<OtherDecision, Pair<RequestStatus?, Map<*, *>?>>>): Reopened? {
        if (checks.isEmpty()) return null
        checks.firstNotNullOfOrNull { (d, s) -> s.second?.let { accepted(d.action, it) }?.let { Reopened(d, it) } }?.let { return it }
        checks.firstOrNull { it.second.first?.state == RequestProgress.IN_PROGRESS }?.let { return Reopened(it.first, Said(Requests.sentence("in_progress")!!, false, keepId = true)) }
        // Anything else the server got and that is not a known refusal (a damaged answer, a code this app does not
        // know): it may have been done, so it could not be checked.
        checks.firstOrNull { it.second.first?.state != RequestProgress.NOT_RECEIVED && refusedWith(it.second) == null }
            ?.let { return Reopened(it.first, Said(CHECK_FAILED, false, keepId = true, unknown = true)) }
        // Done, but its first answer was a known refusal: nothing was decided, and that is known.
        val refused = checks.mapNotNull { c -> refusedWith(c.second)?.let { c.first to it } }
        refused.firstOrNull()?.let { return Reopened(it.first, null, refused = it.second, spent = refused.map { r -> r.first }) }
        return Reopened(checks.first().first, null)
    }

    /**
     * The code of a done request whose first answer is a known refusal (P17, P23 to P25); null for anything else.
     * `in_progress` is no refusal: it may yet be done.
     */
    private fun refusedWith(status: Pair<RequestStatus?, Map<*, *>?>): String? {
        if (status.first?.state != RequestProgress.DONE) return null
        val code = status.second?.let { a -> readable { a.text("code") } } ?: return null
        return code.takeIf { it != "in_progress" && (refusalSaid(it) != null || it == "refused") }
    }

    private fun quoted(state: String?) = state?.let { "“${Inbox.short(it)}”" }

    /** P12, P13: a 200 answer (or `request_status`'s first answer); null when it is not one of the two. */
    fun accepted(action: String, answer: Map<*, *>): Said? = readable {
        val act = Inbox.short(action)
        when (answer.text("code")) {
            "done" -> Said("Done: $act." + quoted(answer.text("state"))?.let { " It is now $it." }.orEmpty(), done = true, reread = true)
            "queued" -> Said(
                "Done: $act. ERPNext finishes it in the background" + quoted(answer.text("next_state"))?.let { ", and then it becomes $it" }.orEmpty() +
                    ". This takes a few minutes; read the list again later.",
                done = true, reread = true,
            )
            else -> null
        }
    }

    /** P14: who decided first, when, and what it is now, from the refusal's `now`; only what could be read is said. */
    fun decidedLine(now: Map<*, *>?, clock: LocalDateTime): String {
        val by = readable { person(now?.get("decided_by"))?.shown }
        val at = readable { now?.text("decided_at")?.let(Attendance::time) }
        val state = readable { quoted(now?.text("state")) }
        return "Someone else decided this first" + (by?.let { " ($it" + (at?.let { t -> ", ${Format.inSentence(t, clock)}" } ?: "") + ")" } ?: "") + "." +
            (state?.let { " It is now $it." } ?: "") + " Nothing was decided by you."
    }

    /** P12 to P18: the answer to a decision, for the person. [now]: the refusal's `now`, when it sent one. */
    fun said(action: String, result: SaveResult, code: String?, now: Map<*, *>?, clock: LocalDateTime): Said = when {
        result.kept -> Said(result.sentence, false, keepId = true, kept = true)
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
            accepted(action, result.fields) ?: Said(NO_ANSWER_READ, false, keepId = true, unknown = true)
        code == "decided" -> Said(decidedLine(now, clock), false, reread = true)
        code == "changed" -> Said("This changed after you opened it. Nothing was decided. It has been read again: look at it, then decide.", false, lookAgain = true)
        code == SignedDecision.BUSY -> Said(SignedDecision.BUSY_AGAIN, false, keepId = true, unknown = true, busy = true)
        code == "in_progress" -> Said(Requests.sentence(code)!!, false, keepId = true)
        else -> refusalSaid(code) ?: when {
            result.outcome == Outcome.NOT_ALLOWED -> Said("You may not take this action on it now. Nothing was decided.", false, reread = true)
            // ERPNext's own sentence (a budget check, a missing field), as the Saver let a person read it.
            code == "refused" || result.outcome == Outcome.REFUSED -> Said(result.sentence + " Nothing was decided.", false, web = true)
            // P18b: the sign-in ended; nothing was carried out, and Try again could not help.
            result.outcome == Outcome.NOT_SIGNED_IN -> Said(SIGNED_OUT, false)
            // No connection, a lost answer, a server failure: it may have been done; the same request again.
            else -> Said(result.sentence, false, keepId = true)
        }
    }

    /** P17, P23 to P25: a refusal known by its code alone; null for any other code. */
    fun refusalSaid(code: String?): Said? = when {
        code == "own_document" -> Said("This is your own document. Someone else must decide it. Nothing was decided.", false)
        code == "raised_by_you" -> Said("You asked for this leave for them, so someone else decides it. Nothing was decided.", false)
        code == "not_through_workflow" -> Said("This can only be moved through its approval steps. Nothing was decided.", false)
        code == "own_screen" -> Said("This is decided in its own screen, not here. Nothing was decided.", false)
        // P23 to P25 (P173): every decision is the key phone's, on a day the person checked in.
        code == "phone_only" -> Said(PHONE_ONLY, false)
        code == "apple_pay_limit" -> Said("This amount needs the phone that holds your key. Nothing was decided.", false)
        code == "no_check_in" -> Said(CHECK_IN_FIRST, false)
        code == "away_today" -> Said(AWAY_TODAY, false)
        code == "key_suspended" -> Said(KEY_SUSPENDED, false)
        // P311 (SignedDecision SD15): a kind that needs signal; not kept on the phone, so the list is read again.
        code == SignedDecision.NOT_KEPT_CODE -> Said(SignedDecision.NOT_KEPT, false, reread = true)
        code == SignedDecision.SIGNAL_ONLY_CODE -> Said(SignedDecision.SIGNAL_ONLY, false)
        // P319 (owner's review): a payment still busy is not kept; nothing was decided. The page is read again (as P15)
        // with its buttons, so the person decides again there; it is never sent again by itself.
        code == SignedDecision.BUSY_NOT_KEPT_CODE -> Said(SignedDecision.BUSY_NOT_KEPT, false, lookAgain = true)
        code == "no_workflow" -> Said("This has no approval steps any more. Nothing was decided.", false, reread = true)
        code == "not_found" -> Said("This could not be found. It may be gone. Nothing was decided.", false, reread = true)
        code == "action_missing" || code == "version_needed" -> Said("This copy of the app sent the decision without what the company system needs. Nothing was decided. Update the app.", false)
        Requests.sentence(code) != null -> Said(Requests.sentence(code)!!, false)
        code == "not_allowed" -> Said("You may not take this action on it now. Nothing was decided.", false, reread = true)
        else -> null
    }

    /** P18c: why an earlier decision was refused by [code], said later: in the past, and with nothing to do in it. */
    fun refusalReason(code: String): String = when (code) {
        "own_document" -> "it was your own document"
        "raised_by_you" -> "you had asked for that leave for them"
        "not_allowed" -> "you were not allowed to take that action on it"
        "not_through_workflow" -> "it could only be moved through its approval steps"
        "own_screen" -> "it was to be decided in its own screen, not here"
        "phone_only" -> "it was not sent from the phone that holds your key"
        "apple_pay_limit" -> "the amount needed the phone that holds your key"
        "no_check_in" -> "you had not checked in"
        "away_today" -> "you were marked absent or on leave"
        "key_suspended" -> "this phone's key was suspended"
        "no_workflow" -> "it had no approval steps"
        "not_found" -> "it could not be found"
        "action_missing", "version_needed", "request_id_needed", "request_id_invalid" -> "the app was out of date"
        else -> "the company system refused it"
    }

    /** P18c: the reopened page's line when an earlier decision's answer was lost and the server never got it. */
    fun resumed(action: String): String =
        "Your earlier decision (${Inbox.short(action)}) did not reach the company system, or its answer was lost. Decide again: the same choice is the same request, so it is done only once."

    /** P18c: the kept decision was on an older version ([refused] null), or the server refused it with the code [refused]: a new decision. */
    fun resumedAnew(action: String, refused: String?): String =
        "Your earlier decision (${Inbox.short(action)}) " + (refused?.let { "was refused at the time: ${refusalReason(it)}." } ?: "did not reach the company system.") + " Nothing was decided. Decide again."

    /** P24: no_check_in when this app does not show My attendance for the person. */
    const val CHECK_IN_WHERE = "This app does not show My attendance for you, so you cannot check in here. Ask your admin."

    /** P21: `approval`'s refusal, by its code. */
    fun refusal(status: Int, code: String?): OtherOpen = when {
        status == 401 || status in 300..399 -> OtherOpen.Refused(SIGNED_OUT, document = false)
        code == "away_today" -> OtherOpen.Refused(AWAY_TODAY, document = false, next = ThenStep.SIGN_OUT)
        code == "key_suspended" -> OtherOpen.Refused(KEY_SUSPENDED, document = false, next = ThenStep.SIGN_OUT)
        code == "own_screen" -> OtherOpen.Refused("This is decided in its own screen, not here.", document = false)
        code == "no_workflow" -> OtherOpen.Refused("This has no approval steps now, so there is nothing to decide here.", document = false)
        code == "not_allowed" || code == "not_found" || status == 403 || status == 404 ->
            OtherOpen.Refused("You may not open this, or it no longer waits. It may be decided already.", document = false)
        else -> OtherOpen.Unreadable(UNREADABLE)
    }

    /**
     * P19, P20: `request_status`'s `found[]` (plain values): the first answer of this decision call, when the server
     * has one; null otherwise (then the same call goes again with the same ID).
     */
    fun firstAnswer(status: RequestStatus?, found: Any?): Map<*, *>? {
        if (status?.state != RequestProgress.DONE) return null
        return (found as? List<*>)?.firstNotNullOfOrNull { row ->
            (row as? Map<*, *>)?.takeIf { it["what"] == "call" && it["method"] == "approval_decide" }?.get("answer") as? Map<*, *>
        }
    }
}
