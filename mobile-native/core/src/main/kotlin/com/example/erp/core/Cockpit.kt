package com.example.erp.core

import java.math.BigDecimal

/*
 * Cockpit's figures (P150; the owner, 1 December 2026; API.md "Crash reports and Cockpit cards"): the person's cards are
 * ERPNext's own Number Cards, chosen per role by the admin on the server (Cockpit Settings). `cockpit_cards` says which
 * exist for the person; the phone reads each figure by calling the card's `call` with its `args`, as the person, so
 * ERPNext's permissions decide what is counted. The phone never chooses a card by a title or a role of its own, never
 * keeps a figure, and shows a card only with the place it opens: its own screen in the app, or (R20, MD 13 Dec: everything in
 * the app) the in-app list of the card's document type with the card's own filters (core DocLists), never the web.
 *
 * Path table (one test per row in CockpitTest, named by its number):
 *
 * | #   | Part             | Valid row                                          | Invalid row / edge                                   |
 * |-----|------------------|----------------------------------------------------|------------------------------------------------------|
 * | K1  | the card list    | cards in the server's order, at most 12; skipped   | `cards` or `skipped` not a list, a card without name,|
 * |     |                  | ones counted and kept with their reasons (K8)      | label or call, `args` no object: unreadable          |
 * | K2  | what is called   | `get_result` for a Document Type card, nothing     | a Custom card (refused until one is needed: second   |
 * |     |                  | else                                               | review, 2 Dec), any other call (`frappe.client`,     |
 * |     |                  |                                                    | `frappe.handler`, `apply_workflow`...): not called,  |
 * |     |                  |                                                    | counted as not shown on the phone                    |
 * | K3  | the figure       | a number as the server wrote it ("12", "1234.5"),  | no value, a text, true/false: unreadable, never 0    |
 * |     |                  | also inside a Custom card's {value}                |                                                      |
 * | K4  | how it is written| a Count card: the count as a plain number, whatever | a currency other than INR: its code before the       |
 * |     |                  | currency the card carries (the server's `money` is | figure                                               |
 * |     |                  | `bool(currency)`, and the Desk sets a currency on   |                                                      |
 * |     |                  | every card); money with ₹ and the Indian grouping;  |                                                      |
 * |     |                  | another number with two decimals                   |                                                      |
 * | K5  | where it leads   | R20: the in-app list of its document type with the | a document type that is no name, filters that are no |
 * |     |                  | card's own filters exactly as they came (a list or | list or object (never "no filters"), a child-table   |
 * |     |                  | an object), as the figure counts them ([listable], | card (`parent_document_type`), or a type the app has |
 * |     |                  | DocLists L1)                                       | its own place for: no list, the figure only          |
 * | K6  | in the app       | a Field Attendance Entry card leads to Inbox, where | any other document type: its in-app list (K5)        |
 * |     |                  | its entries are decided; a Presence Incident card  |                                                      |
 * |     |                  | to the Away-day incidents tool ([Approvals.lead]); |                                                      |
 * |     |                  | a Field Face Capture card to Faces to check (for a |                                                      |
 * |     |                  | figure only: Inbox and alerts never carry one)     |                                                      |
 * | K7  | its icon         | a Field Attendance Entry card with an "=" filter on | anything else: by where the card leads, never by the |
 * |     |                  | `state` for the engineer's state: the hourglass    | words of its label                                   |
 * | K8  | skipped (R22)    | for the admin: each skipped card by its name with  | a reason this app does not know, a damaged entry:    |
 * |     |                  | its `reason` in words ([why])                      | "a reason this app does not know"; never hidden      |
 * | K9  | its list's facts | `opens` "approval": a row opens the whole document; | a fact missing (an older server) or of another kind: |
 * |     |                  | `submittable`, `title_field`, `code_names`: what a | the strict side: plain rows, no stage, no title, the |
 * |     |                  | row says (DocLists L3)                             | record's name taken for a code                       |
 */

/** One Number Card the server lists for the person. [args] are sent as they came, each as JSON. */
data class NumberCard(
    val name: String,
    val label: String,
    val currency: String?,
    val money: Boolean,
    /** The card's aggregate, as the server names it ("Count", "Sum", "Average", ...). */
    val function: String,
    val call: String,
    val args: Map<String, Any?>,
    /** The card's document type (a Document Type card), for its in-app list (K5). */
    val doctype: String?,
    /** The card's filters exactly as they came: a list of conditions or an object of field to value (K5); anything else: no list. */
    val filters: Any?,
    /** A child-table card counts rows of [doctype] inside this parent type: no list of its own (K5). */
    val parent: String? = null,
    /** K9: the records behind it have approval steps the app opens (the server's `opens`); else its rows are plain text. */
    val opensApproval: Boolean = false,
    /** K9: its documents can be submitted, so Draft, Submitted and Cancelled say something true. */
    val submittable: Boolean = false,
    /** K9: the field with the readable title, only one this person may read. */
    val titleField: String? = null,
    /** K9: a record's name is a random code, which says nothing to a person. */
    val codeNames: Boolean = true,
)

/** K8: a card that is not shown, by its name, and the server's (or the phone's) reason code. */
data class SkippedCard(val name: String, val reason: String?)

/** The person's cards; [notShown]: how many the server or the phone could not show; [skipped]: each, with why (K8). */
data class CockpitList(val cards: List<NumberCard>, val notShown: Int, val skipped: List<SkippedCard> = emptyList())

