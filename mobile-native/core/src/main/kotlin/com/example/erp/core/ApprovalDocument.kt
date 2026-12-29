package com.example.erp.core

import java.math.BigDecimal

/**
 * R11, R13, R15 (P-B1, MD 13 Dec: everything in the app): the whole document behind one approval, read before
 * deciding, and the corrected copy (amendment) of a cancelled one. The server's P238 calls (contract b584ec7f6d4e):
 * `approval_document` (GET, as the person: the fields the printed form shows, every table with its lines, at most 500
 * a table with `more`, the attachments; numbers as exact decimal text) and `approval_amend` (POST, a signed decision
 * like `approval_decide`: on the key phone, after the day's check-in, on the version seen, with a reason, once per
 * request ID). One attachment's bytes come through Frappe's own `download_file` (the web's permission check). Nothing
 * is kept on the phone: an opened attachment lives in the app's private folder until Close or the next lock.
 *
 * Path table (one test per row in ApprovalDocumentTest; the screen's side in ServerApprovalsTest):
 *
 * | Row | What comes                                                      | The app                                                              |
 * |:----|:----------------------------------------------------------------|:---------------------------------------------------------------------|
 * | D1  | `fields`: field, label, type, value                             | each in the server's order, by its label                             |
 * | D2  | `tables`: columns and rows, `more`                              | one table each; a row named by its item, description or account, then its other columns in order; `more`: said that only the first 500 lines came |
 * | D3  | Currency, Float, Percent: exact decimal text; Int; Check        | Currency with Indian grouping and every decimal sent, never rounded; Float as sent; Percent with "%"; Int as sent; Check Yes or No |
 * | D3c | Date, Datetime                                                  | in the app's own date and time format (`Format`); one that cannot be read: as sent |
 * | D4  | header: title, state, docstatus, amount, currency, money, amended_from | the amount through Money.shown; Draft, Submitted or Cancelled said; "Amended from" named; a money document without its amount or its currency: the last guard's words, never rupees guessed |
 * | D3b | a Currency value's own currency (`currency` on a field, `currencies` by line), null when left out | its code; left out: "currency not sent", never rupees; an older server sending none: the value alone, no blanket label |
 * | D5  | text with markup, hidden or turning characters, very long text | tags and hidden characters gone; at most [VALUE_MAX] characters, "… (shortened)" when cut |
 * | D5b | `truncated` on a field, or `truncated` [{row, field}] on a table | "(shortened)" after that text                                       |
 * | D6  | another document, a damaged part, or not a document at all     | unreadable: nothing is shown as this document, never a shorter page  |
 * | D6b | an answer past [ANSWER_BYTES]                                  | "too large for the phone" ([TOO_LARGE]), no Try again                 |
 * | D7  | `attachments`: file_name, file_url, size                        | each by its name and size; one without its address or size, or larger than 100 MB (Jmap.FILE_BYTES), is named, not opened; on mobile data a file over 20 MB is asked about first |
 * | D8  | opening an attachment                                           | a picture or a PDF opens inside the app once its first bytes match; any other kind is named, with why it does not open yet |
 * | D9  | a cancelled document (docstatus 2)                              | "Make a corrected copy" with a reason (5 to 500 characters), one fingerprint, one request ID kept for Try again; a money document without its amount: not offered |
 * | D10 | `approval_amend`'s answers                                      | done (the new draft named; `repeated` the same), each refusal in plain words; a lost answer: Try again with the same ID |
 */
data class DocLine(val label: String, val value: String)

/** One row of a table: its name (item, description, account) and its other filled columns. */
data class DocRow(val name: String, val lines: List<DocLine>)

/** [more]: the server sent only its first 500 lines. */
data class DocTable(val label: String, val rows: List<DocRow>, val more: Boolean)

/** One attachment. [url] and [size] are null when it cannot be fetched (D7). */
data class DocFile(val name: String, val url: String?, val size: Long?, val view: DriveView)

data class WholeDocument(
    val doctype: String,
    val name: String,
    val title: String?,
    val state: String?,
    /** 0 draft, 1 submitted, 2 cancelled. */
    val docstatus: Int,
    val version: String,
    val amount: BigDecimal?,
    val currency: String?,
    val money: Boolean,
    val amendedFrom: String?,
    val lines: List<DocLine>,
    val tables: List<DocTable>,
    val files: List<DocFile>,
)

