package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate

/*
 * Lists of documents in the app (R20, R29 of the web-only gaps plan; MD, 13 December 2026: everything in the app, no
 * "open it on the web"). Every list is read with Frappe's own `frappe.client.get_list` (GET) as the signed-in person,
 * so ERPNext's permissions decide every row and every field; nothing is kept on the phone. Each list is paged: [PAGE]
 * rows at a time, one more asked for to know whether more wait, "Show more" reads the next page.
 *
 * Path table (one test per row in DocListsTest, named by its number):
 *
 * | #   | Part                   | Valid row                                                | Invalid row / edge                                  |
 * |-----|------------------------|----------------------------------------------------------|-----------------------------------------------------|
 * | L1  | a Cockpit card's list  | the card's document type and its filters exactly as the  | a card whose document type is no name: no list      |
 * |     | (R20)                  | figure counts them, newest change first                   | (Cockpit.listable)                                  |
 * | L2  | paging                 | asks [PAGE] + 1 from `limit_start`, every order ending in | a start below 0: 0                                  |
 * |     |                        | `name`, so equal sort keys never repeat or skip a row;    |                                                     |
 * |     |                        | more when more came;                                      |                                                     |
 * |     |                        | only [PAGE] shown                                         |                                                     |
 * | L3  | a card list's row      | its title (number below), else its number, else (a code,  | not a list, a row without a name, a `docstatus` that |
 * |     |                        | Cockpit K9) the figure's name with the row's day and      | is no 0, 1 or 2: unreadable, never a shorter list   |
 * |     |                        | time; Draft, Submitted or Cancelled only where documents  |                                                     |
 * |     |                        | can be submitted; the day it changed                      |                                                     |
 * | L4  | people (HR, R29)       | Employee: ID, name, department, designation, status;      | a row without its ID: unreadable; the search's own   |
 * |     |                        | search by name or ID (`like`), at most [SEARCH_MAX]       | `%` and `_` are taken as letters, never wildcards    |
 * | L5  | a person's leave       | Leave Application of that employee, newest first: kind,  | a row of another employee, or without its dates or  |
 * |     |                        | dates, days, status                                       | kind: unreadable                                    |
 * | L6  | a person's attendance  | submitted Attendance of that employee, newest first:     | a row of another employee, or without its day or    |
 * |     |                        | day and status                                            | status: unreadable                                  |
 * | L7  | HR area (R29)          | HR (`hr`) or the HR Head (`hr_head`) by the server's      | anyone else: not offered (the server decides each   |
 * |     |                        | facts (Access.hrArea)                                     | read again)                                         |
 */

/**
 * One row of a list: [name] the document's ID (opened, never typed), [title] its first line, [line] the rest in words;
 * [facts] what a step or write on the row needs (`docstatus`, `status`, `modified`; core HrWrites and HrRequests), never shown.
 */
data class ListRow(val name: String, val title: String, val line: String, val facts: Map<String, String> = emptyMap())

/** One page of a list; [more]: more rows wait after it. */
data class ListPage(val rows: List<ListRow>, val more: Boolean)

/** What one list asks `get_list` for, apart from its page. [parse] turns one row into its [ListRow], or null when damaged. */
class DocList(val doctype: String, val fields: List<String>, val filters: Any?, val orderBy: String, val parse: (Map<String, Any?>) -> ListRow?, val orFilters: Any? = null)

object DocLists {
    const val LIST = "frappe.client.get_list"

    /** L2: the rows shown at a time. */
    const val PAGE = 20

    /** L4: the longest search. */
    const val SEARCH_MAX = 60

    const val EMPLOYEE = "Employee"
    const val LEAVE = "Leave Application"
    const val ATTENDANCE = "Attendance"

    private val DOCSTATUS = mapOf(0 to "Draft", 1 to "Submitted", 2 to "Cancelled")

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** A field that may be missing or empty, but no other kind (then the row is damaged: [Bad]). */
    private object Bad

    private fun Map<String, Any?>.optional(key: String): Any? = when (val v = this[key]) {
        null -> null
        is String -> v.trim().takeIf { it.isNotEmpty() }
        else -> Bad
    }

    private fun docstatus(value: Any?): Int? = (value as? Number)?.let(HrRead::decimal)?.let { d -> DOCSTATUS.keys.firstOrNull { BigDecimal(it).compareTo(d) == 0 } }

    /** L1, L3: a Cockpit card's list: its document type, its filters as the figure counts them. */
    fun card(card: NumberCard): DocList? {
        if (!Cockpit.listable(card)) return null
        return DocList(card.doctype!!, listOf("name", "docstatus", "modified") + listOfNotNull(card.titleField), card.filters, "modified desc, name desc", { row ->
            val name = row.text("name") ?: return@DocList null
            val status = DOCSTATUS[docstatus(row["docstatus"]) ?: return@DocList null]!!
            val changed = row.text("modified")?.let { Attendance.time(it) ?: return@DocList null }
            val title = card.titleField?.let { row.text(it) }
            val number = name.takeIf { !card.codeNames }
            val heading = (title ?: number)?.let(Inbox::short)
                ?: listOfNotNull(Inbox.short(card.label), changed?.let { Format.date(it.toLocalDate()) }, changed?.let { Format.time(it) }).joinToString(", ")
            // Two payments to one party on one day differ only by their number: it stands in the line where the title is the heading.
            ListRow(name, heading, listOfNotNull(number?.takeIf { title != null && title != it }?.let(Inbox::short), status.takeIf { card.submittable }, changed?.let { "changed ${Format.date(it.toLocalDate())}" }).joinToString(" · "))
        })
    }

