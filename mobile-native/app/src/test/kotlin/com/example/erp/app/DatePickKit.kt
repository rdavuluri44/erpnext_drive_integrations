package com.example.erp.app

import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHasNoClickAction
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.ComposeTestRule
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.DayWords
import com.example.erp.core.MyHr
import java.time.LocalDate
import java.time.YearMonth

/** P314: a day of the open calendar, by its words ("Tue 22-Dec"); only a day that can be picked can be tapped. */
internal fun dayCell(day: LocalDate, today: LocalDate): SemanticsMatcher = hasContentDescription(DayWords.day(day, today))

/** P314: the calendar sheet's own Done, a button (Tasks has a "Done" tab too). */
private val sheetDone = hasText(DayWords.DONE) and hasClickAction() and SemanticsMatcher.expectValue(SemanticsProperties.Role, Role.Button)

/** P314: opens the [nth] "Pick a day" on the page. */
internal fun ComposeTestRule.openCalendar(nth: Int = 0) {
    onAllNodes(hasText(DayWords.PICK_A_DAY) and hasClickAction())[nth].also { runCatching { it.performScrollTo() } }.performClick()
    waitForIdle()
}

/** P314: shows [month] in the open calendar with its two month buttons. */
internal fun ComposeTestRule.showMonth(month: YearMonth) {
    val shown = (-36L..36L).map { month.plusMonths(it) }.firstOrNull { onAllNodes(hasText(MyHr.month(it))).fetchSemanticsNodes().isNotEmpty() }
        ?: error("no month shown in the calendar")
    val button = if (shown.isBefore(month)) DayWords.LATER_MONTH else DayWords.EARLIER_MONTH
    repeat(Math.abs(shown.until(month, java.time.temporal.ChronoUnit.MONTHS).toInt())) {
        onNode(hasContentDescription(button) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    }
    waitForIdle()
}

/** P314: picks days as a person would: "Pick a day" ([nth] on the page), each day in turn (two for a range), Done. */
internal fun ComposeTestRule.pickDays(today: LocalDate, vararg days: LocalDate, nth: Int = 0) {
    openCalendar(nth)
    for (day in days) {
        showMonth(YearMonth.from(day))
        onNode(dayCell(day, today) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    }
    onNode(sheetDone).performClick()
    waitForIdle()
}

/** P314: closes the open calendar with its close button ("Cancel"), nothing changed. */
internal fun ComposeTestRule.closeCalendar() {
    onNode(hasContentDescription(DayWords.CANCEL) and hasClickAction()).performClick()
    waitForIdle()
}

/** P314: in the open calendar, [day] is shown but cannot be tapped; [open] can. */
internal fun ComposeTestRule.assertBlocked(day: LocalDate, open: LocalDate, today: LocalDate) {
    showMonth(YearMonth.from(day))
    onNode(dayCell(day, today)).assertHasNoClickAction()
    showMonth(YearMonth.from(open))
    onNode(dayCell(open, today)).assertHasClickAction()
}
