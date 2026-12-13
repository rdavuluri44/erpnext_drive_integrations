package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.YearMonth
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in MyHr.kt, named by the row. */
class MyHrTest {
    private val today = LocalDate.of(2026, 11, 30)
    private val casual = LeaveType("Casual Leave", BigDecimal("2"), BigDecimal("10"))
    private val facts = HrFacts(me = "EMP-A", types = listOf(casual), requests = emptyList(), checkIns = emptyList(), holidays = emptyList(), payslips = emptyList())

    private fun form(from: LocalDate?, to: LocalDate? = from, type: String? = casual.name, halfDay: Boolean = false, halfDayDate: LocalDate? = null, reason: String = "") =
        LeaveForm(type, from, to, halfDay, halfDayDate, reason)

    private fun rule(form: LeaveForm, with: HrFacts = facts) = MyHr.refusal(form, with, today)?.rule

    private fun request(from: LocalDate, to: LocalDate = from, state: LeaveState = LeaveState.OPEN, employee: String = "EMP-A", halfDay: Boolean = false) =
        LeaveRequest("LA-$from-$state-$employee", employee, casual.name, from, to, BigDecimal.ONE, state, halfDay)

    private val dec2 = LocalDate.of(2026, 12, 2)

    @Test
    fun l1KindOfLeave() {
        assertNull(rule(form(dec2)))
        assertEquals(LeaveRule.NO_TYPE, rule(form(dec2, type = null)))
        val unknown = MyHr.refusal(form(dec2, type = "Paternity Leave"), facts, today)!!
        assertEquals(LeaveRule.UNKNOWN_TYPE, unknown.rule)
        assertEquals("You have no Paternity Leave. Choose one of your kinds of leave.", unknown.sentence)
        // A part that could not be loaded offers no kind at all.
        assertEquals(LeaveRule.UNKNOWN_TYPE, rule(form(dec2), facts.copy(types = null)))
    }

    @Test
    fun l2Dates() {
        assertNull(rule(form(dec2, dec2)))
        assertEquals(BigDecimal.ONE, MyHr.count(form(dec2, dec2), casual, emptySet()))
        assertEquals(LeaveRule.NO_DATES, rule(form(null, null)))
        assertEquals(LeaveRule.NO_DATES, rule(form(dec2, null)))
        val back = MyHr.refusal(form(dec2, dec2.minusDays(1)), facts, today)!!
        assertEquals(LeaveRule.TO_BEFORE_FROM, back.rule)
        assertEquals("The last day is before the first day.", back.sentence)
    }

    @Test
    fun l3NotInThePast() {
        val strict = facts.copy(pastAllowed = false)
        assertNull(rule(form(today), strict))
        assertEquals(LeaveRule.IN_PAST, rule(form(today.minusDays(1)), strict))
        // HRMS allows back-dated leave unless HR restricts it.
        assertNull(rule(form(today.minusDays(1))))
    }

    @Test
    fun l4HalfDay() {
        assertEquals(BigDecimal("0.5"), MyHr.count(form(dec2, halfDay = true), casual, emptySet()))
        assertNull(rule(form(dec2, halfDay = true)))
        val range = form(dec2, dec2.plusDays(1), halfDay = true, halfDayDate = dec2.plusDays(1))
        assertNull(rule(range))
        assertEquals(BigDecimal("1.5"), MyHr.count(range, casual, emptySet()))
        assertEquals(LeaveRule.HALF_DAY_DATE, rule(range.copy(halfDayDate = dec2.plusDays(5))))
        assertEquals(LeaveRule.HALF_DAY_DATE, rule(range.copy(halfDayDate = null)))
    }

    @Test
    fun l5CountingDaysAtMonthEndAndLeapDay() {
        val wide = casual.copy(balance = BigDecimal("30"))
        assertEquals(BigDecimal(2), MyHr.count(form(LocalDate.of(2026, 11, 30), LocalDate.of(2026, 12, 1)), wide, emptySet()))
        assertEquals(BigDecimal(3), MyHr.count(form(LocalDate.of(2028, 2, 28), LocalDate.of(2028, 3, 1)), wide, emptySet()))
        assertEquals(BigDecimal(2), MyHr.count(form(LocalDate.of(2027, 2, 28), LocalDate.of(2027, 3, 1)), wide, emptySet()))
    }

    @Test
    fun l6Holidays() {
        val holiday = dec2.plusDays(1)
        val withHoliday = facts.copy(holidays = listOf(Holiday(holiday, "Festival")))
        assertEquals(BigDecimal(2), MyHr.count(form(dec2, dec2.plusDays(2)), casual, setOf(holiday)))
        assertEquals(BigDecimal(3), MyHr.count(form(dec2, dec2.plusDays(2)), casual.copy(includeHolidays = true), setOf(holiday)))
        // Three days with a holiday in the middle need exactly the two days of balance.
        assertNull(rule(form(dec2, dec2.plusDays(2)), withHoliday))
        val only = MyHr.refusal(form(holiday), withHoliday, today)!!
        assertEquals(LeaveRule.ONLY_HOLIDAYS, only.rule)
        assertEquals("Every chosen day is a holiday. No leave is needed for them.", only.sentence)
        // A half day that falls on the holiday takes nothing off.
        assertEquals(BigDecimal(2), MyHr.count(form(dec2, dec2.plusDays(2), halfDay = true, halfDayDate = holiday), casual, setOf(holiday)))
    }

