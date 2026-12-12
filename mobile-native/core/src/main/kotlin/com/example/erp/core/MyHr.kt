package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.util.Locale

/*
 * My HR (plan of 28 November 2026, part 3.3; launch review of 30 November 2026, part 2): the person's own leave,
 * attendance by month, payslips and holidays. Everything here works on the person's own records as the server
 * gives them; the server (HRMS) decides again on every save, these rules only stop a request that would surely be
 * refused and say why in plain words.
 *
 * Path table (rule R1, written before the code; one test per row in MyHrTest, named by its number):
 *
 * | #   | Rule                  | Valid row                                         | Invalid row / edge                                   |
 * |-----|-----------------------|---------------------------------------------------|------------------------------------------------------|
 * | L1  | kind of leave         | a kind the person has                             | none chosen; a kind the person does not have         |
 * | L2  | dates                 | same first and last day: 1 day                    | no dates; last day before the first                  |
 * | L3  | not in the past       | first day today; yesterday when HR allows it      | yesterday when HR restricts back-dated leave         |
 * | L4  | half day              | one day: 0.5; a range with the half day inside it | half day outside the range; a range without its day  |
 * | L5  | counting days         | month end 30 Nov - 1 Dec: 2; leap day 2028: 3     | 28 Feb - 1 Mar in 2027 (no leap day): 2              |
 * | L6  | holidays              | a holiday inside is not counted; a kind that       | only holidays chosen: refused; a half day on a       |
 * |     |                       | counts holidays counts it                         | holiday takes nothing off                            |
 * | L7  | no overlap (mine)     | my rejected or cancelled request on the same days | my open or approved request overlaps: refused        |
 * |     |                       | someone else's request on the same days (R2)      | a half day and a full day on the same day: refused   |
 * |     |                       | ends the day before; two half days on one day     |                                                      |
 * | L8  | enough balance        | balance exactly enough; negative allowed; no pay  | half a day short: refused with both numbers          |
 * | L9  | reason length         | empty; exactly 500 characters                     | 501 characters                                       |
 * | S1  | states and actions    | my open request may be cancelled                  | someone else's open one (R2); approved, rejected,    |
 * |     |                       |                                                   | cancelled; an unknown status word: no action at all  |
 * | A1  | attendance by month   | present, holiday, on approved leave, absent       | today without check-in is not absent; future days    |
 * |     |                       |                                                   | and other months not counted; an entry on a holiday  |
 * |     |                       |                                                   | is present; two entries on one day are one day;      |
 * |     |                       |                                                   | leave not yet approved is not "on leave"             |
 * | A3  | not yet approved (B30)| "Waiting for approval" (the default), or present  | a rejected check-in is not presence: the day counts  |
 * |     |                       | when the setting says so                          | as if there were none                                |
 * | A2  | late                  | after shift start plus grace                      | exactly at start plus grace is not late; a night     |
 * |     |                       |                                                   | shift checked in after midnight is late by its date  |
 * | P1  | payslips              | net pay in Indian format, newest first            | an amount that cannot be read is never shown         |
 * | H1  | holidays              | from today on, in date order, the next few        | past ones are left out                               |
 * | X1  | what is sent          | the fields, half day as 1/0, the request ID       | no half-day date without a half day                  |
 *
 * Calls the screens will use (checked against the earlier Expo app in mobile/src/lib/my-hr.ts, not against HRMS 16):
 * `hrms.api.get_leave_balance_map`, `hrms.api.get_leave_applications`, `hrms.api.get_holidays_for_employee`,
 * `frappe.client.get_list` on Salary Slip, and `erpnext_drive_integrations.custom_hr.api.my_attendance`. The two
 * saves ([APPLY], [CANCEL]) do not exist on the server yet.
 */

/** A kind of leave and what is left of it, in days as the server counts them (half days included). */
data class LeaveType(
    val name: String,
    val balance: BigDecimal,
    val allocated: BigDecimal? = null,
    /** The kind lets the balance go below zero (HRMS Leave Type `allow_negative`). */
    val allowNegative: Boolean = false,
    /** Leave without pay (HRMS `is_lwp`): no balance needed. */
    val withoutPay: Boolean = false,
    /** Holidays inside the leave count as leave days (HRMS `include_holiday`). */
    val includeHolidays: Boolean = false,
)

