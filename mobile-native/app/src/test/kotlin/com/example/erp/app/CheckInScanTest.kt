package com.example.erp.app

import android.media.AudioManager
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.height
import com.example.erp.core.Attendance
import com.example.erp.core.Contrast
import com.example.erp.core.Cue
import com.example.erp.core.CueJudge
import com.example.erp.core.FaceBox
import com.example.erp.core.FrameFacts
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.PhotoCheck
import com.example.erp.face.DONE
import com.example.erp.face.FIX
import com.example.erp.face.Guide
import com.example.erp.face.NOW
import com.example.erp.face.Step
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The round scan of the own check-in on a phone without the face files: what each frame draws, and the page in every
 * look, at double font size and on a tablet. The camera itself and the face finder run only on a phone.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w360dp-h740dp")
class CheckInScanTest {
    @get:Rule
    val compose = createComposeRule()

    private fun scan(asked: Cue?, seen: Boolean = false, started: Boolean = true, lean: Float = 0f, problem: String? = null, face: Boolean = true) =
        scanOf(face, asked, seen, started, lean, 0f, problem)

    @Test
    fun noFaceYetIsTheEmptyRing() {
        assertEquals(EMPTY_RING, scan(null, face = false, problem = "No face in view."))
        assertEquals(EMPTY_RING, scan(Cue.BLINK, face = false, problem = "No face in view."))
        assertEquals(null, EMPTY_RING.step)
        assertEquals(null, EMPTY_RING.problem)
    }

    /** The side asked fills with the turn the judge measures, and is full when the judge passes it. */
    @Test
    fun theSideFillsWithTheTurnTheJudgeSees() {
        for ((cue, step, side) in listOf(Triple(Cue.TURN_LEFT, Step.LEFT, 1), Triple(Cue.TURN_RIGHT, Step.RIGHT, -1))) {
            val judge = CueJudge(cue)
            var now = 0L
            fun frame(turn: Double): Guide {
                now += 33
                val seen = judge.frame(1, 0.0, turn, now, FaceBox(0.5, 0.6, 0.4, 0.15))
                return scan(cue, seen, judge.started, judge.lean(turn).toFloat())
            }
            assertEquals("nothing fills before the straight start", 0f, frame(0.5 + side * 0.1).progress)
            repeat(CueJudge.START_FRAMES + 1) { frame(0.5) }
            assertEquals(step, frame(0.5).step)
            assertEquals("the other way fills nothing", 0f, frame(0.5 - side * 0.06).progress)
            assertEquals(0.5f, frame(0.5 + side * 0.06).progress, 0.001f)
            val done = frame(0.5 + side * 0.125)
            assertEquals("the step is done: its side is green", setOf(step.name), done.done)
            assertEquals(null, done.step)
        }
        // Something still to correct after the turn: the words say it, and its side stays green.
        val dim = scan(Cue.TURN_LEFT, seen = true, problem = "More light, please.")
        assertEquals(setOf(Step.LEFT.name), dim.done)
        assertEquals("amber would cover the green side", null, dim.problem)
        assertEquals("a blink has no side", "More light, please.", scan(Cue.BLINK, seen = true, problem = "More light, please.").problem)
        assertEquals(Step.BLINK_ONCE, scan(Cue.BLINK).step)
        assertEquals(0f, scan(Cue.BLINK).progress)
    }

    /** Every hint reaches the ring in the words it knows; while the head turns none is drawn. */
    @Test
    fun everyHintIsOneTheRingKnows() {
        val good = FrameFacts(1, 0.2, 0.5, 0.48, 120.0, 100.0)
        assertEquals(null, scan(null, problem = PhotoCheck.problem(good, false)).problem)
        for ((facts, words) in listOf(
            FrameFacts(0) to "No face found", FrameFacts(2) to "Only one person, please.",
            good.copy(eyeGap = 0.05) to "Come a little closer.", good.copy(eyeGap = 0.4) to "Move back a little.",
            good.copy(centreX = 0.9) to "Move your face to the middle.", good.copy(brightness = 10.0) to "More light, please.",
            good.copy(brightness = 250.0) to "Too bright. Move out of the direct light.", good.copy(sharpness = 1.0) to "Hold the phone still.",
        )) {
            assertEquals(words, scan(null, problem = PhotoCheck.problem(facts, false)!!).problem)
            assertEquals(null, scan(Cue.TURN_LEFT, problem = PhotoCheck.problem(facts, false)).problem)
        }
    }