    @Test
    fun l7NoOverlapWithMyOwnOpenOrApprovedRequests() {
        fun with(vararg requests: LeaveRequest) = facts.copy(requests = requests.toList())
        val open = MyHr.refusal(form(dec2), with(request(dec2.minusDays(1), dec2.plusDays(1))), today)!!
        assertEquals(LeaveRule.OVERLAP, open.rule)
        assertEquals("You already asked for leave on some of these days (1 Dec 2026 to 3 Dec 2026, waiting). Change the dates, or cancel that request first.", open.sentence)
        assertEquals(LeaveRule.OVERLAP, rule(form(dec2), with(request(dec2, state = LeaveState.APPROVED))))
        assertNull(rule(form(dec2), with(request(dec2, state = LeaveState.REJECTED), request(dec2, state = LeaveState.CANCELLED))))
        // Someone else's leave on the same days is not mine (R2: a different person).
        assertNull(rule(form(dec2), with(request(dec2, employee = "EMP-B"))))
        // Ends the day before: touching, not overlapping.
        assertNull(rule(form(dec2), with(request(dec2.minusDays(2), dec2.minusDays(1)))))
        // Two half days on the same day fill it; a half day and a full day do not fit.
        assertNull(rule(form(dec2, halfDay = true), with(request(dec2, halfDay = true))))
        assertEquals(LeaveRule.OVERLAP, rule(form(dec2), with(request(dec2, halfDay = true))))
        assertEquals(LeaveRule.OVERLAP, rule(form(dec2, halfDay = true), with(request(dec2))))
    }

    @Test
    fun l8EnoughBalance() {
        assertNull(rule(form(dec2, dec2.plusDays(1))))
        val short = MyHr.refusal(form(dec2, dec2.plusDays(1)), facts.copy(types = listOf(casual.copy(balance = BigDecimal("1.5")))), today)!!
        assertEquals(LeaveRule.NOT_ENOUGH, short.rule)
        assertEquals("Not enough Casual Leave left: you have 1.5 days, this asks for 2 days.", short.sentence)
        assertNull(rule(form(dec2, dec2.plusDays(5)), facts.copy(types = listOf(casual.copy(allowNegative = true)))))
        assertNull(rule(form(dec2, dec2.plusDays(5)), facts.copy(types = listOf(casual.copy(balance = BigDecimal.ZERO, withoutPay = true)))))
    }

    @Test
    fun l9ReasonLength() {
        assertNull(rule(form(dec2, reason = "")))
        assertNull(rule(form(dec2, reason = "a".repeat(MyHr.MAX_REASON))))
        assertEquals(LeaveRule.REASON_TOO_LONG, rule(form(dec2, reason = "a".repeat(MyHr.MAX_REASON + 1))))
    }

    @Test
    fun s1StatesAndWhatThePersonMayDo() {
        assertEquals(LeaveState.OPEN, LeaveState.of("Open"))
        assertEquals(LeaveState.APPROVED, LeaveState.of(" Approved "))
        assertEquals(LeaveState.UNKNOWN, LeaveState.of("Draft"))
        assertEquals(LeaveState.UNKNOWN, LeaveState.of(null))
        assertTrue(MyHr.canCancel(request(dec2), "EMP-A"))
        assertFalse(MyHr.canCancel(request(dec2), "EMP-B")) // R2: not mine
        for (state in listOf(LeaveState.APPROVED, LeaveState.REJECTED, LeaveState.CANCELLED, LeaveState.UNKNOWN)) assertFalse(state.name, MyHr.canCancel(request(dec2, state = state), "EMP-A"))
        // Only my own, newest first.
        val mine = MyHr.mine(facts.copy(requests = listOf(request(dec2), request(dec2.plusDays(9)), request(dec2, employee = "EMP-B"))))
        assertEquals(listOf(dec2.plusDays(9), dec2), mine.map { it.from })
    }

    @Test
    fun a1AttendanceByMonth() {
        val day = { d: Int -> LocalDate.of(2026, 11, d) }
        val month = YearMonth.of(2026, 11)
        val now = day(10)
        val got = MyHr.month(
            month, now,
            facts.copy(
                checkIns = listOf(
                    CheckIn(day(2), "Day", "Approved"), CheckIn(day(2), "Night", "Approved"), // one day, two shifts
                    CheckIn(day(8), "Day", "Approved"), // on a holiday: present
                    CheckIn(LocalDate.of(2026, 10, 31), "Day", "Approved"), // another month
                ),
                holidays = listOf(Holiday(day(1), "Sunday"), Holiday(day(8), "Sunday")),
                requests = listOf(request(day(3), day(4), LeaveState.APPROVED), request(day(5), state = LeaveState.OPEN), request(day(6), state = LeaveState.APPROVED, employee = "EMP-B")),
            ),
        )
        // 1: holiday; 2: present; 3-4: leave; 5 (leave not approved), 6 (someone else's leave), 7, 9: absent; 8: present; 10 (today, nothing yet) and later: not counted.
        assertEquals(MonthCount(present = 2, absent = 4, onLeave = 2, holiday = 1), got)
        // A month that has not started counts nothing.
        assertEquals(MonthCount(), MyHr.month(YearMonth.of(2026, 12), now, facts))
    }

