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
 * saves ([APPLY], [CANCEL]) are the owner's P237; the real HR's arguments are `LeaveSend`'s (this file's end).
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
    /** P174: work from home on the days of this leave; the leave approver decides it with the leave (never supervisors). */
    val workFromHome: Boolean = false,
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

    /** The owner's leave calls (P237 with P145, contract b0a2a89e096e); the real HR sends through `LeaveSend`. */
    const val APPLY = "erpnext_drive_integrations.custom_hr.api.leave_apply"
    const val CANCEL = "erpnext_drive_integrations.custom_hr.api.leave_cancel"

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
    fun halfDayOf(form: LeaveForm): LocalDate? = if (form.from != null && form.from == form.to) form.from else form.halfDayDate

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

    /** "02-Dec-26", or "02-Dec-26 to 04-Dec-26". */
    fun span(from: LocalDate, to: LocalDate): String = if (from == to) Format.date(from) else "${Format.date(from)} to ${Format.date(to)}"

    /**
     * What the fingerprint is asked for names the [half] day too (owner, 24 December 2026): "02-Dec-26 to 04-Dec-26, half
     * day 03-Dec-26"; leave of one day has its date already: "02-Dec-26, half day". Null: no half day.
     */
    fun span(from: LocalDate, to: LocalDate, half: LocalDate?): String =
        span(from, to) + if (half == null) "" else if (from == to) ", half day" else ", half day ${Format.date(half)}"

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

/*
 * Asking for leave and cancelling one's own request against the real server (R1, P145 with the owner's P237; 13
 * December 2026; contract b0a2a89e096e). Our server's calls over Frappe HR's own Leave Application, as the signed-in
 * person: `leave_apply` (POST `payload`) makes the person's draft, status Open, which HRMS sends to the leave approver;
 * `leave_cancel` (POST) turns the person's own Open draft to Cancelled; `my_leave` (GET, `start`, `limit` at most 100)
 * lists the person's requests with `more`. Every write carries its `request_id`, so a resend is done once (`repeated`),
 * and may be kept on the phone and sent later as a late save (`made_at`, `clock_offset_s`; core Outbox C51, C52).
 * Frappe HR's own refusals (balance, overlap, blocked days) come without a code: their sentence is shown.
 *
 * Path table (one test per row in MyHrTest, named by its number):
 *
 * | #   | Part              | Valid row                                             | Invalid row / edge                                 |
 * |-----|-------------------|-------------------------------------------------------|----------------------------------------------------|
 * | LS1 | `my_leave`        | `requests[]` of mine, `start`, `more`; each with its  | a row of someone else, a damaged row, no list, no  |
 * |     |                   | `modified` (sent back by the cancel)                  | `more`: unreadable (null), never empty             |
 * | LS2 | what is sent      | `payload`: the form's fields, half day 1/0, work from | no half-day date without a half day; no reason: no |
 * |     |                   | home 1/0, the request ID; a late copy also `made_at`  | description; the employee and the leave approver   |
 * |     |                   | and `clock_offset_s` inside it                        | are never sent (the server takes the signed-in     |
 * |     |                   |                                                       | person and the Employee's own approver)            |
 * | LS3 | the cancel        | `name`, `modified` as read, the request ID            | the late fields only on a late copy                |
 * | LS4 | refusals          | each code its plain sentence                          | an unknown code or none: null (the server's words) |
 * | LS5 | approved leave    | the person cannot cancel it: plain words              | an open one may be cancelled                       |
 * | LS6 | older requests    | "Show older requests" while `more`, from the next     | no `more`: nothing offered                         |
 * |     |                   | `start`                                               |                                                    |
 * | LS7 | which server      | contract b0a2a89e096e, or one newer than any known    | an older known contract or none: Frappe HR's list, |
 * |     |                   |                                                       | nothing asked for or cancelled                     |
 */

/** One page of `my_leave`: the person's requests and whether older ones exist. */
data class LeavePage(val requests: List<LeaveRequest>, val start: Int, val more: Boolean)

