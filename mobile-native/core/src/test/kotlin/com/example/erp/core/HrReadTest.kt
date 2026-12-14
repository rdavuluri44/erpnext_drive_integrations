package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.YearMonth
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in HrRead.kt, named by the row. Answers are shaped as the server sends them. */
class HrReadTest {
    private val me = "EMP-A"

    private fun request(employee: String = me, more: Map<String, Any?> = emptyMap()) = mapOf(
        "name" to "LA-1", "employee" to employee, "leave_type" to "Casual Leave", "from_date" to "2026-12-02", "to_date" to "2026-12-03",
        "status" to "Open", "total_leave_days" to 2.0, "half_day" to 0, "half_day_date" to null, "description" to "Family", "docstatus" to 0,
    ) + more

    private fun slip(employee: String = me, net: Any? = 45000.5, start: String = "2026-11-01") =
        mapOf("name" to "SS-$start", "employee" to employee, "docstatus" to 1, "start_date" to start, "end_date" to "2026-11-30", "net_pay" to net, "currency" to "INR")

    private fun entry(day: String, state: String) = OwnEntry("FAE-$day-$state", "Site A", "Day", LocalDate.parse(day), state)

    @Test
    fun w1WhyAPartIsMissing() {
        assertNull(HrRead.why(Reply.Answer(200)))
        assertEquals(Why.NO_CONNECTION, HrRead.why(Reply.NoConnection("timeout")))
        assertEquals(Why.SIGNED_OUT, HrRead.why(Reply.Answer(401)))
        assertEquals(Why.SIGNED_OUT, HrRead.why(Reply.Answer(302)))
        assertEquals(Why.SIGNED_OUT, HrRead.why(Reply.Answer(403, fields = mapOf("code" to "not_signed_in"))))
        assertEquals(Why.NOT_ALLOWED, HrRead.why(Reply.Answer(403)))
        assertEquals(Why.NOT_ALLOWED, HrRead.why(Reply.Answer(403, fields = mapOf("code" to "not_allowed"))))
        assertEquals(Why.SWITCHED_OFF, HrRead.why(Reply.Answer(403, fields = mapOf("code" to "not_available"))))
        assertEquals(Why.NOT_THERE, HrRead.why(Reply.Answer(404)))
        assertEquals(Why.SERVER_FAILED, HrRead.why(Reply.Answer(500)))
        assertEquals(Why.SERVER_FAILED, HrRead.why(Reply.Answer(417)))
        // A page instead of JSON reaches the app as 502 (HttpTransport): never read as an answer.
        assertEquals(Why.SERVER_FAILED, HrRead.why(Reply.Answer(502)))
    }

    @Test
    fun b1LeaveBalances() {
        val read = HrRead.balances(
            mapOf(
                "Sick Leave" to mapOf("allocated_leaves" to 6.0, "balance_leaves" to -1.0),
                "Casual Leave" to mapOf("allocated_leaves" to 12, "balance_leaves" to 4.5),
                "Leave Without Pay" to mapOf("allocated_leaves" to null, "balance_leaves" to 0),
            ),
        )!!
        assertEquals(listOf("Casual Leave", "Leave Without Pay", "Sick Leave"), read.map { it.name })
        assertEquals(0, BigDecimal("4.5").compareTo(read[0].balance))
        assertEquals(0, BigDecimal("12").compareTo(read[0].allocated))
        assertNull(read[1].allocated)
        assertEquals(-1, read[2].balance.signum())
        assertEquals(emptyList<LeaveType>(), HrRead.balances(emptyMap()))
        // Damaged: unreadable, never zero.
        assertNull(HrRead.balances(mapOf("Casual Leave" to mapOf("allocated_leaves" to 12))))
        assertNull(HrRead.balances(mapOf("Casual Leave" to mapOf("balance_leaves" to "four"))))
        assertNull(HrRead.balances(mapOf("Casual Leave" to mapOf("balance_leaves" to true))))
        assertNull(HrRead.balances(mapOf("Casual Leave" to "4.5")))
        assertNull(HrRead.balances(mapOf(" " to mapOf("balance_leaves" to 1))))
        assertNull(HrRead.balances(mapOf("Casual Leave" to mapOf("allocated_leaves" to "x", "balance_leaves" to 1))))
    }