    @Test
    fun a3NotYetApproved() {
        val day = { d: Int -> LocalDate.of(2026, 11, d) }
        val checkIns = facts.copy(
            checkIns = listOf(
                CheckIn(day(2), "Day", "Open"), // not approved yet
                CheckIn(day(3), "Day", "Open"), CheckIn(day(3), "Night", "Approved"), // one approved: present
                CheckIn(day(4), "Day", "Rejected"), // not presence: absent
                CheckIn(day(5), "Day", "Approved"),
                CheckIn(day(6), "Day", "Open"), // today: waiting
            ),
            holidays = emptyList(), requests = emptyList(),
        )
        assertEquals(MonthCount(present = 2, absent = 2, waiting = 2), MyHr.month(YearMonth.of(2026, 11), day(6), checkIns))
        assertEquals(MonthCount(present = 4, absent = 2), MyHr.month(YearMonth.of(2026, 11), day(6), checkIns, unapprovedWaiting = false))
    }

    @Test
    fun a2Late() {
        val starts = facts.copy(shiftStarts = mapOf("Day" to LocalTime.of(9, 0), "Night" to LocalTime.of(20, 0)), graceMinutes = 10)
        fun late(entry: CheckIn) = MyHr.month(YearMonth.from(entry.date), entry.date, starts.copy(checkIns = listOf(entry))).late
        val d = LocalDate.of(2026, 11, 20)
        assertEquals(0, late(CheckIn(d, "Day", "Approved", d.atTime(9, 10))))
        assertEquals(1, late(CheckIn(d, "Day", "Approved", d.atTime(9, 11))))
        assertEquals(1, late(CheckIn(d, "Night", "Approved", d.plusDays(1).atTime(0, 30))))
        assertEquals(0, late(CheckIn(d, "Night", "Approved", d.atTime(19, 55))))
        // A shift whose start is unknown is never called late.
        assertEquals(0, late(CheckIn(d, "Other", "Approved", d.atTime(23, 0))))
        assertEquals(1, MyHr.month(YearMonth.from(d), d, starts.copy(checkIns = listOf(CheckIn(d, "Day", "Approved", LocalDateTime.of(d, LocalTime.of(10, 0)))))).present)
    }

    @Test
    fun p1Payslips() {
        val slips = listOf(
            Payslip("SS-1", LocalDate.of(2026, 9, 1), LocalDate.of(2026, 9, 30), "150000"),
            Payslip("SS-3", LocalDate.of(2026, 10, 1), LocalDate.of(2026, 10, 31), "12x"),
            Payslip("SS-2", LocalDate.of(2026, 8, 1), null, null),
        )
        assertEquals(listOf("SS-3", "SS-1", "SS-2"), MyHr.payslips(slips).map { it.id })
        assertEquals("₹1,50,000.00", MyHr.netPay(slips[0]))
        assertNull(MyHr.netPay(slips[1]))
        assertNull(MyHr.netPay(slips[2]))
        assertEquals("October 2026", MyHr.month(slips[1].start))
    }

    @Test
    fun h1Holidays() {
        val all = listOf(Holiday(today.plusDays(30), "C"), Holiday(today.minusDays(1), "Past"), Holiday(today, "A"), Holiday(today.plusDays(3), "B"))
        assertEquals(listOf("A", "B", "C"), MyHr.upcoming(all, today).map { it.name })
        assertEquals(listOf("A"), MyHr.upcoming(all, today, limit = 1).map { it.name })
    }

    @Test
    fun x1WhatIsSent() {
        val one = MyHr.applyArgs(form(dec2, halfDay = true, reason = "  Family function  "), "req_0123456789abcdef")
        assertEquals(
            mapOf("leave_type" to "Casual Leave", "from_date" to "2026-12-02", "to_date" to "2026-12-02", "half_day" to "1", "half_day_date" to "2026-12-02", "description" to "Family function", "request_id" to "req_0123456789abcdef"),
            one,
        )
        val full = MyHr.applyArgs(form(dec2, dec2.plusDays(1), halfDayDate = dec2), "req_0123456789abcdef")
        assertEquals("0", full["half_day"])
        assertNull(full["half_day_date"])
        assertNull(full["description"])
        assertEquals(mapOf("name" to "LA-1", "modified" to "2026-11-29 10:00:00", "request_id" to "r"), MyHr.cancelArgs(request(dec2).copy(id = "LA-1", modified = "2026-11-29 10:00:00"), "r"))
        assertEquals("1 day", MyHr.days(BigDecimal("1.0")))
        assertEquals("0.5 days", MyHr.days(BigDecimal("0.5")))
        assertEquals("2 days", MyHr.days(BigDecimal("2.00")))
    }
}
