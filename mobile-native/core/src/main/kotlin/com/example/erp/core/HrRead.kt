package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.YearMonth

/*
 * My HR against the real server, the reading part (asking for and cancelling leave, R1 and P145 of 13 December 2026,
 * are in `LeaveSend`, MyHr.kt). It reads what the server really offers, as the signed-in person, and turns each
 * answer into what the screen shows. A damaged answer is "unreadable", never empty or zero; a part that cannot be read
 * says why on its own and never hides the others.
 *
 * Calls (checked on 2 December 2026 against the owner's API.md at ead47fb and Frappe HR's own `hrms/api/__init__.py`,
 * branch version-16; nothing here is a call of our own making):
 * - `custom_hr.api.bootstrap` (GET): `employee`, the person's own Employee ID;
 * - `hrms.api.get_leave_balance_map` (GET): {kind: {allocated_leaves, balance_leaves}} of the signed-in person;
 * - `hrms.api.get_leave_applications` (GET, `employee`, `limit`): the person's requests (not cancelled ones: HRMS leaves
 *   out docstatus 2), through Frappe's own permission check; older ones by asking again with a larger `limit` (R5);
 * - `custom_hr.api.my_attendance` (GET): the person's own check-ins, newest first, at most 100;
 * - `hrms.api.get_holidays_for_employee` (GET, `employee`): the holidays of the person's list, weekly days off left out;
 * - `frappe.client.get_list` on Salary Slip (GET): the person's submitted payslips; P144 lets nobody but the person,
 *   the HR Head and the admin read one, and the app keeps only rows of its own Employee ID;
 * - `custom_hr.pay_privacy.my_pay_details` (GET): the person's own salary package and bank details.
 *
 * Path table (written before the code; one test per row in HrReadTest, named by its number):
 *
 * | #   | Part                 | Valid row                                          | Invalid row / edge                                    |
 * |-----|----------------------|----------------------------------------------------|-------------------------------------------------------|
 * | W1  | why a part is missing| 2xx: none                                          | no connection; 401 and a redirect: signed out; 403:   |
 * |     |                      |                                                    | not allowed; `not_available`: switched off; 404: not  |
 * |     |                      |                                                    | offered; 5xx and the rest: the server failed          |
 * | B1  | leave balances       | kinds sorted by name, half days kept exactly       | a kind without `balance_leaves`, a text that is no    |
 * |     |                      | (4.5); no allocation: null; a negative balance     | number, a value that is no object, an empty name:     |
 * |     |                      | stays negative; no kinds: an empty list            | unreadable (null), never zero                         |
 * | R1  | my requests          | my rows, newest first; an unknown status word is   | a row of another Employee ID: the whole list is       |
 * |     |                      | Unknown (no action); a half day with its date      | unreadable (fail closed); a missing date or days: same|
 * | M1  | my attendance by month| each month's check-ins by state; the B30 setting  | a month of the oldest row when 100 came back is       |
 * |     |                      | words a not-yet-approved one "waiting" or "present"| "maybe incomplete"; an unknown state is counted apart |
 * | M2  | months offered       | the months that have check-ins, and this month,    | none: this month only                                 |
 * |     |                      | newest first                                       |                                                       |
 * | H1  | holidays             | dated rows; an empty description is "Holiday";     | a row without a date: unreadable                      |
 * |     |                      | HTML in it becomes plain text (tags out, entities) |                                                       |
 * | P1  | payslips             | my submitted slips, newest first, net pay exact    | a row of another Employee ID, or a `docstatus` that   |
 * |     |                      |                                                    | is not 1: unreadable (P144); a net pay that is no     |
 * |     |                      |                                                    | number: that slip says so, no zero                    |
 * | P2  | pay and bank details | each of my Employee records; empty fields are "not | a record without `employee`, a CTC that is no number: |
 * |     |                      | set"                                               | unreadable                                            |
 * | P3  | masking              | 8 characters or more: only the last 4 shown        | 7 or fewer: nothing of it shown; spaces ignored       |
 * | P4  | money                | INR: ₹1,50,000.00; another currency its code before| an amount is never shown as floating point; no        |
 * |     |                      | the Indian grouping (Money.shown, at least 2       | currency (or only hidden characters): the figure and  |
 * |     |                      | decimals, every one sent)                          | "(currency not sent)", never ₹                        |
 */