/** The whole document's reading: the document, or the sentence, whether Try again can help, and [unread] when a pass reads it again by itself (Recovery R13; null: a refusal or a damaged answer). */
sealed interface DocGot {
    data class Yes(val document: WholeDocument) : DocGot
    data class No(val sentence: String, val again: Boolean = true, val unread: Unread? = null) : DocGot
}

/** What one amendment sends, apart from its request ID: a Try again resends exactly this. */
data class Amendment(val doctype: String, val name: String, val version: String, val reason: String)

object ApprovalDocument {
    private const val API = "erpnext_drive_integrations.notifications.api."
    const val READ = API + "approval_document"
    const val AMEND = API + "approval_amend"
    const val FETCH = "frappe.core.doctype.file.file.download_file"

    /** D5: the most characters of one value on the page. */
    const val VALUE_MAX = 2000

    /** D5b: after a text the server or the app shortened. */
    const val SHORTENED = "(shortened)"

    /** D3b: after an amount whose currency the server left out. */
    const val NO_CURRENCY = "currency not sent"

    /** Rows of one table drawn at a time; "Show more lines" draws the next. */
    const val ROWS_AT_ONCE = 50

    /** D9: the server's `AMEND_REASON`. */
    const val REASON_MIN = 5
    const val REASON_MAX = 500

    const val UNREADABLE = "The whole document could not be read: no connection, or the answer was damaged."
    const val NO_FILES = "No attachments."
    const val NOT_SHOWN = "The app shows pictures and PDF files. This kind of file does not open on the phone yet."
    const val NO_ADDRESS = "This attachment has no file the app can fetch."
    const val NOT_WHAT_IT_SAYS = "This file is not the kind its name says, so it is not shown."
    const val FILE_NOT_ALLOWED = "The company system did not let you open this attachment."
    const val MORE_LINES = "This table has more lines than the company system sends to the phone at once (up to 500). Only those are shown."
    const val AMOUNT_MISSING = "The company system did not send this document's amount to you. Ask your admin to let your role read the amount."
    const val REASON_SHORT = "Write why, in at least 5 characters."

    /** D10, SD6: a signed corrected copy the outbox keeps and sends by itself. */
    const val KEPT = "Corrected copy saved on the phone. It will send by itself."
    const val CURRENCY_MISSING = "Currency not sent: the company system did not send the currency of this amount to you."
    const val TOO_LARGE = "This document is too large for the phone to read at once. Ask the sender to split it, or ask your admin."
    const val FILE_TOO_BIG = "This file is larger than 100 MB, so it does not open on the phone."

    /** D7: the largest attachment fetched (Mail's and Drive's limit, Jmap.FILE_BYTES). */
    const val FILE_BYTES = Jmap.FILE_BYTES

    /** D6b: the most bytes of one `approval_document` answer (the transport's own limit for this call). */
    const val ANSWER_BYTES = 8 * 1_048_576

    /** D6b: the transport's own code for an answer past [ANSWER_BYTES]. */
    const val TOO_LARGE_CODE = "document_too_large"

    /** D2: the columns that name a row, the first one filled wins. */
    private val ROW_NAMES = listOf("item_name", "item_code", "description", "account_head", "account", "expense_type", "leave_type")

    private val TAG = Regex("<[^>]*>")
    private val SPACES = Regex("\\s+")
    private val ENTITIES = mapOf("&nbsp;" to " ", "&lt;" to "<", "&gt;" to ">", "&quot;" to "\"", "&#39;" to "'", "&amp;" to "&")
    private val DECIMAL = Regex("-?\\d+(\\.\\d+)?")

    /** A thrown "unreadable": one damaged part makes the whole answer unreadable, never a shorter page. */
    private class Damaged : RuntimeException()

    fun args(doctype: String, name: String): Map<String, String?> = mapOf("doctype" to doctype, "name" to name)

    fun fetchArgs(file: DocFile): Map<String, String?> = mapOf("file_url" to file.url)