/** HRMS's own status words, each with what it means here. An unknown word is never guessed: it allows nothing. */
enum class LeaveState(val status: String?, val word: String, val tone: Tone) {
    OPEN("Open", "Waiting", Tone.WAITING),
    APPROVED("Approved", "Approved", Tone.GOOD),
    REJECTED("Rejected", "Rejected", Tone.WRONG),
    CANCELLED("Cancelled", "Cancelled", Tone.PLAIN),
    UNKNOWN(null, "Unknown", Tone.CARE);

    companion object {
        fun of(status: String?): LeaveState = entries.firstOrNull { it.status != null && it.status == status?.trim() } ?: UNKNOWN
    }
}

/** One of the person's leave requests (HRMS Leave Application). [employee] is whose it is. */
data class LeaveRequest(
    val id: String,
    val employee: String,
    val type: String,
    val from: LocalDate,
    val to: LocalDate,
    val days: BigDecimal,
    val state: LeaveState,
    val halfDay: Boolean = false,
    val halfDayDate: LocalDate? = null,
    val reason: String? = null,
    /** The server's mark of the version shown; a cancel goes back with it. */
    val modified: String = "",
)

/** What the person filled in. Null: not chosen yet. */
data class LeaveForm(
    val type: String? = null,
    val from: LocalDate? = null,
    val to: LocalDate? = null,
    val halfDay: Boolean = false,
    /** Which day is the half day, when the leave is longer than one day. */
    val halfDayDate: LocalDate? = null,
    val reason: String = "",
)

enum class LeaveRule { NO_TYPE, UNKNOWN_TYPE, NO_DATES, TO_BEFORE_FROM, IN_PAST, HALF_DAY_DATE, REASON_TOO_LONG, ONLY_HOLIDAYS, OVERLAP, NOT_ENOUGH }

/** Why a request cannot be sent, as the person reads it. */
data class LeaveRefusal(val rule: LeaveRule, val sentence: String)

/** One of the person's own check-ins, as `my_attendance` answers it. */
data class CheckIn(val date: LocalDate, val shift: String?, val state: String, val checkIn: LocalDateTime? = null, val checkOut: LocalDateTime? = null)

/** A month of the person's attendance, in days. [late] is part of [present]; [waiting]: checked in, not approved yet. */
data class MonthCount(val present: Int = 0, val absent: Int = 0, val onLeave: Int = 0, val holiday: Int = 0, val late: Int = 0, val waiting: Int = 0)

/** One payslip. [netPay] is the amount exactly as the server sent it. */
data class Payslip(val id: String, val start: LocalDate, val end: LocalDate?, val netPay: String?)

data class Holiday(val date: LocalDate, val name: String)

/**
 * What the server says about this person's HR, part by part. A part that could not be loaded is null and says so
 * on its own, so one refusal (payslips, for example) does not hide the rest.
 */
data class HrFacts(
    /** The person's Employee ID, as the server knows them (`bootstrap` `employee`). */
    val me: String,
    val types: List<LeaveType>?,
    val requests: List<LeaveRequest>?,
    val checkIns: List<CheckIn>?,
    val holidays: List<Holiday>?,
    val payslips: List<Payslip>?,
    /** Each shift's start, from `bootstrap` `check_in_sites[].shifts[]`. */
    val shiftStarts: Map<String, LocalTime> = emptyMap(),
    /** Minutes after a shift's start before a check-in counts as late (HRMS Shift Type `late_entry_grace_period`). */
    val graceMinutes: Int = 0,
    /** HR allows leave that starts before today (HRMS HR Settings `restrict_backdated_leave_application` off). */
    val pastAllowed: Boolean = true,
    /** The person has the HR User role, as the server reports it. */
    val hr: Boolean = false,
    val online: Boolean = true,
)

object MyHr {
    const val MAX_REASON = 500

    /** Proposed server calls, not on the server yet (the launch review: applying is "missing for now"). */
    const val APPLY = "erpnext_drive_integrations.custom_hr.api.apply_leave"
    const val CANCEL = "erpnext_drive_integrations.custom_hr.api.cancel_leave"

    /** The words for a check-in's state, as the stand-in and the tests use them; not yet checked against `my_attendance`. */
    const val APPROVED = "Approved"
    const val REJECTED = "Rejected"

    private val HALF = BigDecimal("0.5")
    private val MONTH: DateTimeFormatter = DateTimeFormatter.ofPattern("MMMM yyyy", Locale.ENGLISH)

    /** "1 day", "1.5 days", "0.5 days". */
    fun days(count: BigDecimal): String {
        val plain = count.stripTrailingZeros().toPlainString()
        return if (count.compareTo(BigDecimal.ONE) == 0) "1 day" else "$plain days"
    }