/** Why a part of a page cannot be shown. Each has its one sentence; a missing part is never shown as empty or zero. */
enum class Why(val sentence: String) {
    NO_CONNECTION("No connection. This is read live from the company system and is not kept on this phone."),
    SIGNED_OUT("You are signed out. Sign in again."),
    NOT_ALLOWED("Not available for your account. Ask your admin."),
    SWITCHED_OFF("This is switched off in the company system. Ask your admin."),
    NOT_THERE("The company system does not offer this yet. Ask your admin."),
    SERVER_FAILED("The company system could not answer just now. Try again later."),

    /** b56: a reading asked to slow down (a 429). A save that got it keeps [SlowDown.SLOW_DOWN]: it may have arrived. */
    SLOW_DOWN(Recovery.NOT_HELPED),
    UNREADABLE("The answer could not be read, so nothing is shown. Ask your admin."),
    UNSAFE(com.example.erp.core.UNSAFE),
    CLOCK_WRONG(com.example.erp.core.CLOCK_WRONG),
}

/** One part of a page as read from the server: what it says, or why it cannot be shown. */
sealed interface Part<out T> {
    data class Shown<T>(val value: T) : Part<T>

    data class Missing(val why: Why) : Part<Nothing>
}

/** One payslip as the server lists it. [net] null: the amount could not be read, and none is shown. */
data class Slip(val id: String, val start: LocalDate, val end: LocalDate?, val net: BigDecimal?, val currency: String?)

/** One Employee record's pay and bank details (`my_pay_details`). Null fields are not set on the record. */
data class PayRecord(
    val employee: String,
    val name: String?,
    val currency: String?,
    val ctc: BigDecimal?,
    val mode: String?,
    val bank: String?,
    val account: String?,
    val iban: String?,
)

/** A month of the person's own check-ins. [partial]: the server's list may have stopped inside this month. */
data class MonthView(val month: YearMonth, val days: List<OwnEntry>, val approved: Int, val waiting: Int, val rejected: Int, val other: Int, val partial: Boolean)

object HrRead {
    const val BALANCES = "hrms.api.get_leave_balance_map"
    const val REQUESTS = "hrms.api.get_leave_applications"
    const val HOLIDAYS = "hrms.api.get_holidays_for_employee"
    const val LIST = "frappe.client.get_list"

    /** Every field [slips] reads, and so every field asked of Salary Slip: Frappe answers only the fields asked for. */
    val SLIP_FIELDS = listOf("name", "employee", "docstatus", "start_date", "end_date", "net_pay", "currency")
    const val PAY = "erpnext_drive_integrations.custom_hr.pay_privacy.my_pay_details"

    /** The requests read at once: enough for a year of anyone's leave; "Show older requests" asks for more (R5, LeaveSend.MORE). */
    const val REQUESTS_SHOWN = 50

    /** The payslips read at once: one year. */
    const val SLIPS_SHOWN = 12

    /** `my_attendance` answers at most this many check-ins (API.md). */
    const val ATTENDANCE_MOST = 100

    private val DECIMAL = Regex("-?\\d+(\\.\\d+)?")

    /** W1: why there is nothing to read in [reply], or null when it is an answer to read. */
    fun why(reply: Reply): Why? = when (reply) {
        is Reply.NoConnection -> Why.NO_CONNECTION
        is Reply.Unsafe -> if (reply.clock) Why.CLOCK_WRONG else Why.UNSAFE
        is Reply.Answer -> when {
            reply.status in 200..299 -> null
            reply.fields["code"] == "not_available" -> Why.SWITCHED_OFF
            reply.status == 401 || reply.status in 300..399 || reply.fields["code"] == "not_signed_in" -> Why.SIGNED_OUT
            reply.status == 403 -> Why.NOT_ALLOWED
            reply.status == 404 -> Why.NOT_THERE
            reply.status == 429 -> Why.SLOW_DOWN
            else -> Why.SERVER_FAILED
        }
    }

