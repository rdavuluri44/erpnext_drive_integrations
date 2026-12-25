package com.example.erp.core

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale

/**
 * P314: the words of every date choice (texts agreed by the owner, 20 December 2026): the
 * weekday + date line (DT), the leave days count (LC), the reasons a day cannot be picked (NP), the marks (MK) and the
 * chips (CH). Pure words and day arithmetic; the month grid itself is drawn in the app (DatePick.kt).
 */
object DayWords {
    // P363: the month names are the app's own fixed list ([Format.pattern]), never language data.
    private val WEEKDAY: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE", Locale.ENGLISH)
    private val SHORT: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE d", Locale.ENGLISH)
    private val MONTH: DateTimeFormatter = Format.pattern("MMM")
    private val MONTH_YEAR: DateTimeFormatter = Format.pattern("MMM yyyy")

    /** Half-day chips (CH8) are offered up to this many leave days; longer leave picks the half day on the calendar. */
    const val HALF_DAY_CHIPS = 14

    // CH: the chips.
    const val TODAY = "Today"
    const val TOMORROW = "Tomorrow"
    const val IN_A_WEEK = "In a week"
    const val YESTERDAY = "Yesterday"
    const val UNTIL_LEAVE_ENDS = "Until my leave ends"
    const val PICK_A_DAY = "Pick a day"
    const val DONE = "Done"
    const val CANCEL = "Cancel"
    const val WHICH_DAY = "Which day?"

    // CH13: the calendar's month buttons (the words My HR used for its months before P314).
    const val EARLIER_MONTH = "Earlier month"
    const val LATER_MONTH = "Later month"

    // DT5, DT6: the range calendar's Done bar before both days are chosen.
    const val CHOOSE_FIRST = "Choose the first day."

    // NP: why a day cannot be picked.
    const val LEAVE_NOT_BEFORE_TODAY = "Leave cannot start before today. HR records leave that has already started."
    const val DUE_NOT_BEFORE_TODAY = "A due date cannot be before today."
    const val MARK_NOT_FUTURE = "A day in the future cannot be marked."
    const val HALF_DAY_INSIDE = "The half day must be one of the leave days."
    const val EARLIER_STARTS_AGAIN = "Tapping an earlier day starts again from that day."

    /** DT1: "Thu 25-Dec", the app's one way to write a date (P363; owner, 24 December 2026); another year than today's adds it ("Mon 03-Jan-28"). */
    fun day(day: LocalDate, today: LocalDate): String =
        "${WEEKDAY.format(day)} ${if (day.year == today.year) Format.dayShort(day) else Format.date(day)}"

    /** DT1 to DT3: the line under a one-day choice. */
    fun dayLine(day: LocalDate, today: LocalDate): String = day(day, today) + when (day) {
        today -> ", today"
        today.plusDays(1) -> ", tomorrow"
        else -> ""
    }

    /** DT4: "Ends Thu 25-Dec, 18:00". */
    fun ends(moment: LocalDateTime, today: LocalDate): String = "Ends ${day(moment.toLocalDate(), today)}, ${Format.time(moment)}"

    /** DT7: "Mon 22-Dec to Wed 24-Dec"; one day: that day. */
    fun range(from: LocalDate, to: LocalDate, today: LocalDate): String =
        if (from == to) day(from, today) else "${day(from, today)} to ${day(to, today)}"

    /** DT5 to DT7: the range calendar's Done bar. */
    fun rangeStep(from: LocalDate?, to: LocalDate?, today: LocalDate): String = when {
        from == null -> CHOOSE_FIRST
        to == null -> "First day ${day(from, today)}. Now tap the last day, or Done for one day."
        else -> range(from, to, today)
    }

    /** NP4: the delegation's end stays inside the approved leave. */
    fun insideLeave(from: LocalDate, to: LocalDate, today: LocalDate): String =
        "The delegation can only end inside your approved leave (${range(from, to, today)})."

    /**
     * LC1 to LC5: the leave days count after the two dates, counted as [MyHr.count] counts. Null while a day is missing or the
     * last is before the first (the form's refusal says that); LC6 is the refusal `ONLY_HOLIDAYS` and stays there.
     */
    fun leaveCount(form: LeaveForm, type: LeaveType?, holidays: Set<LocalDate>, today: LocalDate): String? {
        val from = form.from ?: return null
        val to = form.to ?: return null
        if (to.isBefore(from)) return null
        val asked = MyHr.count(form, type, holidays)
        val inside = days(from, to).count { it in holidays }
        val half = MyHr.halfDayOf(form)?.takeIf { form.halfDay }
        val counted = inside > 0 && type?.includeHolidays == true
        return listOfNotNull(
            MyHr.days(asked) + if (counted) ", holidays counted." else ".",
            half?.let { "${day(it, today)} is a half day." },
            if (inside > 0 && !counted) "$inside ${if (inside == 1) "holiday" else "holidays"} not counted." else null,
        ).joinToString(" ")
    }

    /** MK1: "Holiday: Thu 25-Dec, Christmas." */
    fun holiday(holiday: Holiday, today: LocalDate): String = "Holiday: ${day(holiday.date, today)}, ${holiday.name}."

    /** MK2: "You already asked for Tue 23-Dec (waiting)." */
    fun asked(request: LeaveRequest, today: LocalDate): String =
        "You already asked for ${range(request.from, request.to, today)} (${request.state.word.lowercase()})."

    /** CH1 to CH3: the due-date chips, from today on. */
    fun dueChips(today: LocalDate): List<Pair<String, LocalDate>> =
        listOf(TODAY to today, TOMORROW to today.plusDays(1), IN_A_WEEK to today.plusDays(Tasks.SOON_DAYS))

    /** CH1, CH4: the chips for marking a day (never ahead of today). */
    fun markChips(today: LocalDate): List<Pair<String, LocalDate>> = listOf(TODAY to today, YESTERDAY to today.minusDays(1))

    /** CH8: one chip per leave day ("Mon 22"), or null when the leave is longer than [HALF_DAY_CHIPS] days. */
    fun halfDayChips(from: LocalDate, to: LocalDate): List<Pair<String, LocalDate>>? {
        if (to.isBefore(from) || ChronoUnit.DAYS.between(from, to) >= HALF_DAY_CHIPS) return null
        return days(from, to).map { SHORT.format(it) to it }.toList()
    }

    /** CH12: "Dec", or "Dec 2025" outside today's year. */
    fun monthChip(month: YearMonth, today: LocalDate): String = (if (month.year == today.year) MONTH else MONTH_YEAR).format(month)

    private fun days(from: LocalDate, to: LocalDate) = generateSequence(from) { it.plusDays(1) }.takeWhile { !it.isAfter(to) }
}