object LeaveSend {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val APPLY = MyHr.APPLY
    const val CANCEL = MyHr.CANCEL
    const val MINE = API + "my_leave"

    /** LS6: the requests read at once (the server's default and the app's page). */
    const val PAGE = 50

    /**
     * LS7 (b110, Opus): the servers with the leave calls (P237): this contract, or one newer than any this app knows.
     * 14 Dec 2026: the owner's main after #359 (P237) then #364, #360, #362 (`3d64c8d6d057`, `29d3a1b6e527`, `215c6c8cbc7d`);
     * 15 Dec 2026: #383 on that main (`ca1b57b0b8a3`, HR's writes). 17 Dec 2026: P299 on it (`4eb884e227ec` (the owner's main with P284, 18 Dec) and `3048e22cb2b4` (P299 on it; `70f315748538` after the P293-to-P299 renumber, 19 Dec), alert retries).
     * P288 (site entry and exit times) `db4e6b1afd16` (the owner's main 28cdbc4b, after P284 `4eb884e227ec`), `8ae66ec98b64` (his mains 916d33b6 and 4304fa58) `3e67820e6eab` (his main d24a8c70, 19 Dec 2026) and `272004e00d84` (P288 on his main b3d1db70, 20 Dec 2026).
     * Any older server (or one without a contract): Frappe HR's own list only, and nothing is asked for or cancelled.
     */
    val CONTRACTS = setOf("b0a2a89e096e", "3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "ca1b57b0b8a3", "a3beb9083b9d", "04853b047267", "e364eb40225b", "4eb884e227ec", "3048e22cb2b4", "70f315748538", "b00727192a23", "0a9857c26983", "fd05fb30087d", "d594da4ad1f9", "db4e6b1afd16", "8ae66ec98b64", "3e67820e6eab", "272004e00d84", "fedeecfdd66f", "ca564738c547", "84283ae39460", "fc2bda881496", "16a549d1e82a", "0fa4b2bb04ff", "2f58301064fe", "c6c9bc675119", "020a21ee72f5", "cd5d3d2ab7ee", "8e95269e8bd6", "2d87382645f9", "fe2180b24980", "1311a1388d16", "6798e23f5201", "490ec160f0ec", "b1d0ba18307e", "72a591ce189d", "b931936690b6", "cf96263c3e3f", "98e28489cc68", "45c1662f4a50", "6fb98e0d2abf", "274a0b14753c", "3318ed07602a", "1c7fd88a7909", "bfb2db5c9d8d", "dc89fc661a31", "e3f44921a022", "6dbc54010b83", "21970997e75f", "3140ae79b584", "18bc581c5304", "5612f99a564c", "95a2582b83b6", "29eb5338091d", "b71032abb88e", "132a8f3b2130", "253800c10e1c", "0286ab0788c0", "38d2e50222a1", "d9f69f66ef7c", "cbed8e6f3223", "a425e6c41bbe", "dd07727b38fe", "329b15b3ff9e", "89153dbb3a2b", "6b84afbca833", "015040a7ec2c", "e48a71ca195e", "43c4b34fe2cb", "0d1b73eaf3e8", "e793d4c20318", "670cb2b9816b", "af5aaa1d110a", "fc477f994ced", "adeba4b6ab75", "f23f9c9640d5", "6b6a70fde74a", "5d0e217dae26", "dae1d1feaab7", "2e05b45a4edb", "0bdd580b3682", "df1c4ee31634", "0782269b987a", "fa5cc7eaf751", "7adbca8070a2", "8539ce4842cd", "218973a33a16", "21a43dea1f24", "89ba94512a0b", "91c58d7ff20b", "4da59840d49b")

    fun served(contract: String?): Boolean = contract != null && contract !in SignIn.KNOWN_CONTRACTS - CONTRACTS

    /** R2: asking for leave is not possible here (the admin's setting, or a server without the leave calls). */
    const val OFF = "Leave requests in the app are switched off by your company. Ask HR."

    /**
     * A server that lacks the call answers Frappe's own "Failed to get method" (a 417 without a code): told as [OFF].
     * ponytail: a text match, because Frappe gives this refusal no code; cleanup list row (b110). Drop it when the
     * contract gate alone decides (every server in use has a known contract).
     */
    fun noMethod(message: String?): Boolean = message?.trimStart()?.startsWith("Failed to get method") == true

    /** LS5: an approved leave is not the person's to cancel. */
    const val APPROVED_NOT_YOURS = "Approved leave can only be cancelled by your leave approver or HR."

    /** LS1: `my_leave`'s answer, only [me]'s rows; anything damaged makes it unreadable. */
    fun page(fields: Map<String, Any?>, me: String): LeavePage? {
        val more = when (val value = fields["more"]) {
            is Boolean -> value
            "true", "1", 1 -> true
            "false", "0", 0 -> false
            else -> return null
        }
        val start = (fields["start"] as? Number)?.toInt() ?: (fields["start"] as? String)?.toIntOrNull() ?: return null
        val requests = HrRead.requests(fields["requests"], me) ?: return null
        return LeavePage(requests, start, more)
    }

    /** LS2: `leave_apply`'s one argument. [late]: `made_at` and `clock_offset_s` of a copy kept to send later. */
    fun applyArgs(form: LeaveForm, requestId: String, late: Map<String, String> = emptyMap()): Map<String, String?> {
        val doc = linkedMapOf<String, Any?>(
            "leave_type" to form.type,
            "from_date" to form.from?.toString(),
            "to_date" to form.to?.toString(),
            "half_day" to if (form.halfDay) 1 else 0,
        )
        if (form.halfDay) MyHr.halfDayOf(form)?.let { doc["half_day_date"] = it.toString() }
        form.reason.trim().takeIf { it.isNotEmpty() }?.let { doc["description"] = it }
        doc["work_from_home"] = if (form.workFromHome) 1 else 0
        doc["request_id"] = requestId
        late["made_at"]?.let { doc["made_at"] = it }
        late["clock_offset_s"]?.toLongOrNull()?.let { doc["clock_offset_s"] = it }
        return mapOf("payload" to Attendance.json(doc))
    }

    /** LS3: `leave_cancel`'s arguments; [late] as in [applyArgs]. */
    fun cancelArgs(request: LeaveRequest, requestId: String, late: Map<String, String> = emptyMap()): Map<String, String?> =
        mapOf("name" to request.id, "modified" to request.modified, "request_id" to requestId) + late

    /** LS4: each refusal code of `leave_apply` and `leave_cancel` in plain words; null: the server's own sentence. */
    fun refusal(code: String?): String? = when (code) {
        "leave_apply_off" -> OFF
        "no_employee" -> "Your account has no employee record, so leave cannot be asked for. Ask HR."
        "leave_type_needed" -> "Choose the kind of leave."
        "leave_dates_needed" -> "Choose the first and the last day."
        "leave_dates_invalid" -> "These dates cannot be used. Check the first and the last day."
        "leave_invalid" -> "This request cannot be sent as it is. Check the kind, the days and the half day."
        "leave_approver_invalid" -> "Your leave approver is not set up rightly in the company system. Ask HR to set your leave approver."
        "wfh_not_for_supervisors" -> "Work from home is not for supervisors. Ask for the leave without it."
        "wfh_approver_not_on_record", "wfh_approver_only" -> "Work from home is decided only by your leave approver on record. Ask HR to set your leave approver."
        "wfh_own_request" -> "You cannot be the approver of your own work from home. Ask HR to set your leave approver."
        "wfh_dates_invalid" -> "The work-from-home days must be days of this leave. Check the first and the last day."
        "not_yours" -> "This request is not yours or no longer exists. Read My requests again."
        "leave_changed" -> "This request changed meanwhile. Read My requests again, then decide."
        "leave_decided" -> "This request was decided meanwhile, so it cannot be cancelled here."
        else -> Outbox.lateRefusal(code) ?: Requests.sentence(code)
    }

    /** LS6: the `start` of the next older page after [shown] requests. */
    fun next(page: LeavePage): Int? = if (page.more) page.start + page.requests.size else null
}
