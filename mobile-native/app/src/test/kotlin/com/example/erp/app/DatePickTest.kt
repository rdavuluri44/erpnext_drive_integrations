package com.example.erp.app

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.layout.findRootCoordinates
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHasNoClickAction
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import com.example.erp.core.DayWords
import com.example.erp.core.Palettes
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P314: our own month grid on the smallest phone at the largest text, and picking with it. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class DatePickTest {
    @get:Rule
    val compose = createComposeRule()

    private val today = LocalDate.of(2026, 12, 20) // a Sunday
    private var from = today
    private var to = today

    private var palette by mutableStateOf(Palettes.LIGHT)
    private val notes = listOf(DayNote(LocalDate.of(2026, 12, 25), LocalDate.of(2026, 12, 25), "Holiday: Fri 25-Dec, Christmas.", NoteKind.HOLIDAY))

    private fun show(size: TextSize = TextSize.PHONE, first: LocalDate = today) = compose.setContent {
        ErpTheme(palette, size) {
            var a by androidx.compose.runtime.remember { mutableStateOf(first) }
            var b by androidx.compose.runtime.remember { mutableStateOf(first) }
            Column {
                DaysPick(a, b, today, DayWords.dueChips(today).take(2), { !it.isBefore(today) }, DayWords.LEAVE_NOT_BEFORE_TODAY, notes, { x, y ->
                    a = x; b = y; from = x; to = y
                }, "First day" to "Last day")
            }
        }
    }

    /** Every day is at least 48 dp tall, inside the screen, and its number is not cut off. */
    private fun checkGrid() {
        val days = compose.onAllNodes(SemanticsMatcher("a day") { it.config.getOrNull(SemanticsProperties.ContentDescription)?.firstOrNull()?.matches(Regex("\\w{3} \\d{1,2}-\\w{3}.*")) == true }).fetchSemanticsNodes()
        assertTrue("the month's days are shown", days.size >= 28)
        for (node in days) {
            val density = node.layoutInfo.density
            val words = node.config[SemanticsProperties.ContentDescription].first()
            val min = with(density) { 48.dp.toPx() } - 1
            assertTrue("$words is ${node.size.height} px tall", node.size.height >= min)
            assertTrue("$words is ${node.size.width} px wide", node.size.width >= min)
            val screen = node.layoutInfo.coordinates.findRootCoordinates().size.width
            assertTrue("$words runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= screen + 1)
        }
        val numbers = compose.onAllNodes(SemanticsMatcher("a day's number") { node -> node.config.getOrNull(SemanticsProperties.Text)?.joinToString()?.matches(Regex("\\d{1,2}")) == true }, useUnmergedTree = true).fetchSemanticsNodes()
        assertTrue("the numbers are drawn", numbers.size >= 28)
        for (node in numbers) {
            val layout = mutableListOf<TextLayoutResult>()
            node.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(layout)
            // softWrap = false lays the number out at the full width, so its own width is compared with its box.
            for (text in layout) assertFalse(
                "${node.config[SemanticsProperties.Text]}: its number is cut off (box ${text.size}, text ${text.multiParagraph.width} x ${text.multiParagraph.height}, " +
                    "wide ${text.didOverflowWidth}, tall ${text.didOverflowHeight}, constraints ${text.layoutInput.constraints})",
                text.multiParagraph.maxIntrinsicWidth > text.size.width + 1 || text.didOverflowHeight,
            )
        }
    }

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp")
    fun theGridFitsThe320dpPhoneAtDoubleText() = everyLook()

    @Test @Config(fontScale = 2.0f, qualifiers = "w360dp-h740dp")
    fun theGridFitsA360dpPhoneAtDoubleText() = everyLook()

    @Test @Config(qualifiers = "w1100dp-h800dp")
    fun theGridFitsATablet() = everyLook()

    private fun everyLook() {
        show()
        for (look in Palettes.all) {
            palette = look
            compose.openCalendar()
            checkGrid()
            compose.closeCalendar()
        }
    }

    /** P317: the sheet is a window of its own; it is drawn at the text size chosen in the app, not the phone's. */
    @Test @Config(qualifiers = "w320dp-h640dp")
    fun theSheetKeepsTheAppsTextSize() {
        show(TextSize.LARGER)
        compose.openCalendar()
        val layouts = mutableListOf<TextLayoutResult>()
        compose.onNodeWithText(DayWords.LEAVE_NOT_BEFORE_TODAY, substring = true, useUnmergedTree = true).fetchSemanticsNode().config[SemanticsActions.GetTextLayoutResult].action!!(layouts)
        assertEquals(1.6f, layouts.single().layoutInput.density.fontScale)
        checkGrid()
    }

    @Test
    fun aRangeIsPickedWithTwoTapsAndBlockedDaysCannotBeTapped() {
        show()
        compose.openCalendar()
        val aloud = { words: String -> SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, words) }
        compose.onNode(dayCell(today.minusDays(1), today)).assertHasNoClickAction().assert(aloud("Cannot be picked. ${DayWords.LEAVE_NOT_BEFORE_TODAY}"))
        compose.onNode(dayCell(LocalDate.of(2026, 12, 25), today)).assertIsNotSelected().assert(aloud("Holiday: Fri 25-Dec, Christmas."))
        compose.onNodeWithText(DayWords.LEAVE_NOT_BEFORE_TODAY, substring = true).assertExists()
        compose.onNodeWithText("Holiday: Fri 25-Dec, Christmas.").assertExists()
        compose.onNode(dayCell(LocalDate.of(2026, 12, 22), today)).assertHasClickAction().performScrollTo().performClick()
        compose.onNode(dayCell(LocalDate.of(2026, 12, 22), today)).assertIsSelected()
        compose.onNodeWithText("First day Tue 22-Dec. Now tap the last day, or Done for one day.", substring = true).assertExists()
        compose.showMonth(java.time.YearMonth.of(2027, 1))
        compose.onNode(dayCell(LocalDate.of(2027, 1, 4), today)).performScrollTo().performClick()
        compose.onNodeWithText("Tue 22-Dec to Mon 04-Jan-27", substring = true).assertExists()
        compose.onNode(hasText(DayWords.DONE) and hasClickAction()).performClick()
        compose.waitForIdle()
        assertEquals(LocalDate.of(2026, 12, 22) to LocalDate.of(2027, 1, 4), from to to)
        // The form keeps our two labels, each with its day.
        for (words in listOf("First day", "Tue 22-Dec", "Last day", "Mon 04-Jan-27")) compose.onNodeWithText(words).assertExists()
        // A chip sets both days at once.
        compose.onNode(hasText(DayWords.TOMORROW) and hasClickAction()).performClick()
        assertEquals(today.plusDays(1) to today.plusDays(1), from to to)
    }

    /** A form left open over midnight: the day it holds can no longer be picked, so Done does not hand it back either. */
    @Test
    fun aDayThatIsBlockedByNowIsNotHandedBack() {
        show(first = today.minusDays(1))
        compose.openCalendar()
        val done = compose.onNode(hasText(DayWords.DONE) and SemanticsMatcher.expectValue(SemanticsProperties.Role, Role.Button))
        done.assertIsNotEnabled()
        compose.onNode(dayCell(today, today)).performScrollTo().performClick()
        done.assertIsEnabled().performClick()
        compose.waitForIdle()
        assertEquals(today to today, from to to)
    }

    @Test
    fun anEarlierDayStartsTheRangeAgain() {
        show()
        compose.pickDays(today, LocalDate.of(2026, 12, 28), LocalDate.of(2026, 12, 24), LocalDate.of(2026, 12, 26))
        assertEquals(LocalDate.of(2026, 12, 24) to LocalDate.of(2026, 12, 26), from to to)
    }
}