    @Test
    fun r1MyRequests() {
        val half = request(more = mapOf("name" to "LA-2", "from_date" to "2026-12-10", "to_date" to "2026-12-10", "total_leave_days" to 0.5, "half_day" to 1, "half_day_date" to "2026-12-10", "status" to "Approved"))
        val odd = request(more = mapOf("name" to "LA-3", "from_date" to "2026-11-01", "to_date" to "2026-11-01", "status" to "Waiting for HR"))
        val read = HrRead.requests(listOf(request(), half, odd), me)!!
        assertEquals(listOf("LA-2", "LA-1", "LA-3"), read.map { it.id })
        assertEquals(LeaveState.APPROVED, read[0].state)
        assertTrue(read[0].halfDay)
        assertEquals(LocalDate.of(2026, 12, 10), read[0].halfDayDate)
        assertEquals(0, BigDecimal("0.5").compareTo(read[0].days))
        assertEquals("Family", read[1].reason)
        // An unknown word allows nothing and says so.
        assertEquals(LeaveState.UNKNOWN, read[2].state)
        assertEquals(emptyList<LeaveRequest>(), HrRead.requests(emptyList<Any>(), me))
        // Fail closed: one row of someone else, a damaged date or days, or no list at all.
        assertNull(HrRead.requests(listOf(request(), request("EMP-B")), me))
        assertNull(HrRead.requests(listOf(request(more = mapOf("from_date" to "2 Dec"))), me))
        assertNull(HrRead.requests(listOf(request(more = mapOf("total_leave_days" to null))), me))
        assertNull(HrRead.requests(listOf(request(more = mapOf("half_day_date" to "soon"))), me))
        assertNull(HrRead.requests(listOf(request(more = mapOf("description" to 5))), me))
        assertNull(HrRead.requests("[]", me))
        assertNull(HrRead.requests(listOf("LA-1"), me))
    }

    @Test
    fun m1MyAttendanceByMonth() {
        val entries = listOf(
            entry("2026-12-02", "Submitted"), entry("2026-12-01", "Approved"), entry("2026-11-30", "Rejected"),
            entry("2026-11-29", "Pending Verification"), entry("2026-11-28", "Returned"), entry("2026-11-27", "Something new"),
        )
        val december = HrRead.month(entries, YearMonth.of(2026, 12))
        assertEquals(listOf(LocalDate.of(2026, 12, 2), LocalDate.of(2026, 12, 1)), december.days.map { it.attendanceDate })
        assertEquals(1, december.approved)
        assertEquals(1, december.waiting)
        assertFalse(december.partial)
        val november = HrRead.month(entries, YearMonth.of(2026, 11))
        assertEquals(1, november.waiting)
        assertEquals(2, november.rejected)
        assertEquals(1, november.other)
        assertEquals("Waiting for approval", HrRead.waitingWord(true))
        assertEquals("Present, not approved yet", HrRead.waitingWord(false))
        // 100 came back: the oldest month reached may hold more.
        val full = (0 until HrRead.ATTENDANCE_MOST).map { entry(LocalDate.of(2026, 12, 2).minusDays(it.toLong()).toString(), "Approved") }
        assertTrue(HrRead.month(full, YearMonth.of(2026, 8)).partial)
        assertFalse(HrRead.month(full, YearMonth.of(2026, 9)).partial)
    }

    @Test
    fun m2MonthsOffered() {
        val today = LocalDate.of(2026, 12, 2)
        assertEquals(listOf(YearMonth.of(2026, 12)), HrRead.months(emptyList(), today))
        assertEquals(
            listOf(YearMonth.of(2026, 12), YearMonth.of(2026, 10), YearMonth.of(2026, 9)),
            HrRead.months(listOf(entry("2026-09-04", "Approved"), entry("2026-10-01", "Approved"), entry("2026-10-02", "Approved")), today),
        )
    }

    @Test
    fun h1Holidays() {
        val read = HrRead.holidays(listOf(mapOf("name" to "h2", "holiday_date" to "2026-12-25", "description" to "Christmas"), mapOf("name" to "h1", "holiday_date" to "2026-12-05", "description" to "")))!!
        assertEquals(listOf(LocalDate.of(2026, 12, 5), LocalDate.of(2026, 12, 25)), read.map { it.date })
        assertEquals("Holiday", read[0].name)
        assertNull(HrRead.holidays(listOf(mapOf("name" to "h1", "description" to "Festival"))))
        assertNull(HrRead.holidays(mapOf("x" to 1)))
        // HTML from the desk's editor becomes plain words.
        val html = HrRead.holidays(listOf(mapOf("holiday_date" to "2026-12-31", "description" to "<p><b>Year&nbsp;end</b> &amp; New&#39;s &#x2013; eve</p>")))!!
        assertEquals("Year end & New's – eve", html.single().name)
        assertEquals("Holiday", HrRead.holidays(listOf(mapOf("holiday_date" to "2026-12-31", "description" to "<br>")))!!.single().name)
        assertEquals("a &bogus; b", HrRead.plain("a &bogus; b"))
        // A tag never closed hides the rest; a long run of "<" is read in one pass (no regex that backtracks).
        assertEquals("before", HrRead.plain("before <b never closed"))
        val many = "<".repeat(200_000) + "x"
        val started = System.nanoTime()
        assertEquals("", HrRead.plain(many))
        assertTrue("linear", System.nanoTime() - started < 2_000_000_000L)
    }

