package com.example.erp.face

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.app.AlertActions
import com.example.erp.app.AppFrame
import com.example.erp.app.ErpTheme
import com.example.erp.app.FrameState
import com.example.erp.app.PhoneCheck
import com.example.erp.app.Tool
import com.example.erp.core.Palettes
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The copied face trial's ring and its test page (plan of 1 Dec): the ring draws in every state without a crash, the
 * page says the add-on is missing on a phone without the face models, and a real build never offers the page.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class FaceGuideTest {
    @get:Rule
    val compose = createComposeRule()

    private class Case(
        val guide: Guide,
        val front: Boolean = true,
        val success: Boolean? = null,
        val dark: Boolean = false,
        val reduced: Boolean = false,
    )

    private val problems = listOf(null, "Come a little closer.", "Move back a little.", "Only one person, please.", "More light, please.")
    private val doneSets = listOf(emptySet(), setOf("UP"), setOf("LEFT", "RIGHT"), setOf("UP", "DOWN", "LEFT", "RIGHT"), setOf("STRAIGHT", "not a step"))
    private val steps = Step.entries + listOf(null)

    private fun guide(step: Step?, progress: Float = 0.5f, done: Set<String> = emptySet(), problem: String? = null) =
        Guide(step, progress, done, x = 0.3f, y = -0.2f, problem = problem, blinks = 1)

    /** Draws each case afresh (so its animations start from the beginning) and lets the clock run through them. */
    private fun drawAll(cases: List<Case>) {
        compose.mainClock.autoAdvance = false
        var shown by mutableStateOf(0)
        compose.setContent {
            val c = cases[shown]
            key(shown) {
                Box(Modifier.size(360.dp)) {
                    FaceGuide(c.guide, c.front, c.success, c.dark, c.reduced) { Box(Modifier.fillMaxSize()) }
                }
            }
        }
        for (i in cases.indices) {
            compose.runOnIdle { shown = i }
            compose.mainClock.advanceTimeBy(200) // halfway through the 450 ms sweep, or a breath
            if (cases[i].success == true) compose.mainClock.advanceTimeBy(700) // the sweep ends, the 400 ms tick draws
        }
        compose.onRoot().captureToImage() // the last frame is really drawn
    }

    @Test
    fun theRingDrawsForEveryStepEndAndCamera() {
        val cases = mutableListOf<Case>()
        for (step in steps) for (success in listOf(null, true, false)) for (front in listOf(true, false)) for (reduced in listOf(false, true)) {
            val n = cases.size
            cases += Case(guide(step, listOf(0f, 0.5f, 1f)[n % 3], doneSets[n % doneSets.size]), front, success, dark = n % 2 == 0, reduced = reduced)
        }
        drawAll(cases)
    }

    @Test
    fun theRingDrawsForEveryProgressGroundProblemAndDoneSet() {
        val cases = mutableListOf<Case>()
        for (step in listOf(null, Step.LOOK, Step.LEFT, Step.LITTLE_RIGHT)) for (progress in listOf(0f, 0.5f, 1f)) for (dark in listOf(false, true))
            for (problem in problems) for (done in doneSets) for (reduced in listOf(false, true)) {
                cases += Case(guide(step, progress, done, problem), front = cases.size % 2 == 0, dark = dark, reduced = reduced)
            }
        drawAll(cases)
    }

    @Test
    fun aDimPictureShowsTheSunAndAnEndShowsNoSymbol() {
        var success by mutableStateOf<Boolean?>(null)
        compose.setContent {
            Box(Modifier.size(360.dp)) { FaceGuide(guide(null, problem = "More light, please."), true, success, false, false) { Box(Modifier.fillMaxSize()) } }
        }
        compose.onNodeWithText("☀").assertExists()
        success = true
        compose.waitForIdle()
        assertEquals(0, compose.onAllNodesWithText("☀").fetchSemanticsNodes().size)
    }

    @Test
    fun aSuccessTurnsTheRingGreenAndAFailureDoesNot() {
        val green = Color(0xFF16A34A).toArgb()
        fun greenAfter(success: Boolean): Boolean {
            compose.mainClock.advanceTimeBy(1000) // the 450 ms sweep and the 400 ms tick, with room
            val map = compose.onRoot().captureToImage().toPixelMap()
            for (y in 0 until map.height) for (x in 0 until map.width) if (map[x, y].toArgb() == green) return true
            assertFalse("no green yet: success $success", success)
            return false
        }
        compose.mainClock.autoAdvance = false
        var end by mutableStateOf<Boolean?>(false)
        compose.setContent {
            key(end) { Box(Modifier.size(360.dp)) { FaceGuide(guide(Step.LOOK, 1f), true, end, false, true) { Box(Modifier.fillMaxSize()) } } }
        }
        assertFalse(greenAfter(false))
        compose.runOnIdle { end = true }
        assertTrue(greenAfter(true))
    }

    @Test
    fun theFacePageSaysTheAddOnIsMissingAndBackLeaves() {
        var backs = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { FaceTestPage(onBack = { backs++ }) } }
        compose.onNodeWithText(FaceKit.NOT_HERE).assertExists()
        compose.onNodeWithContentDescription("Back").performClick()
        compose.runOnIdle { assertEquals(1, backs) }
    }

    private fun frame(testBuild: Boolean) = compose.setContent {
        ErpTheme(Palettes.LIGHT) {
            AppFrame(FrameState(Palettes.LIGHT, testBuild, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f), { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
        }
    }

    @Test
    fun aRealBuildHasNoFaceTrial() {
        frame(testBuild = false)
        assertEquals("the face trial is not in the real app", 0, compose.onAllNodesWithText(Tool.FACE_TEST.title).fetchSemanticsNodes().size)
    }

    @Test
    fun aTestBuildOpensTheFaceTrialAndBackReturns() {
        frame(testBuild = true)
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.onNode(hasText(Tool.FACE_TEST.title) and hasClickAction()).performScrollTo().performClick()
        compose.onNodeWithText(FaceKit.NOT_HERE).assertExists()
        compose.onNodeWithContentDescription("Back").performClick()
        compose.onNode(hasText(Tool.FACE_TEST.title) and hasClickAction()).assertExists()
    }
}
