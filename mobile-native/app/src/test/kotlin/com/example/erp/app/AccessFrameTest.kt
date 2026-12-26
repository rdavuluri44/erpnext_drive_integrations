package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.AccessWatch
import com.example.erp.core.Palettes
import com.example.erp.core.Screen
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** P396: the open pages follow a changed access: the page on screen stays with all that is typed on it, or closes with a sentence. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AccessFrameTest {
    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val all = Screen.entries.toSet()
    private var screens by mutableStateOf(all)
    private var changed by mutableStateOf(0)
    private var rounds = 0

    private fun show() = compose.setContent {
        ErpTheme(Palettes.LIGHT) {
            AppFrame(
                FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, screens = screens),
                { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, accessChanged = changed, onAccessSaid = { changed = 0 },
            )
        }
    }

    /** As MainActivity: the pages and the count in one step. */
    private fun follows(now: Set<Screen>) {
        compose.runOnUiThread { screens = now; changed = ++rounds }
        compose.waitForIdle() // the change is seen before the clock is driven on
        compose.mainClock.advanceTimeBy(500) // the pages, then the line
        compose.waitForIdle()
    }

    private fun count(text: String) = compose.onAllNodesWithText(text).fetchSemanticsNodes().size
    private fun place(place: Place) = compose.onNode(hasText(place.label) and isSelectable())
    private fun open(tool: Tool) {
        place(Place.MORE).performClick()
        compose.onNode(hasText(tool.title) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** A role more: the new page is there at once, the text typed on the open one stays, and one line says so. */
    @Test
    fun aNewRoleShowsAndNothingTypedIsLost() {
        compose.mainClock.autoAdvance = true
        screens = all - Screen.MY_TEAM
        show()
        open(Tool.MAIL)
        compose.onNode(hasText("Write a mail") and hasClickAction()).performClick()
        compose.onNode(hasSetTextAction() and hasText("Subject")).performTextInput("Typed before")
        compose.mainClock.autoAdvance = false
        follows(all)
        assertEquals("the page and its text stay", 1, count("Typed before"))
        assertEquals(1, count(AccessWatch.UP_TO_DATE))
        assertEquals(0, count(AccessWatch.PAGE_CLOSED))
        assertEquals("said once", 0, changed)
        compose.mainClock.advanceTimeBy(16_000)
        compose.waitForIdle()
        assertEquals("the line goes by itself", 0, count(AccessWatch.UP_TO_DATE))
        compose.mainClock.autoAdvance = true
        assertEquals("still there", 1, count("Typed before"))
        place(Place.MORE).performClick()
        compose.waitForIdle()
        assertEquals("the new page is under More", 1, count(Tool.TEAM.title))
    }

    /** A role less, with its page open: it closes, and the sentence stays until it is read. The page never comes back by itself. */
    @Test
    fun aPageNoLongerForThePersonClosesWithASentence() {
        show()
        open(Tool.MAIL)
        compose.mainClock.autoAdvance = false
        follows(all - Screen.MAIL)
        assertEquals(1, count(AccessWatch.UP_TO_DATE))
        assertEquals(1, count(AccessWatch.PAGE_CLOSED))
        assertEquals("More's own list is shown", 1, count("This phone and the app"))
        assertEquals(0, count(Tool.MAIL.title))
        compose.mainClock.advanceTimeBy(60_000)
        compose.waitForIdle()
        assertEquals("it waits to be read", 1, count(AccessWatch.PAGE_CLOSED))
        compose.mainClock.autoAdvance = true
        compose.onNode(hasText("OK") and hasClickAction()).performClick()
        compose.waitForIdle()
        assertEquals(0, count(AccessWatch.PAGE_CLOSED))
        follows(all)
        assertEquals("given back: under More, not opened by itself", 1, count("This phone and the app"))
        assertEquals(0, count(AccessWatch.PAGE_CLOSED))
    }

    /** A place of the bar that goes: the first page is shown, with the sentence. */
    @Test
    fun aPlaceThatGoesLeadsToTheFirstPage() {
        show()
        place(Place.INBOX).performClick()
        compose.waitForIdle()
        compose.mainClock.autoAdvance = false
        follows(all - Screen.INBOX)
        assertEquals(1, count(AccessWatch.PAGE_CLOSED))
        assertEquals(0, compose.onAllNodes(hasText(Place.INBOX.label) and isSelectable()).fetchSemanticsNodes().size)
    }

    /** Point 4: an open face camera counts as open work until it is closed, and a moment longer. */
    @Test
    fun aRunningCaptureCountsAsOpenWork() {
        var capture by mutableStateOf(true)
        compose.setContent { if (capture) CaptureOpen() }
        compose.waitForIdle()
        assertEquals(true, OPEN_WORK.busy)
        capture = false
        compose.waitForIdle()
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofMillis(com.example.erp.core.OpenWork.SETTLE_MS))
        assertEquals(false, OPEN_WORK.busy)
    }
}