    private fun Map<*, *>.string(key: String): String? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().ifEmpty { null }
        else -> throw Damaged()
    }

    private fun Map<*, *>.must(key: String): String = string(key) ?: throw Damaged()

    private fun list(value: Any?): List<Map<*, *>> = when (value) {
        null -> emptyList()
        is List<*> -> value.map { it as? Map<*, *> ?: throw Damaged() }
        else -> throw Damaged()
    }

    private fun whole(value: Any?): Long? = when (value) {
        null -> null
        is Int -> value.toLong()
        is Long -> value
        is String -> value.trim().toLongOrNull() ?: throw Damaged()
        is Double -> value.takeIf { it % 1.0 == 0.0 }?.toLong() ?: throw Damaged()
        else -> throw Damaged()
    }

    private fun yes(value: Any?): Boolean = when (value) {
        null, false, "false" -> false
        true, "true" -> true
        else -> throw Damaged()
    }

    /** D1 to D7: `approval_document`'s answer for [doctype] [name]; null when it is not that document or is damaged. */
    fun document(answer: Map<String, Any?>, doctype: String, name: String): WholeDocument? = try {
        if (answer["doctype"] != doctype || answer["name"] != name) throw Damaged()
        val amount = answer.string("amount")?.let { if (DECIMAL.matches(it)) BigDecimal(it) else throw Damaged() }
        val lines = list(answer["fields"]).mapNotNull { f ->
            line(f.must("label"), f.string("type"), f["value"], if (f.containsKey("currency")) Code(code(f.string("currency"))) else null, yes(f["truncated"]))
        }
        val tables = list(answer["tables"]).map { t ->
            val columns = list(t["columns"]).map { c -> Column(c.must("field"), c.must("label"), c.string("type")) }
            val rows = list(t["rows"])
            // D3b: each line's own currencies, by the same index (null: an older server that sends none).
            val currencies = if (t.containsKey("currencies")) list(t["currencies"]).also { if (it.size != rows.size) throw Damaged() } else null
            // D5b: the cells the server shortened.
            val cut = list(t["truncated"]).map { c -> (whole(c["row"]) ?: throw Damaged()).toInt() to c.must("field") }.toSet()
            DocTable(clean(t.must("label")), rows.mapIndexed { i, r -> row(r, columns, i, currencies?.get(i), cut) }, yes(t["more"]))
        }
        WholeDocument(
            doctype, name, answer.string("title")?.let(Inbox::short), answer.string("state")?.let(Inbox::short),
            whole(answer["docstatus"])?.toInt()?.takeIf { it in 0..2 } ?: throw Damaged(), answer.must("version"),
            amount, code(answer.string("currency")), yes(answer["money"]), answer.string("amended_from")?.let(Inbox::short),
            lines, tables, files(answer["attachments"]) ?: throw Damaged(),
        )
    } catch (e: Damaged) {
        null
    }

    /** D3b, D4: a currency that is only hidden characters is a missing one, never an empty code. */
    private fun code(text: String?): String? = text?.let(Inbox::short)?.trim()?.ifEmpty { null }

    private class Column(val field: String, val label: String, val type: String?)

    /** D3b: the server's word on one value's currency: [code] null means it was left out (the person may not read it). */
    private class Code(val code: String?)

    private fun row(map: Map<*, *>, columns: List<Column>, index: Int, currencies: Map<*, *>?, cut: Set<Pair<Int, String>>): DocRow {
        val named = ROW_NAMES.firstOrNull { text(map[it]) != null }
        val lines = columns.filter { it.field != named }.mapNotNull { c ->
            line(c.label, c.type, map[c.field], currencies?.let { Code(code(it.string(c.field))) }, (index to c.field) in cut)
        }
        return DocRow(named?.let { text(map[it]) }?.let { if ((index to named) in cut) "$it $SHORTENED" else it } ?: "Line ${index + 1}", lines)
    }

    /**
     * D3, D5: one value as the person reads it by its type; null when it holds nothing; throws on a damaged value. A
     * Currency value carries a code only when the server sends one for it ([currency]); one the server left out says
     * "currency not sent"; an older server's (no [currency] at all) shows the value alone. None is ever guessed.
     * [cut]: the server shortened this text.
     */
    private fun line(label: String, type: String?, value: Any?, currency: Code?, cut: Boolean): DocLine? {
        val shown = when {
            value == null -> null
            value is Map<*, *> || value is List<*> -> throw Damaged()
            type == "Check" -> when (value) {
                true, "true" -> "Yes"
                false, "false" -> "No"
                else -> throw Damaged()
            }
            type == "Currency" || type == "Float" || type == "Percent" -> {
                val text = (value as? String)?.trim()?.takeIf { DECIMAL.matches(it) } ?: throw Damaged()
                val n = BigDecimal(text)
                when (type) {
                    "Currency" -> {
                        val plain = Money.indian(n, n.scale().coerceIn(0, Money.MOST_DECIMALS))
                        when {
                            currency == null -> plain
                            currency.code == null -> "$plain ($NO_CURRENCY)"
                            else -> Money.shown(n, currency.code)
                        }
                    }
                    "Percent" -> n.toPlainString() + "%"
                    else -> n.toPlainString()
                }
            }
            type == "Int" -> whole(value).toString()
            // P363: a date in the app's own way (`date_format`); one that cannot be read is shown as sent.
            type == "Date" -> Attendance.day(value as? String)?.let(Format::date) ?: text(value.toString())
            type == "Datetime" -> Attendance.time(value as? String)?.let { "${Format.date(it.toLocalDate())}, ${Format.time(it)}" } ?: text(value.toString())
            else -> text(value as? String ?: value.toString())
        }
        return shown?.let { DocLine(clean(label), if (cut) "$it $SHORTENED" else it) }
    }

    private fun clean(label: String) = text(label) ?: "Field"

    /** D5: a text someone wrote, made safe to show: no markup, no hidden or turning characters, at most [VALUE_MAX]. */
    fun text(value: Any?): String? {
        var plain = (value as? String ?: return null).replace(TAG, " ")
        for ((entity, char) in ENTITIES) plain = plain.replace(entity, char)
        val clean = plain.split(SPACES).map(Inbox::short).filter { it.isNotEmpty() }.joinToString(" ")
        if (clean.isEmpty()) return null
        return if (clean.length <= VALUE_MAX) clean else clean.substring(0, if (Character.isHighSurrogate(clean[VALUE_MAX - 1])) VALUE_MAX - 1 else VALUE_MAX) + "… $SHORTENED"
    }

    /** D7: the attachments; null when the list cannot be read. */
    fun files(list: Any?): List<DocFile>? = try {
        list(list).map { map ->
            val url = map.string("file_url")?.takeIf { it.startsWith("/") && it.none(Char::isISOControl) }
            val name = text(map["file_name"]) ?: url?.substringAfterLast('/')?.let(::text) ?: "Attachment"
            DocFile(name, url, whole(map["size"])?.takeIf { it > 0 }, view(name))
        }
    } catch (e: Damaged) {
        null
    }

    /** D8: how an attachment opens, by its name's ending (its first bytes are checked again once fetched). */
    fun view(name: String): DriveView = when (name.substringAfterLast('.', "").lowercase(java.util.Locale.ROOT)) {
        "pdf" -> DriveView.PDF
        "png", "jpg", "jpeg", "gif", "webp" -> DriveView.PICTURE
        else -> DriveView.NOT_SHOWN
    }

    /** D7, D8: why an attachment is not fetched; null when it may be. */
    fun notOpened(file: DocFile): String? = when {
        file.view != DriveView.PICTURE && file.view != DriveView.PDF -> NOT_SHOWN
        file.url == null || file.size == null -> NO_ADDRESS
        file.size > FILE_BYTES -> FILE_TOO_BIG
        else -> null
    }

    /** "bill.pdf · 840 KB"; no size when it is unknown. */
    fun fileLine(file: DocFile): String = listOfNotNull(file.name, file.size?.let(DriveFiles::size)).joinToString(" · ")

    /** D4: the amount as the person reads it, or the last guard's words; null for a document without one. */
    fun amountLine(doc: WholeDocument): String? = when {
        doc.amount == null -> if (doc.money) AMOUNT_MISSING else null
        doc.currency != null -> Money.shown(doc.amount, doc.currency)
        doc.money -> CURRENCY_MISSING
        else -> Money.indian(doc.amount, doc.amount.scale().coerceIn(0, Money.MOST_DECIMALS))
    }

    /** D4: a money document whose amount or currency did not come: the last guard (no corrected copy from here). */
    fun moneyMissing(doc: WholeDocument): Boolean = doc.money && (doc.amount == null || doc.currency == null)

    /** D4: the document's stage in words, with its workflow state. */
    fun stage(doc: WholeDocument): String = when (doc.docstatus) {
        2 -> "Cancelled"
        1 -> "Submitted"
        else -> "Draft"
    } + (doc.state?.let { " · $it" } ?: "")

    // ---------- D9, D10: a corrected copy of a cancelled document ----------

    /** D9: offered only for a cancelled document whose amount, if it is money, came. */
    fun amendable(doc: WholeDocument): Boolean = doc.docstatus == 2 && !moneyMissing(doc)

    /** D9: why the typed reason cannot go yet; null when it can. */
    fun reasonProblem(reason: String): String? = if (reason.split(SPACES).filter { it.isNotEmpty() }.joinToString(" ").length < REASON_MIN) REASON_SHORT else null

    fun amendment(doc: WholeDocument, reason: String): Amendment = Amendment(doc.doctype, doc.name, doc.version, reason.trim().take(REASON_MAX))

    fun amendArgs(a: Amendment, requestId: String): Map<String, String?> =
        mapOf("doctype" to a.doctype, "name" to a.name, "version" to a.version, "reason" to a.reason, "request_id" to requestId)

    /** One request ID per amendment as sent. */
    fun key(a: Amendment): String = listOf("amend", a.doctype, a.name, a.version, a.reason).joinToString("\n")

    /** D9: exactly what the fingerprint signs. */
    fun question(doc: WholeDocument, reason: String): String =
        "Make a corrected copy of ${Inbox.short(doc.name)}" + (doc.title?.let { ": $it" } ?: "") + ". Reason: " + Inbox.short(reason)

    /** D10: the answer to an amendment, for the person. [amended]: an `already_amended` refusal's new draft. */
    fun said(result: SaveResult, code: String?, amended: String?): Said = when {
        result.kept -> Said(KEPT, false, keepId = true, kept = true)
        result.outcome == Outcome.SAVED || result.outcome == Outcome.STORED_DIFFERENTLY ->
            result.fields.takeIf { it["code"] == "done" }?.get("name")
                ?.let { Said("Done: the corrected copy ${Inbox.short(it)} is made as a draft. The sender checks it and sends it for approval again.", true) }
                ?: Said("The answer could not be read, so the app cannot tell whether it was done. Tap Try again: it is the same request, so it is done only once.", false, keepId = true)
        else -> when (code) {
            "not_cancelled" -> Said("Only a cancelled document gets a corrected copy. Cancel it first on its approval page. Nothing was made.", false)
            "already_amended" -> Said("A corrected copy was made already" + (amended?.let { ": ${Inbox.short(it)}" } ?: "") + ". Nothing new was made.", false)
            "amend_off" -> Said("Your company does not make corrected copies of this kind of document in the app. Ask your admin. Nothing was made.", false)
            "not_allowed" -> Said("You may not make a corrected copy of this document. Nothing was made.", false)
            "changed" -> Said("This document changed after you opened it. Nothing was made. It has been read again: look at it, then try again.", false, lookAgain = true)
            "busy" -> Said("Someone else is working on this document right now. Nothing was made yet. Try again in a moment: it is the same request, so it happens once.", false, keepId = true)
            "reason_needed" -> Said("Write why, in at least 5 characters. Nothing was made.", false)
            "no_workflow" -> Said("This document has no approval steps any more. Nothing was made.", false)
            "own_screen" -> Said("This document is handled in its own screen, not here. Nothing was made.", false)
            "not_found" -> Said("This document could not be found. It may be gone. Nothing was made.", false)
            "version_needed", "request_id_needed" -> Said("This copy of the app sent the request without what the company system needs. Nothing was made. Update the app.", false)
            "request_id_mismatch" -> Said("The app sent this request under another one's number. Nothing was made. Open the document again.", false)
            "refused" -> Said(result.sentence + " Nothing was made.", false)
            else -> OtherApprovals.refusalSaid(code)?.let { Said(it.sentence.replace("Nothing was decided.", "Nothing was made."), false) } ?: when (result.outcome) {
                Outcome.NOT_SIGNED_IN -> Said("You are signed out. Sign in again; nothing was made.", false)
                Outcome.NOT_ALLOWED -> Said("You may not make a corrected copy of this document. Nothing was made.", false)
                Outcome.REFUSED -> Said(result.sentence + " Nothing was made.", false)
                // No connection, a lost answer, a server failure: it may have been made; the same request again.
                else -> Said(result.sentence, false, keepId = true)
            }
        }
    }
}