    /** The ring's marks on its white ground, the same in every look (3:1, a graphic; the words stand below it). */
    @Test
    fun theRingsMarksAreSeen() {
        for (mark in listOf(NOW, DONE, FIX)) {
            assertTrue("$mark", Contrast.ratio((mark.toArgb() and 0xFFFFFF).toLong(), (Look.ScreenLight.toArgb() and 0xFFFFFF).toLong()) >= 3.0)
        }
    }

    private var look by mutableStateOf(Palettes.LIGHT)
    private var guide by mutableStateOf(EMPTY_RING)
    private var words by mutableStateOf("Look at the camera.")

    private fun page() = compose.setContent {
        ErpTheme(look) {
            Box(Modifier.fillMaxSize().background(Look.Ground)) {
                CameraPage("Your photo", guide, screenLight = true, slow = 0.4f, StatusKind.INFO, words, {}, below = { SoundOff() }) { Box(Modifier.fillMaxSize().background(Color.Blue)) }
            }
        }
    }

    /** Green all around once the photo is taken, and the picture still in full: no tick before the server's yes. */
    @Test
    fun theGreenRingHasNoTick() {
        compose.mainClock.autoAdvance = false
        guide = GREEN_RING
        page()
        compose.mainClock.advanceTimeBy(1500)
        val map = compose.onNodeWithContentDescription("Camera").captureToImage().toPixelMap()
        var green = 0
        var ring = 0
        for (y in 0 until map.height) for (x in 0 until map.width) when (map[x, y].toArgb()) {
            DONE.toArgb() -> green++
            NOW.toArgb(), Color(0xFFD5DDD9).toArgb() -> ring++
        }
        assertTrue("green strokes: $green", green > 500)
        // The head dot is the only mark left in another colour.
        assertTrue("other strokes: $ring", ring < 200)
        // The tick lays white over the picture and a green line through its lower middle.
        assertEquals(Color.Blue.toArgb(), map[map.width / 2 - map.width / 20, map.height / 2 + map.height / 10].toArgb())
    }

    /** The arrow beside the ring stays on the white ground, also at its furthest and on a narrow phone. */
    private fun arrowInside() {
        compose.mainClock.autoAdvance = false
        page()
        for (cue in listOf(Cue.TURN_LEFT, Cue.TURN_RIGHT)) {
            guide = scan(cue, lean = 0f)
            repeat(15) {
                compose.mainClock.advanceTimeBy(100)
                val map = compose.onNodeWithContentDescription("Camera").captureToImage().toPixelMap()
                val across = (0 until map.width).filter { x -> (0 until map.height).any { y -> map[x, y].toArgb() == NOW.toArgb() } }
                assertTrue("$cue: the arrow is drawn", if (cue == Cue.TURN_LEFT) across.min() < map.width / 8 else across.max() > map.width * 7 / 8)
                assertTrue("$cue: from ${across.min()} to ${across.max()} of ${map.width}", across.min() > 0 && across.max() < map.width - 1)
            }
        }
    }

    @Test fun theArrowIsSeenInFull() = arrowInside()
    @Test @Config(qualifiers = "w320dp-h568dp") fun theArrowIsSeenInFullOnASmallPhone() = arrowInside()