    @Test
    fun p1Payslips() {
        val read = HrRead.slips(listOf(slip(start = "2026-10-01"), slip()), me)!!
        assertEquals(listOf(LocalDate.of(2026, 11, 1), LocalDate.of(2026, 10, 1)), read.map { it.start })
        assertEquals(0, BigDecimal("45000.5").compareTo(read[0].net))
        assertEquals("₹45,000.50", HrRead.money(read[0].net!!, read[0].currency))
        // A net pay that is no number: that slip shows no amount at all, never 0.
        assertNull(HrRead.slips(listOf(slip(net = "lots")), me)!!.single().net)
        assertNull(HrRead.slips(listOf(slip(net = null)), me)!!.single().net)
        // P144: someone else's slip makes the list unreadable.
        assertNull(HrRead.slips(listOf(slip(), slip("EMP-B")), me))
        assertNull(HrRead.slips(listOf(slip().minus("start_date")), me))
        // Only submitted slips: a draft, a cancelled one or no docstatus at all makes the list unreadable.
        assertEquals(1, HrRead.slips(listOf(slip() + ("docstatus" to 1.0)), me)!!.size)
        for (state in listOf(0, 2, "1", null)) assertNull("docstatus $state", HrRead.slips(listOf(slip() + ("docstatus" to state)), me))
    }

    @Test
    fun p2PayAndBankDetails() {
        val row = mapOf(
            "employee" to me, "employee_name" to "A. Example", "salary_currency" to "INR", "ctc" to 600000.0,
            "salary_mode" to "Bank", "bank_name" to "Example Bank", "bank_ac_no" to "001234567890", "iban" to "",
        )
        val read = HrRead.pay(listOf(row))!!.single()
        assertEquals(0, BigDecimal("600000").compareTo(read.ctc))
        assertEquals("001234567890", read.account)
        assertNull(read.iban)
        assertNull(HrRead.pay(listOf(row + ("ctc" to null)))!!.single().ctc)
        assertEquals(emptyList<PayRecord>(), HrRead.pay(emptyList<Any>()))
        assertNull(HrRead.pay(listOf(row - "employee")))
        assertNull(HrRead.pay(listOf(row + ("ctc" to "a lot"))))
        assertNull(HrRead.pay(listOf(row + ("bank_ac_no" to 1234567890))))
        assertNull(HrRead.pay(null))
    }

    @Test
    fun p3Masking() {
        assertEquals("•••• 7890", HrRead.mask("001234567890"))
        assertEquals("•••• 7890", HrRead.mask("0012 3456 7890"))
        assertEquals("•••• 5678", HrRead.mask("12345678"))
        for (short in listOf("12345", "123456", "1234567", "7890", "")) assertEquals(short, "••••", HrRead.mask(short))
        // An IBAN the same way.
        assertEquals("•••• 3000", HrRead.mask("GB33 BUKB 2020 1555 5555 3000"))
    }

    @Test
    fun p4Money() {
        // b111: a currency left out is never guessed as rupees.
        assertEquals("1,50,000.00 (currency not sent)", HrRead.money(BigDecimal("150000"), null))
        assertEquals("1,50,000.00 (currency not sent)", HrRead.money(BigDecimal("150000"), " \u200B "))
        assertEquals("₹1,50,000.00", HrRead.money(BigDecimal("150000"), "inr"))
        assertEquals("USD 1,50,000.00", HrRead.money(BigDecimal("150000"), "USD"))
        // Negative, and more than two decimals: every one kept, never rounded.
        assertEquals("-₹1,250.50", HrRead.money(BigDecimal("-1250.5"), "INR"))
        assertEquals("USD -3.10", HrRead.money(BigDecimal("-3.1"), "USD"))
        assertEquals("₹100.125", HrRead.money(BigDecimal("100.125"), "INR"))
        assertEquals("KWD 12.1255", HrRead.money(BigDecimal("12.1255"), "KWD"))
        assertEquals("-500.125 (currency not sent)", HrRead.money(BigDecimal("-500.125"), null))
        // A double from the JSON reader is taken by its written form, never by its binary value.
        assertEquals(0, BigDecimal("0.1").compareTo(HrRead.decimal(0.1)))
        assertEquals(0, BigDecimal("12500000").compareTo(HrRead.decimal(1.25E7)))
        assertNull(HrRead.decimal(Double.NaN))
        assertNull(HrRead.decimal("1e5"))
        assertNull(HrRead.decimal(true))
    }
}