    /** A number as the server wrote it, exactly; null for anything else (a boolean is no number). */
    fun decimal(value: Any?): BigDecimal? = when (value) {
        is Boolean -> null
        is Double -> value.takeIf { it.isFinite() }?.let { BigDecimal(it.toString()) }
        is Float -> value.takeIf { it.isFinite() }?.let { BigDecimal(it.toString()) }
        is Int, is Long, is Short, is Byte -> BigDecimal(value.toString())
        is String -> value.trim().takeIf { DECIMAL.matches(it) }?.let(::BigDecimal)
        else -> null
    }

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /** A text field that may be empty or missing (null), but not of another kind (the whole answer is then unreadable). */
    private fun Map<String, Any?>.optional(key: String): Pair<Boolean, String?> = when (val value = this[key]) {
        null -> true to null
        is String -> true to value.trim().takeIf { it.isNotEmpty() }
        else -> false to null
    }

    private fun Map<String, Any?>.yes(key: String): Boolean = when (val value = this[key]) {
        is Boolean -> value
        is Number -> value.toInt() == 1
        is String -> value.trim() == "1"
        else -> false
    }

    private fun rows(value: Any?): List<Map<String, Any?>>? {
        val list = value as? List<*> ?: return null
        return list.map { item -> (item as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null }
    }

    /** B1: `get_leave_balance_map`'s answer (one field per kind of leave). */
    fun balances(fields: Map<String, Any?>): List<LeaveType>? = fields.entries.map { (name, value) ->
        if (name.isBlank()) return null
        val row = (value as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value } ?: return null
        val balance = decimal(row["balance_leaves"]) ?: return null
        val allocated = row["allocated_leaves"]?.let { decimal(it) ?: return null }
        LeaveType(name.trim(), balance, allocated)
    }.sortedBy { it.name }

    /** R1: `get_leave_applications`' rows, only the person's own ([me]); one row of anyone else makes it unreadable. */
    fun requests(value: Any?, me: String): List<LeaveRequest>? = rows(value)?.map {
        if (it.text("employee") != me) return null
        val (fine, reason) = it.optional("description")
        if (!fine) return null
        LeaveRequest(
            id = it.text("name") ?: return null,
            employee = me,
            type = it.text("leave_type") ?: return null,
            from = Attendance.day(it.text("from_date")) ?: return null,
            to = Attendance.day(it.text("to_date")) ?: return null,
            days = decimal(it["total_leave_days"]) ?: return null,
            state = LeaveState.of(it.text("status")),
            halfDay = it.yes("half_day"),
            halfDayDate = it.text("half_day_date")?.let { day -> Attendance.day(day) ?: return null },
            reason = reason,
            modified = it.text("modified").orEmpty(),
        )
    }?.sortedByDescending { it.from }

    /** H1: `get_holidays_for_employee`' rows, in date order. */
    fun holidays(value: Any?): List<Holiday>? = rows(value)?.map {
        val (fine, words) = it.optional("description")
        if (!fine) return null
        Holiday(Attendance.day(it.text("holiday_date")) ?: return null, words?.let(::plain)?.takeIf { text -> text.isNotEmpty() } ?: "Holiday")
    }?.sortedBy { it.date }

    /** P1: the Salary Slip rows, only [me]'s and only submitted ones (P144: anything else makes the list unreadable), newest first. */
    fun slips(value: Any?, me: String): List<Slip>? = rows(value)?.map {
        if (it.text("employee") != me || (it["docstatus"] as? Number)?.let(::decimal)?.compareTo(BigDecimal.ONE) != 0) return null
        val (fine, currency) = it.optional("currency")
        if (!fine) return null
        Slip(
            it.text("name") ?: return null,
            Attendance.day(it.text("start_date")) ?: return null,
            it.text("end_date")?.let { day -> Attendance.day(day) ?: return null },
            decimal(it["net_pay"]),
            currency,
        )
    }?.sortedByDescending { it.start }

    /** P2: `my_pay_details`' `employees`. */
    fun pay(value: Any?): List<PayRecord>? = rows(value)?.map {
        val texts = listOf("employee_name", "salary_currency", "salary_mode", "bank_name", "bank_ac_no", "iban").associateWith { key -> it.optional(key) }
        if (texts.values.any { (fine, _) -> !fine }) return null
        PayRecord(
            it.text("employee") ?: return null,
            texts.getValue("employee_name").second,
            texts.getValue("salary_currency").second,
            it["ctc"]?.let { ctc -> decimal(ctc) ?: return null },
            texts.getValue("salary_mode").second,
            texts.getValue("bank_name").second,
            texts.getValue("bank_ac_no").second,
            texts.getValue("iban").second,
        )
    }

    /** P3: an account number with only its last 4 characters shown, and only when it has at least 8; shorter: nothing of it. */
    fun mask(number: String): String {
        val plain = number.filterNot { it.isWhitespace() }
        return if (plain.length < 8) "••••" else "•••• " + plain.takeLast(4)
    }

    private val ENTITY = Regex("&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z]{2,6});")
    private val NAMED = mapOf("amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ")

    private val SPACES = Regex("\\s+")

    /** Every tag (from "<" to the next ">") as one space, in one pass: linear whatever the text holds. */
    private fun withoutTags(html: String): String {
        val out = StringBuilder(html.length)
        var inTag = false
        for (ch in html) {
            when {
                inTag -> if (ch == '>') inTag = false
                ch == '<' -> {
                    inTag = true
                    out.append(' ')
                }
                else -> out.append(ch)
            }
        }
        return out.toString()
    }

    /** H1: text that may hold HTML, as plain words: tags removed, entities decoded, spaces made one. */
    fun plain(html: String): String = ENTITY.replace(withoutTags(html)) { match ->
        val name = match.groupValues[1]
        val code = when {
            name.startsWith("#x") || name.startsWith("#X") -> name.drop(2).toIntOrNull(16)
            name.startsWith("#") -> name.drop(1).toIntOrNull()
            else -> null
        }
        when {
            code != null && Character.isValidCodePoint(code) && code >= 32 -> String(Character.toChars(code))
            code != null -> " "
            else -> NAMED[name.lowercase()] ?: match.value
        }
    }.replace(SPACES, " ").trim()

    /**
     * P4: an amount as the person reads it, exactly, the Indian way. A currency the server left out (or only hidden
     * characters) is never guessed as rupees: the figure alone with "(currency not sent)" (b111, as approvals' P6b).
     */
    fun money(amount: BigDecimal, currency: String?): String {
        // A number read from JSON has lost its written decimals: at least two, every one it still has.
        val exact = amount.setScale(maxOf(2, amount.scale())) // only ever more decimals: never rounds
        val code = currency?.let(Inbox::short)?.trim()?.ifEmpty { null }
            ?: return "${Money.indian(exact, exact.scale().coerceAtMost(Money.MOST_DECIMALS))} (${ApprovalDocument.NO_CURRENCY})"
        return Money.shown(exact, code)
    }

    /** M2: the months to look at: those with check-ins and this month, newest first. */
    fun months(entries: List<OwnEntry>, today: LocalDate): List<YearMonth> =
        (entries.map { YearMonth.from(it.attendanceDate) } + YearMonth.from(today)).distinct().sortedDescending()

    /** M1: one month of [entries] (the whole `my_attendance` answer), newest day first. */
    fun month(entries: List<OwnEntry>, month: YearMonth): MonthView {
        val days = entries.filter { YearMonth.from(it.attendanceDate) == month }.sortedByDescending { it.attendanceDate }
        val tones = days.map { EntryState.of(it.state).tone }
        // The server stops at its limit: the oldest month it reached, and any before, may have more check-ins.
        val oldest = entries.minOfOrNull { YearMonth.from(it.attendanceDate) }
        val partial = entries.size >= ATTENDANCE_MOST && oldest != null && !month.isAfter(oldest)
        return MonthView(
            month, days,
            approved = tones.count { it == Tone.GOOD },
            waiting = tones.count { it == Tone.WAITING },
            rejected = tones.count { it == Tone.WRONG },
            other = tones.count { it == Tone.CARE || it == Tone.PLAIN },
            partial = partial,
        )
    }

    /** B30: the words for a check-in not approved yet. */
    fun waitingWord(unapprovedWaiting: Boolean): String = if (unapprovedWaiting) "Waiting for approval" else "Present, not approved yet"
}
