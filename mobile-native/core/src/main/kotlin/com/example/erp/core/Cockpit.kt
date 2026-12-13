package com.example.erp.core

import java.math.BigDecimal

/*
 * Cockpit's figures (P150; the owner, 1 December 2026; API.md "Crash reports and Cockpit cards"): the person's cards are
 * ERPNext's own Number Cards, chosen per role by the admin on the server (Cockpit Settings). `cockpit_cards` says which
 * exist for the person; the phone reads each figure by calling the card's `call` with its `args`, as the person, so
 * ERPNext's permissions decide what is counted. The phone never chooses a card by a title or a role of its own, never
 * keeps a figure, and shows a card only with the place it opens: the card's list on the web, until the app has it.
 *
 * Path table (one test per row in CockpitTest, named by its number):
 *
 * | #   | Part             | Valid row                                          | Invalid row / edge                                   |
 * |-----|------------------|----------------------------------------------------|------------------------------------------------------|
 * | K1  | the card list    | cards in the server's order, at most 12; skipped   | `cards` or `skipped` not a list, a card without name,|
 * |     |                  | ones only counted                                  | label or call, `args` no object: unreadable          |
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
 * | K5  | where it leads   | the list of its document type on the web, with its | other operators, odd field names or values: the list |
 * |     |                  | "=" filters                                        | without filters, and the card says it opens the full |
 * |     |                  |                                                    | list; a document type that is no name: the start page|
 * | K6  | in the app       | a Field Attendance Entry card leads to Inbox, where | any other document type: the web only                |
 * |     |                  | its entries are decided; a Presence Incident card  |                                                      |
 * |     |                  | to the Away-day incidents tool ([Approvals.lead])  |                                                      |
 * | K7  | its icon         | a Field Attendance Entry card with an "=" filter on | anything else: by where the card leads, never by the |
 * |     |                  | `state` for the engineer's state: the hourglass    | words of its label                                   |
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
    /** The card's document type (a Document Type card), for its place on the web. */
    val doctype: String?,
    val filters: List<Any?>,
)

/** The person's cards; [notShown]: how many the server or the phone could not show (the admin sees why). */
data class CockpitList(val cards: List<NumberCard>, val notShown: Int)

object Cockpit {
    const val CARDS = "erpnext_drive_integrations.phone_app.api.cockpit_cards"
    const val GET_RESULT = "frappe.desk.doctype.number_card.number_card.get_result"

    /** At most this many cards per person (the server's own limit). */
    const val MOST = 12

    /** The web's start page: Frappe 16's desk. */
    const val DESK = "/desk"

    private val DOCTYPE = Regex("[A-Za-z][A-Za-z ]{0,60}")
    private val FIELD = Regex("[a-z_][a-z0-9_]{0,63}")
    private val VALUE = Regex("[A-Za-z0-9 ._-]{1,80}")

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
                filters = args["filters"] as? List<*> ?: emptyList<Any?>(),
            )
            if (callable(type, call)) {
                made
            } else {
                refused++
                null
            }
        }
        return CockpitList(out.take(MOST), skipped.size + refused + (out.size - MOST).coerceAtLeast(0))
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

    /** K5: the card's place on the web, as a path on the server: its list with its "=" filters, or the start page. */
    fun webPath(card: NumberCard): String {
        val type = card.doctype?.takeIf { DOCTYPE.matches(it) } ?: return DESK
        val list = "$DESK/" + type.lowercase().replace(' ', '-')
        val pairs = card.filters.map { item ->
            val filter = item as? List<*> ?: return list
            val field = filter.getOrNull(1) as? String
            val value = when (val v = filter.getOrNull(3)) {
                is String -> v
                is Number -> HrRead.decimal(v)?.toPlainString()
                else -> null
            }
            if (filter.getOrNull(2) != "=" || field == null || !FIELD.matches(field) || value == null || !VALUE.matches(value)) return list
            field + "=" + value.replace(" ", "%20")
        }
        return if (pairs.isEmpty()) list else list + "?" + pairs.joinToString("&")
    }

    /**
     * K5: the card opens its document type's whole list, because its filters could not be carried, so the list shows
     * more than the figure counts. Not for the start page (a document type that is no name): that is no list at all.
     */
    fun opensFullList(card: NumberCard): Boolean = card.filters.isNotEmpty() && webPath(card).let { it != DESK && '?' !in it }

    /** K6: the place in the app a card's entries are decided, by its document type; null when the app has none. */
    fun inApp(card: NumberCard): Lead? = Approvals.lead(card.doctype)

    /** K7: the card counts the entries waiting for the engineer's check, by the server's fields only (never its label). */
    fun withEngineer(card: NumberCard): Boolean = card.doctype == Approvals.ATTENDANCE && card.filters.any { item ->
        val filter = item as? List<*>
        filter?.getOrNull(1) == "state" && filter.getOrNull(2) == "=" && filter.getOrNull(3) == EntryState.WITH_ENGINEER.server
    }
}
