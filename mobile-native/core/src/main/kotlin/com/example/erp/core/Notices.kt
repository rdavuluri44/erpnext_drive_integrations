package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeParseException

/** One notice of the Inbox's "For my information" (`team_tasks.inbox.items`, `inform`): the server's sentence, what it is about, when it came. */
data class InfoNotice(val key: String, val subject: String, val doctype: String?, val name: String?, val reason: String?, val at: LocalDateTime?)

/**
 * P325 (owner and MD, 21 December 2026): the notices that only inform, under "Waiting for me" in Inbox. A day closed at
 * the rejection as the supervisor's mistake (the server's reason [SUPERVISOR_MISTAKE], never the sentence) tells HR to
 * record it before payroll; those of one day fold into one row. Nothing here is kept on the phone.
 */
object Notices {
    const val ITEMS = "erpnext_drive_integrations.team_tasks.inbox.items"
    const val READ = "erpnext_drive_integrations.team_tasks.inbox.read"
    const val HEADING = "For my information"
    const val OPEN = "Open the problem"
    /** P24: the worker's notice of a day HR cancelled opens that one day (agreed by the owner, 23 December 2026). */
    const val OPEN_DAY = "Open the day"
    const val READ_ALL = "Mark all as read"
    const val EACH = "Tap to see each one."

    /** `exception_rules.HR_CLOSED_REASON` on the server. */
    const val SUPERVISOR_MISTAKE = "supervisor_mistake"

    /** P24: `exception_rules.DAY_CANCELLED_REASON` on the server: this notice is the worker's own, of a day HR cancelled. */
    const val DAY_CANCELLED = "day_cancelled"
    const val CLOSED_LINE = "A rejected day was closed as the supervisor's mistake"
    const val CLOSED_THAT_DAY = "If the worker worked that day, record it before payroll."

    fun closedOn(day: LocalDate) = "If the worker worked on ${Format.dayShort(day)}, record it before payroll."

    fun closedMany(count: Int) = "$count rejected days were closed as the supervisor's mistake. Record the days the workers worked, before payroll."

    /** The notices of an `items` answer's `inform`; an alert (the admin's own tool) or a damaged row is left out. Null: no list. */
    fun parse(value: Any?): List<InfoNotice>? = (value as? List<*>)?.mapNotNull { row ->
        val map = row as? Map<*, *> ?: return@mapNotNull null
        fun text(key: String) = (map[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }
        val key = text("key")?.takeIf { map["kind"] == "notice" } ?: return@mapNotNull null
        InfoNotice(key, text("subject") ?: text("title").orEmpty(), text("doctype"), text("name"), text("reason"), moment(text("at")))
    }

    private fun moment(text: String?): LocalDateTime? = try {
        text?.let { LocalDateTime.parse(it.replace(' ', 'T').substringBefore('.')) }
    } catch (e: DateTimeParseException) {
        null
    }

    /** The rows: the supervisor's-mistake notices of one day together, every other notice alone, in the server's order. */
    fun fold(notices: List<InfoNotice>): List<List<InfoNotice>> = notices.groupBy { if (it.reason == SUPERVISOR_MISTAKE) SUPERVISOR_MISTAKE to it.at?.toLocalDate() else it.key }.values.toList()

    /** The heading's number: the rows the person sees, not the notices folded into them. */
    fun count(notices: List<InfoNotice>): Int = fold(notices).size

    private fun closed(row: List<InfoNotice>) = row.first().reason == SUPERVISOR_MISTAKE

    fun title(row: List<InfoNotice>): String = when {
        row.size > 1 -> closedMany(row.size)
        closed(row) -> CLOSED_LINE
        else -> row.first().subject
    }

    /** The row's second line: the worked day for one closed day ([day] from its problem; unknown: "that day"), else when it came. */
    fun line(row: List<InfoNotice>, day: LocalDate?, now: LocalDateTime): String = when {
        row.size > 1 -> EACH
        closed(row) -> day?.let(::closedOn) ?: CLOSED_THAT_DAY
        else -> row.first().at?.let { Format.dateTime(it, now) }.orEmpty()
    }

    /** P24: the cancelled day this notice opens (the entry's name), by the server's reason only; null: not such a notice. */
    fun cancelledDay(notice: InfoNotice): String? = notice.name?.takeIf { notice.reason == DAY_CANCELLED && notice.doctype == Approvals.ATTENDANCE }

    /** Where one notice leads (the W5 rule, [Approvals.lead]): an attendance problem or Site zones; anything else opens nothing. */
    fun opens(notice: InfoNotice): Lead? = notice.name?.let { Approvals.lead(notice.doctype) }?.takeIf { it == Lead.EXCEPTIONS || it == Lead.ZONES }
}