    fun month(day: LocalDate): String = MONTH.format(day)

    fun month(month: YearMonth): String = MONTH.format(month)

    /** The half day: the one day itself, or the day the person chose. */
    private fun halfDayOf(form: LeaveForm): LocalDate? = if (form.from != null && form.from == form.to) form.from else form.halfDayDate

    /**
     * How many leave days the form asks for: every day from the first to the last, without holidays (unless the
     * kind counts them), half a day less for a half day that is not a holiday. The server counts again.
     */
    fun count(form: LeaveForm, type: LeaveType?, holidays: Set<LocalDate>): BigDecimal {
        val from = form.from ?: return BigDecimal.ZERO
        val to = form.to ?: return BigDecimal.ZERO
        if (to.isBefore(from)) return BigDecimal.ZERO
        val counts = type?.includeHolidays == true
        val whole = generateSequence(from) { it.plusDays(1) }.takeWhile { !it.isAfter(to) }.count { counts || it !in holidays }
        val half = halfDayOf(form)
        val less = form.halfDay && half != null && (counts || half !in holidays) && whole > 0
        return BigDecimal(whole).let { if (less) it - HALF else it }
    }

    private fun overlaps(a: LeaveRequest, from: LocalDate, to: LocalDate) = !a.to.isBefore(from) && !a.from.isAfter(to)

    /** Two half days on the same single day fill one day; HRMS allows that. */
    private fun bothHalf(a: LeaveRequest, form: LeaveForm) =
        form.halfDay && form.from == form.to && a.halfDay && a.from == a.to && a.from == form.from

    /**
     * The first reason this request cannot be sent, or null when it may be sent. Only the person's own open and
     * approved requests can overlap: a rejected or cancelled one, or someone else's, never does.
     */
    fun refusal(form: LeaveForm, facts: HrFacts, today: LocalDate): LeaveRefusal? {
        val types = facts.types.orEmpty()
        val chosen = form.type ?: return LeaveRefusal(LeaveRule.NO_TYPE, "Choose the kind of leave.")
        val type = types.firstOrNull { it.name == chosen } ?: return LeaveRefusal(LeaveRule.UNKNOWN_TYPE, "You have no $chosen. Choose one of your kinds of leave.")
        val from = form.from
        val to = form.to
        if (from == null || to == null) return LeaveRefusal(LeaveRule.NO_DATES, "Choose the first and the last day.")
        if (to.isBefore(from)) return LeaveRefusal(LeaveRule.TO_BEFORE_FROM, "The last day is before the first day.")
        if (!facts.pastAllowed && from.isBefore(today)) {
            return LeaveRefusal(LeaveRule.IN_PAST, "Leave cannot start before today. HR records leave that has already started.")
        }
        val half = halfDayOf(form)
        if (form.halfDay && (half == null || half.isBefore(from) || half.isAfter(to))) {
            return LeaveRefusal(LeaveRule.HALF_DAY_DATE, "Choose which day is the half day. It must be one of the leave days.")
        }
        if (form.reason.trim().length > MAX_REASON) return LeaveRefusal(LeaveRule.REASON_TOO_LONG, "The reason is too long: at most $MAX_REASON characters.")
        val asked = count(form, type, facts.holidays.orEmpty().map { it.date }.toSet())
        if (asked.signum() <= 0) return LeaveRefusal(LeaveRule.ONLY_HOLIDAYS, "Every chosen day is a holiday. No leave is needed for them.")
        val clash = facts.requests.orEmpty().firstOrNull {
            it.employee == facts.me && (it.state == LeaveState.OPEN || it.state == LeaveState.APPROVED) && overlaps(it, from, to) && !bothHalf(it, form)
        }
        if (clash != null) {
            return LeaveRefusal(
                LeaveRule.OVERLAP,
                "You already asked for leave on some of these days (${span(clash.from, clash.to)}, ${clash.state.word.lowercase()}). Change the dates, or cancel that request first.",
            )
        }
        if (!type.allowNegative && !type.withoutPay && type.balance < asked) {
            return LeaveRefusal(LeaveRule.NOT_ENOUGH, "Not enough ${type.name} left: you have ${days(type.balance)}, this asks for ${days(asked)}.")
        }
        return null
    }

    /** "2 Dec 2026", or "2 Dec 2026 to 4 Dec 2026". */
    fun span(from: LocalDate, to: LocalDate): String = if (from == to) Format.date(from) else "${Format.date(from)} to ${Format.date(to)}"

