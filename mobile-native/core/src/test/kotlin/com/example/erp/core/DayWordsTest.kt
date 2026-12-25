package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** P314: the texts table's lines, by id. */
class DayWordsTest {
    private val today = LocalDate.of(2026, 12, 20) // a Sunday
    private val tue22 = LocalDate.of(2026, 12, 22)
    private val wed23 = LocalDate.of(2026, 12, 23)
    private val thu24 = LocalDate.of(2026, 12, 24)
    private val fri25 = LocalDate.of(2026, 12, 25)
    private val casual = LeaveType("Casual Leave", BigDecimal("5"))

    private fun form(from: LocalDate?, to: LocalDate?, halfDay: Boolean = false, half: LocalDate? = null) =
        LeaveForm(casual.name, from, to, halfDay, half)

    private fun count(form: LeaveForm, holidays: Set<LocalDate> = emptySet(), type: LeaveType = casual) = DayWords.leaveCount(form, type, holidays, today)

    @Test
    fun dtDayLines() {
        assertEquals("Fri 25-Dec", DayWords.dayLine(fri25, today))
        assertEquals("Sun 20-Dec, today", DayWords.dayLine(today, today))
        assertEquals("Mon 21-Dec, tomorrow", DayWords.dayLine(today.plusDays(1), today))
        assertEquals("Sun 03-Jan-27", DayWords.day(LocalDate.of(2027, 1, 3), today))
        assertEquals("Ends Fri 25-Dec, 18:00", DayWords.ends(LocalDateTime.of(2026, 12, 25, 18, 0), today))
        assertEquals("Choose the first day.", DayWords.rangeStep(null, null, today))
        assertEquals("First day Tue 22-Dec. Now tap the last day, or Done for one day.", DayWords.rangeStep(tue22, null, today))
        assertEquals("Tue 22-Dec to Thu 24-Dec", DayWords.rangeStep(tue22, thu24, today))
        assertEquals("Tue 22-Dec", DayWords.range(tue22, tue22, today))
    }

    @Test
    fun lcLeaveCount() {
        assertEquals("3 days.", count(form(tue22, thu24)))
        assertEquals("3 days. 1 holiday not counted.", count(form(tue22, fri25), setOf(fri25)))
        assertEquals("2 days. 2 holidays not counted.", count(form(tue22, fri25), setOf(thu24, fri25)))
        assertEquals("4 days, holidays counted.", count(form(tue22, fri25), setOf(fri25), casual.copy(includeHolidays = true)))
        assertEquals("2.5 days. Wed 23-Dec is a half day.", count(form(tue22, thu24, true, wed23)))
        assertEquals("1.5 days. Wed 23-Dec is a half day. 1 holiday not counted.", count(form(tue22, thu24, true, wed23), setOf(thu24)))
        assertEquals("0.5 days. Tue 22-Dec is a half day.", count(form(tue22, tue22, true)))
        assertNull(count(form(tue22, null)))
        assertNull(count(form(thu24, tue22)))
    }

    /** The fingerprint text names the half day (owner, 24 December 2026). */
    @Test
    fun theSpanNamesTheHalfDay() {
        assertEquals("22-Dec-26 to 24-Dec-26, half day 23-Dec-26", MyHr.span(tue22, thu24, wed23))
        assertEquals("22-Dec-26, half day", MyHr.span(tue22, tue22, tue22))
        assertEquals("22-Dec-26 to 24-Dec-26", MyHr.span(tue22, thu24, null))
    }

    @Test
    fun npAndMk() {
        assertEquals("The delegation can only end inside your approved leave (Tue 22-Dec to Thu 24-Dec).", DayWords.insideLeave(tue22, thu24, today))
        assertEquals("Holiday: Fri 25-Dec, Christmas.", DayWords.holiday(Holiday(fri25, "Christmas"), today))
        val asked = LeaveRequest("LA-1", "EMP-A", casual.name, wed23, wed23, BigDecimal.ONE, LeaveState.OPEN, false)
        assertEquals("You already asked for Wed 23-Dec (waiting).", DayWords.asked(asked, today))
        assertEquals("You already asked for Wed 23-Dec to Thu 24-Dec (approved).", DayWords.asked(asked.copy(to = thu24, state = LeaveState.APPROVED), today))
    }

    @Test
    fun chChips() {
        assertEquals(listOf("Today" to today, "Tomorrow" to today.plusDays(1), "In a week" to today.plusDays(7)), DayWords.dueChips(today))
        assertEquals(listOf("Today" to today, "Yesterday" to today.minusDays(1)), DayWords.markChips(today))
        assertEquals(listOf("Tue 22" to tue22, "Wed 23" to wed23, "Thu 24" to thu24), DayWords.halfDayChips(tue22, thu24))
        assertEquals(14, DayWords.halfDayChips(tue22, tue22.plusDays(13))?.size)
        assertNull(DayWords.halfDayChips(tue22, tue22.plusDays(14)))
        assertEquals("Dec", DayWords.monthChip(YearMonth.of(2026, 12), today))
        assertEquals("Dec 2025", DayWords.monthChip(YearMonth.of(2025, 12), today))
    }
}