    /** L4: a search as the person typed it, as a `like` value: trimmed, cut, `%`, `_` and `\` taken as letters. */
    fun like(search: String): String? = search.trim().take(SEARCH_MAX).takeIf { it.isNotEmpty() }
        ?.let { "%" + it.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" }

    /** L4: the people HR may read, found by [search] in the name or the ID. */
    fun people(search: String): DocList {
        val like = like(search)
        return DocList(
            EMPLOYEE, listOf("name", "employee_name", "department", "designation", "status"), emptyList<Any?>(), "employee_name asc, name asc", { row ->
                val id = row.text("name") ?: return@DocList null
                val words = listOf("employee_name", "department", "designation", "status").map { row.optional(it) }
                if (words.any { it === Bad }) return@DocList null
                val (name, department, designation, status) = words.map { it as String? }
                ListRow(id, Inbox.short(name ?: id), listOfNotNull(Inbox.short(id), department?.let(Inbox::short), designation?.let(Inbox::short), status?.let(Inbox::short)).joinToString(" · "))
            },
            orFilters = like?.let { listOf(listOf(EMPLOYEE, "employee_name", "like", it), listOf(EMPLOYEE, "name", "like", it)) },
        )
    }

    /** L5: [employee]'s leave requests, newest first. */
    fun leave(employee: String) = DocList(
        LEAVE, listOf("name", "employee", "leave_type", "from_date", "to_date", "total_leave_days", "status", "docstatus", "modified"), listOf(listOf(LEAVE, "employee", "=", employee)), "from_date desc, name desc", { row ->
            if (row.text("employee") != employee) return@DocList null
            val kind = row.text("leave_type") ?: return@DocList null
            val from = Attendance.day(row.text("from_date")) ?: return@DocList null
            val to = Attendance.day(row.text("to_date")) ?: return@DocList null
            val days = row["total_leave_days"]?.let { HrRead.decimal(it) ?: return@DocList null }
            val status = row.optional("status")
            if (status === Bad) return@DocList null
            val state = docstatus(row["docstatus"])
            val cancelled = state == 2
            ListRow(
                row.text("name") ?: return@DocList null, Inbox.short(kind),
                listOfNotNull(span(from, to), days?.let { "${it.stripTrailingZeros().toPlainString()} ${if (it.compareTo(BigDecimal.ONE) == 0) "day" else "days"}" }, if (cancelled) "Cancelled" else (status as String?)?.let(Inbox::short)).joinToString(" · "),
                facts(row, state, status as String?),
            )
        },
    )

    /** L6: [employee]'s submitted attendance days, newest first. */
    fun attendance(employee: String) = DocList(
        ATTENDANCE, listOf("name", "employee", "attendance_date", "status", "modified"), listOf(listOf(ATTENDANCE, "employee", "=", employee), listOf(ATTENDANCE, "docstatus", "=", 1)), "attendance_date desc, name desc", { row ->
            if (row.text("employee") != employee) return@DocList null
            val day = Attendance.day(row.text("attendance_date")) ?: return@DocList null
            val status = row.text("status") ?: return@DocList null
            ListRow(row.text("name") ?: return@DocList null, Format.date(day), Inbox.short(status), facts(row, 1, status))
        },
    )

    /** HR's writes (HrWrites HW4, HW7): the row's state and its `modified` as read, exactly as the server sent it. */
    private fun facts(row: Map<String, Any?>, docstatus: Int?, status: String?): Map<String, String> =
        listOfNotNull(docstatus?.let { "docstatus" to it.toString() }, status?.let { "status" to it }, row.text("modified")?.let { "modified" to it }).toMap()

    private fun span(from: LocalDate, to: LocalDate) = if (from == to) Format.date(from) else "${Format.date(from)} to ${Format.date(to)}"

    /** L2: `get_list`'s arguments for the page from [start] (each nested value as JSON text by [json]). */
    fun args(list: DocList, start: Int, json: (Any?) -> String): Map<String, String?> = listOfNotNull(
        "doctype" to list.doctype, "fields" to json(list.fields), "filters" to json(list.filters), "order_by" to list.orderBy,
        "limit_start" to start.coerceAtLeast(0).toString(), "limit_page_length" to (PAGE + 1).toString(),
        list.orFilters?.let { "or_filters" to json(it) },
    ).toMap()

    /** L2, L3: one page of rows; null when the answer or any row cannot be read. */
    fun page(list: DocList, value: Any?): ListPage? {
        val rows = (value as? List<*> ?: return null).map { item ->
            val row = (item as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
            list.parse(row) ?: return null
        }
        return ListPage(rows.take(PAGE), rows.size > PAGE)
    }
}