    /** [soundOff]: the media volume at 0, so the page also carries the "Sound is off..." line. */
    private fun everyLook(least: Int, soundOff: Boolean = false) {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, if (soundOff) 0 else 5, 0)
        compose.mainClock.autoAdvance = false
        page()
        for (now in listOf<Palette>(Palettes.LIGHT, Palettes.DARK, Palettes.OUTDOOR)) for ((picture, said) in listOf(
            EMPTY_RING to "Look at the camera.",
            scan(Cue.TURN_LEFT, lean = 0.6f) to "Once more. Turn your head to your left.",
            scan(null, problem = "More light, please.") to "Too bright. Move out of the direct light.",
            // The ring at its widest beside words as long as any.
            scan(null, problem = "Come a little closer.") to "Once more. Turn your head to your right.",
            GREEN_RING to "Taking the photo.",
        )) {
            look = now
            guide = picture
            words = said
            compose.mainClock.advanceTimeBy(1000) // the ring has reached its width
            compose.onNodeWithText(said).assertIsDisplayed()
            val back = compose.onNodeWithText("Back").assertIsDisplayed().getUnclippedBoundsInRoot()
            assertTrue("${now.name}: Back is whole: $back", back.height >= 48.dp && back.bottom <= compose.onRoot().getUnclippedBoundsInRoot().bottom)
            val what = compose.onNodeWithText(said).getUnclippedBoundsInRoot()
            assertTrue("${now.name}: \"$said\" is whole: $what, Back $back", what.bottom <= back.top)
            compose.onAllNodesWithText(Attendance.SOUND_OFF).assertCountEquals(if (soundOff) 1 else 0)
            val ring = compose.onNodeWithContentDescription("Camera").assertIsDisplayed().getUnclippedBoundsInRoot()
            assertTrue("${now.name}: the ring is ${ring.height} high", ring.height >= least.dp)
            if (soundOff && picture.problem != "More light, please.") { // that hint's sign stands at the top edge
                val map = compose.onNodeWithContentDescription("Camera").captureToImage().toPixelMap()
                for (y in listOf(0, map.height - 1)) assertTrue("\"$said\": the ring stays inside its white ground", (0 until map.width).all { map[it, y].toArgb() == Look.ScreenLight.toArgb() })
            }
        }
        if (soundOff) {
            compose.onNodeWithText(Attendance.SOUND_OFF).performScrollTo()
            compose.mainClock.advanceTimeBy(1000)
            val line = compose.onNodeWithText(Attendance.SOUND_OFF).assertIsDisplayed().getUnclippedBoundsInRoot()
            assertTrue("the sound-off line can be read to its end: $line", line.bottom <= compose.onNodeWithText("Back").getUnclippedBoundsInRoot().top)
        }
    }

    @Test fun thePageInEveryLook() = everyLook(300)
    @Test @Config(fontScale = 2.0f) fun thePageAtDoubleFontSize() = everyLook(240)
    @Test @Config(qualifiers = "w320dp-h568dp", fontScale = 2.0f) fun thePageOnASmallPhoneAtDoubleFontSize() = everyLook(140)
    @Test @Config(qualifiers = "w1280dp-h800dp-land", fontScale = 2.0f) fun thePageOnATabletAtDoubleFontSize() = everyLook(300)
    // Media volume 0 at double font size: the ring keeps 164 dp (172 with its margin), the words scroll, Back stays whole.
    @Test @Config(fontScale = 2.0f) fun soundOffAtDoubleFontSize() = everyLook(172, soundOff = true)
    @Test @Config(qualifiers = "w360dp-h640dp", fontScale = 2.0f) fun soundOffOnAShortPhoneAtDoubleFontSize() = everyLook(172, soundOff = true)
    @Test @Config(qualifiers = "w320dp-h568dp", fontScale = 2.0f) fun soundOffOnASmallPhoneAtDoubleFontSize() = everyLook(172, soundOff = true)
    @Test @Config(qualifiers = "w1280dp-h800dp-land", fontScale = 2.0f) fun soundOffOnATabletAtDoubleFontSize() = everyLook(300, soundOff = true)

    /** Off the own check-in the page keeps its plain picture. */
    @Test
    fun withoutTheScanThePictureIsAsBefore() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { CameraPage("The worker's photo", null, screenLight = false, slow = null, StatusKind.WAIT, "Hold still.", {}) { Box(Modifier.fillMaxSize().background(Color.Blue)) } }
        }
        val map = compose.onNodeWithContentDescription("Camera").captureToImage().toPixelMap()
        assertEquals(Color.Blue.toArgb(), map[2, 2].toArgb())
    }
}