    /** Only the person's own open request may be cancelled; everything else is the leave approver's or HR's. */
    fun canCancel(request: LeaveRequest, me: String): Boolean = request.employee == me && request.state == LeaveState.OPEN

    /** The person's own requests, newest first. */
    fun mine(facts: HrFacts): List<LeaveRequest> = facts.requests.orEmpty().filter { it.employee == facts.me }.sortedByDescending { it.from }

    /** What is sent to [APPLY]. [requestId] is the one ID of this request: a retry sends the same, for the server to take it once. */
    fun applyArgs(form: LeaveForm, requestId: String): Map<String, String?> = mapOf(
        "leave_type" to form.type,
        "from_date" to form.from?.toString(),
        "to_date" to form.to?.toString(),
        "half_day" to if (form.halfDay) "1" else "0",
        "half_day_date" to if (form.halfDay) halfDayOf(form)?.toString() else null,
        "description" to form.reason.trim().ifEmpty { null },
        "request_id" to requestId,
    )

    /** The fields compared after the save. */
    val applyKinds: Map<String, ReadBack.Kind> = mapOf(
        "leave_type" to ReadBack.Kind.TEXT, "from_date" to ReadBack.Kind.TEXT, "to_date" to ReadBack.Kind.TEXT,
        "half_day" to ReadBack.Kind.YES_NO, "half_day_date" to ReadBack.Kind.TEXT,
    )

    /** What is sent to [CANCEL]: the request and the version the person saw. */
    fun cancelArgs(request: LeaveRequest, requestId: String): Map<String, String?> =
        mapOf("name" to request.id, "modified" to request.modified, "request_id" to requestId)

    /**
     * A month of attendance, counted from the first day up to [today]: a day with a check-in is present (also on a
     * holiday or a leave day); otherwise a holiday, then a day of approved leave, then absent. Today without a
     * check-in is not counted yet, and later days never are. Late: checked in after the shift's start plus the grace
     * minutes, counted from the entry's own date, so a night shift checked in after midnight is judged rightly.
     * A check-in not approved yet counts as waiting when [unapprovedWaiting] (B30, the default), else as present;
     * a rejected one is not presence.
     */
    fun month(month: YearMonth, today: LocalDate, facts: HrFacts, unapprovedWaiting: Boolean = AppSettings.DEFAULTS.attendanceUnapprovedWaiting): MonthCount {
        val holidays = facts.holidays.orEmpty().map { it.date }.toSet()
        val leave = mine(facts).filter { it.state == LeaveState.APPROVED }
        val entries = facts.checkIns.orEmpty().filter { YearMonth.from(it.date) == month && it.state.trim() != REJECTED }.groupBy { it.date }
        var tally = MonthCount()
        var day = month.atDay(1)
        while (!day.isAfter(month.atEndOfMonth()) && !day.isAfter(today)) {
            val mine = entries[day]
            tally = when {
                mine != null && unapprovedWaiting && mine.none { it.state.trim() == APPROVED } -> tally.copy(waiting = tally.waiting + 1)
                mine != null -> tally.copy(present = tally.present + 1, late = tally.late + if (mine.any { late(it, facts) }) 1 else 0)
                day == today -> tally
                day in holidays -> tally.copy(holiday = tally.holiday + 1)
                leave.any { !day.isBefore(it.from) && !day.isAfter(it.to) } -> tally.copy(onLeave = tally.onLeave + 1)
                else -> tally.copy(absent = tally.absent + 1)
            }
            day = day.plusDays(1)
        }
        return tally
    }

    private fun late(entry: CheckIn, facts: HrFacts): Boolean {
        val start = facts.shiftStarts[entry.shift] ?: return false
        val time = entry.checkIn ?: return false
        return time.isAfter(entry.date.atTime(start).plusMinutes(facts.graceMinutes.toLong()))
    }

    /** Newest first. */
    fun payslips(slips: List<Payslip>): List<Payslip> = slips.sortedByDescending { it.start }

    /** The net pay the Indian way, or null when the server's amount cannot be read: then no amount is shown at all. */
    fun netPay(slip: Payslip): String? = slip.netPay?.let { runCatching { Money.rupees(Money.parse(it)) }.getOrNull() }

    /** The next holidays, from today on, in date order. */
    fun upcoming(holidays: List<Holiday>, today: LocalDate, limit: Int = 5): List<Holiday> =
        holidays.filter { !it.date.isBefore(today) }.sortedBy { it.date }.take(limit)
}