object Cockpit {
    const val CARDS = "erpnext_drive_integrations.phone_app.api.cockpit_cards"
    const val GET_RESULT = "frappe.desk.doctype.number_card.number_card.get_result"

    /** At most this many cards per person (the server's own limit). */
    const val MOST = 12

    private val DOCTYPE = Regex("[A-Za-z][A-Za-z ]{0,60}")

    private fun map(value: Any?): Map<String, Any?>? = (value as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value }

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /**
     * K2: whether the phone may call [call] for a card of [type]: only ERPNext's own `get_result` for a Document Type
     * card. A Custom card names a method of its own; the phone calls none of them until one is really needed.
     */
    fun callable(type: String, call: String): Boolean = type == "Document Type" && call == GET_RESULT

    /** K1: `cockpit_cards`' answer; null when it cannot be read. */
    fun list(fields: Map<String, Any?>): CockpitList? {
        val cards = fields["cards"] as? List<*> ?: return null
        val skipped = fields["skipped"] as? List<*> ?: return null
        var refused = 0
        val why = skipped.map { item ->
            val row = map(item)
            SkippedCard(row?.text("name") ?: "A card", row?.text("reason"))
        }.toMutableList()
        val out = cards.mapNotNull { item ->
            val card = map(item) ?: return null
            val type = card.text("type") ?: return null
            val call = card.text("call") ?: return null
            val args = map(card["args"]) ?: return null
            val made = NumberCard(
                name = card.text("name") ?: return null,
                label = card.text("label") ?: return null,
                currency = card.text("currency"),
                money = card["money"] == true,
                function = card.text("function") ?: "",
                call = call,
                args = args,
                doctype = map(args["doc"])?.text("document_type"),
                filters = args["filters"],
                parent = map(args["doc"])?.text("parent_document_type"),
                opensApproval = card["opens"] == "approval",
                submittable = card["submittable"] == true,
                titleField = card.text("title_field"),
                codeNames = card["code_names"] != false,
            )
            if (callable(type, call)) {
                made
            } else {
                refused++
                why += SkippedCard(made.label, PHONE_REFUSED)
                null
            }
        }
        why += out.drop(MOST).map { SkippedCard(it.label, OVER_MOST) }
        return CockpitList(out.take(MOST), skipped.size + refused + (out.size - MOST).coerceAtLeast(0), why)
    }

    /** K3: the figure in the answer of a card's call (`value`, also a Custom card's {value}); null when unreadable. */
    fun figure(fields: Map<String, String?>): BigDecimal? = HrRead.decimal(fields["value"])

    const val COUNT = "Count"

    /** K4: the figure as the person reads it. A count is never money, whatever currency the card carries. */
    fun shown(card: NumberCard, value: BigDecimal): String = when {
        card.function == COUNT -> Money.indian(value, 0)
        card.money -> HrRead.money(value, card.currency)
        value.stripTrailingZeros().scale() <= 0 -> Money.indian(value, 0)
        else -> Money.indian(value, 2)
    }

    /**
     * K5: a card has an in-app list only with a document type that is a name, filters that are a list or an object (passed
     * on unchanged), no parent type, and no place of the app's own for its type (Inbox, a tool: a person without that
     * place sees the figure only, never a list that leads nowhere). Otherwise the card says so ([NO_LIST]).
     */
    fun listable(card: NumberCard): Boolean = card.doctype?.let(DOCTYPE::matches) == true && (card.filters is List<*> || card.filters is Map<*, *>) &&
        card.parent == null && inApp(card) == null

    const val NO_LIST = "No list for this."

    /** K8: the phone's own reasons, beside the server's codes. */
    const val PHONE_REFUSED = "phone_refused"
    const val OVER_MOST = "over_most"

    /** K8: a skipped card's reason in words, for the admin (`cockpit_cards` `skipped[].reason`, the owner's README). */
    fun why(reason: String?): String = when (reason) {
        "report_card" -> "it is a report card, which the phone cannot read"
        "dynamic_filters" -> "its filters are worked out by a script, which the phone cannot run"
        "custom_card" -> "it is a custom card whose method is not on the allowed list in Cockpit settings"
        "filters_invalid" -> "its filters cannot be read"
        "no_method" -> "its method no longer exists"
        "no_card" -> "the card no longer exists"
        "no_doctype" -> "its document type no longer exists"
        PHONE_REFUSED -> "the phone reads only ERPNext's own figure call, and this card names another"
        OVER_MOST -> "a person sees at most $MOST cards"
        else -> "a reason this app does not know"
    }

    /** K8: one line per skipped card, for the admin. */
    fun skippedLine(card: SkippedCard): String = "${Inbox.short(card.name)}: ${why(card.reason)}."

    private const val FACE_CAPTURE = "Field Face Capture"

    /** K6: the place in the app a card's entries are decided, by its document type; null when the app has none. */
    fun inApp(card: NumberCard): Lead? = if (card.doctype == FACE_CAPTURE) Lead.FACE_CHECKS else Approvals.lead(card.doctype)

    /** K7: the card counts the entries waiting for the engineer's check, by the server's fields only (never its label). */
    fun withEngineer(card: NumberCard): Boolean = card.doctype == Approvals.ATTENDANCE && (card.filters as? List<*>).orEmpty().any { item ->
        val filter = item as? List<*>
        filter?.getOrNull(1) == "state" && filter.getOrNull(2) == "=" && filter.getOrNull(3) == EntryState.WITH_ENGINEER.server
    }
}
