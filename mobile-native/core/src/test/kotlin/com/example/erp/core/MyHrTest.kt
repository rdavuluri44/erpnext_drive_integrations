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
    private val facts = HrFacts(me = "EMP-A", types = listOf(casual), requests = emptyList(), checkIns = emptyList(), holidays = emptyList(), payslips = emptyList(), online = true)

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
        assertEquals("You already asked for leave on some of these days (01-Dec-26 to 03-Dec-26, waiting). Change the dates, or cancel that request first.", open.sentence)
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

    // ---- LeaveSend (R1, P145 with P237): one test per row LS1-LS6 ----

    private fun row(name: String = "LA-1", employee: String = "EMP-A", status: String = "Open") = mapOf(
        "name" to name, "employee" to employee, "leave_type" to "Casual Leave", "from_date" to "2026-12-10", "to_date" to "2026-12-11",
        "total_leave_days" to 2.0, "half_day" to 0, "status" to status, "docstatus" to 0, "modified" to "2026-12-01 10:00:00.000001",
    )

    @Test
    fun ls1MyLeave() {
        val page = LeaveSend.page(mapOf("requests" to listOf(row()), "start" to 0, "limit" to 50, "more" to true), "EMP-A")!!
        assertEquals(listOf("LA-1"), page.requests.map { it.id })
        assertEquals("2026-12-01 10:00:00.000001", page.requests[0].modified)
        assertTrue(page.more)
        // As the transport hands them: text.
        assertEquals(false, LeaveSend.page(mapOf("requests" to emptyList<Any>(), "start" to "50", "more" to "false"), "EMP-A")!!.more)
        assertNull(LeaveSend.page(mapOf("requests" to listOf(row(employee = "EMP-B")), "start" to 0, "more" to false), "EMP-A"))
        assertNull(LeaveSend.page(mapOf("requests" to "damaged", "start" to 0, "more" to false), "EMP-A"))
        assertNull(LeaveSend.page(mapOf("requests" to listOf(row()), "start" to 0), "EMP-A"))
        assertNull(LeaveSend.page(mapOf("requests" to listOf(row()), "more" to false), "EMP-A"))
    }

    @Test
    fun ls2WhatIsSent() {
        assertEquals(
            mapOf("payload" to """{"leave_type":"Casual Leave","from_date":"2026-12-02","to_date":"2026-12-02","half_day":0,"description":"Family","work_from_home":0,"request_id":"R-1"}"""),
            LeaveSend.applyArgs(form(dec2, reason = " Family "), "R-1"),
        )
        val half = form(dec2, dec2.plusDays(2), halfDay = true, halfDayDate = dec2.plusDays(1)).copy(workFromHome = true)
        assertEquals(
            """{"leave_type":"Casual Leave","from_date":"2026-12-02","to_date":"2026-12-04","half_day":1,"half_day_date":"2026-12-03","work_from_home":1,"request_id":"R-2","made_at":"2026-12-02T09:00:00+05:30","clock_offset_s":-3}""",
            LeaveSend.applyArgs(half, "R-2", mapOf("made_at" to "2026-12-02T09:00:00+05:30", "clock_offset_s" to "-3"))["payload"],
        )
        // No half day: no half-day date, even one left in the form; never the employee.
        val whole = LeaveSend.applyArgs(form(dec2, dec2.plusDays(1), halfDayDate = dec2), "R-3")["payload"]!!
        assertFalse(whole.contains("half_day_date"))
        assertFalse(whole.contains("description"))
        assertFalse(whole.contains("employee"))
        assertFalse(whole.contains("leave_approver"))
    }

    @Test
    fun ls3TheCancel() {
        val open = request(dec2).copy(id = "LA-1", modified = "m1")
        assertEquals(mapOf("name" to "LA-1", "modified" to "m1", "request_id" to "R-1"), LeaveSend.cancelArgs(open, "R-1"))
        assertEquals(
            mapOf("name" to "LA-1", "modified" to "m1", "request_id" to "R-1", "made_at" to "t", "clock_offset_s" to "0"),
            LeaveSend.cancelArgs(open, "R-1", mapOf("made_at" to "t", "clock_offset_s" to "0")),
        )
    }

    @Test
    fun ls4Refusals() {
        for (code in listOf("leave_apply_off", "leave_approver_invalid", "wfh_not_for_supervisors", "wfh_approver_not_on_record", "wfh_approver_only", "wfh_own_request", "wfh_dates_invalid", "no_employee", "leave_type_needed", "leave_dates_needed", "leave_dates_invalid", "leave_invalid", "not_yours", "leave_changed", "leave_decided",
            "request_id_needed", "request_id_mismatch", "request_id_used", "in_progress", "too_old_to_save", "time_future", "time_invalid", "clock_invalid")) {
            val words = LeaveSend.refusal(code)
            assertTrue(code, words != null && words.endsWith(".") && !words.contains("_"))
        }
        assertEquals("Leave requests in the app are switched off by your company. Ask HR.", LeaveSend.refusal("leave_apply_off"))
        // Frappe HR's own refusals come without a code: the server's sentence is shown.
        assertNull(LeaveSend.refusal(null))
        assertNull(LeaveSend.refusal("something_new"))
        // Kept on the phone: a leave refusal with or without a code is final, told in these words.
        assertTrue("Frappe HR's own refusal (its JSON frame, 417 or 403)", Outbox.lasting(MyHr.APPLY, null, framed = true))
        assertFalse("a gateway's page or a proxy's code-less refusal: kept", Outbox.lasting(MyHr.APPLY, null))
        assertTrue("any code the server named", Outbox.lasting(MyHr.APPLY, "something_new"))
        assertTrue(MyHr.APPLY in Outbox.LATE_SAVES && MyHr.CANCEL in Outbox.LATE_SAVES)
        assertTrue(Outbox.lasting(MyHr.CANCEL, "leave_decided"))
        assertFalse(Outbox.lasting(MyHr.APPLY, "in_progress"))
        assertTrue(Outbox.keeps(MyHr.APPLY))
        assertTrue(Outbox.keeps(MyHr.CANCEL))
    }

    @Test
    fun ls5ApprovedLeave() {
        assertFalse(MyHr.canCancel(request(dec2, state = LeaveState.APPROVED), "EMP-A"))
        assertTrue(MyHr.canCancel(request(dec2), "EMP-A"))
        assertEquals("Approved leave can only be cancelled by your leave approver or HR.", LeaveSend.APPROVED_NOT_YOURS)
    }

    @Test
    fun ls7WhichServer() {
        assertTrue(LeaveSend.served("b0a2a89e096e"))
        assertTrue("a newer server than any known", LeaveSend.served("0123456789ab"))
        assertFalse("an older known one", LeaveSend.served("2fcbbe845df8"))
        assertFalse("none", LeaveSend.served(null))
        // b118 (14 Dec 2026): #359 (leave) merged before #364, #360, #362, so the owner's main after each has the leave calls.
        for (main in listOf("3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "a3beb9083b9d")) assertTrue(main, LeaveSend.served(main) && main in LeaveSend.CONTRACTS && main in SignIn.KNOWN_CONTRACTS)
        // my_leave answers are kept for reading offline, as Frappe HR's list was; leave never goes with the send-only token.
        assertTrue(LeaveSend.MINE in OfflineCopies.KEPT)
        val kept = Pending("R-1", MyHr.APPLY, LeaveSend.applyArgs(form(dec2), "R-1"), "Leave", "leave|new|R-1", "leave|new|R-1", "u@example.com", 0)
        assertFalse(BackgroundSend.may(kept, "u@example.com"))
        assertFalse(BackgroundSend.may(kept.copy(method = MyHr.CANCEL, args = mapOf("name" to "LA-1")), "u@example.com"))
    }

    @Test
    fun ls6OlderRequests() {
        val rows = List(50) { request(dec2).copy(id = "LA-$it") }
        assertEquals(50, LeaveSend.next(LeavePage(rows, 0, more = true)))
        assertEquals(150, LeaveSend.next(LeavePage(rows, 100, more = true)))
        assertNull(LeaveSend.next(LeavePage(rows, 0, more = false)))
    }
}
