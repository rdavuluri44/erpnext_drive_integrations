package com.example.erp.face

import android.media.AudioManager
import androidx.compose.foundation.layout.Column
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import com.example.erp.app.ErpTheme
import com.example.erp.app.SoundOff
import com.example.erp.core.Attendance
import com.example.erp.core.Palettes
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * b136 (MD 18 Dec: calm guidance): no red cross while the face is being read or checked, nor for a capture to take
 * again; it stays only for a real refusal of a live face. The "Sound is off" line shows when the media volume is 0,
 * and is said once; with the sound on there is no line.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CalmCheckTest {
    @get:Rule
    val compose = createComposeRule()

    private fun card(check: Check) = compose.setContent {
        ErpTheme(Palettes.LIGHT) { Column { FaceCard(check, emptyList(), face = true, run = null, onAgain = {}, onDone = {}, cue = null, stepped = true, calm = true) } }
    }

    @Test
    fun noCrossWhileTheFaceIsChecked() {
        card(Check(own = true, byName = false, team = null).apply { live = true; finished = true })
        compose.onNodeWithText("Checking").assertExists()
        compose.onNodeWithText("Checking the face.").assertExists()
        assertEquals(0, compose.onAllNodesWithText("✗").fetchSemanticsNodes().size)
    }

    @Test
    fun noCrossForACaptureToTakeAgain() {
        card(Check(own = true, byName = false, team = null).apply { live = false; finished = true; good = false; headline = "Take it again" })
        compose.onNodeWithText("Take it again").assertExists()
        assertEquals(0, compose.onAllNodesWithText("✗").fetchSemanticsNodes().size)
    }

    @Test
    fun theCrossStaysForARealRefusal() {
        card(Check(own = true, byName = false, team = null).apply { live = true; finished = true; good = false; headline = "Not accepted" })
        compose.onNodeWithText("✗").assertExists()
    }

    @Test
    fun theSoundOffLineShowsWithTheMediaVolumeAtZero() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 0, 0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        compose.onNodeWithText(Attendance.SOUND_OFF).assertExists()
    }

    /** P381: on silent and vibrate the voice speaks at the media volume, so there is no line; at volume 0 there is. */
    @Test
    fun onSilentAndVibrateOnlyTheMediaVolumeCounts() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        val shown = androidx.compose.runtime.mutableStateOf(0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.runtime.key(shown.value) { SoundOff() } } }
        for (mode in listOf(AudioManager.RINGER_MODE_SILENT, AudioManager.RINGER_MODE_VIBRATE)) for ((volume, lines) in listOf(5 to 0, 0 to 1)) {
            audio.ringerMode = mode
            audio.setStreamVolume(AudioManager.STREAM_MUSIC, volume, 0)
            compose.runOnIdle { shown.value++ }
            assertEquals("ringer $mode, media volume $volume", lines, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
        }
    }

    /** Review 6a: an accepted online check-in goes on by itself (no "Use this"); team marking keeps its button. */
    @Test
    fun useThisOnlyWithoutTheStep() {
        val accepted = { Check(own = false, byName = false, team = null).apply { live = true; finished = true; good = true; headline = "Live face"; photo = "data:image/jpeg;base64,AAAA" } }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Column {
                    FaceCard(accepted(), emptyList(), face = false, run = null, onAgain = {}, onDone = {}, cue = null, stepped = true)
                    FaceCard(accepted(), emptyList(), face = false, run = null, onAgain = {}, onDone = {}, cue = null, stepped = false)
                }
            }
        }
        assertEquals("only the card without the step", 1, compose.onAllNodesWithText("Use this").fetchSemanticsNodes().size)
    }

    @Test
    fun noSoundOffLineWithTheSoundOn() {
        val audio = RuntimeEnvironment.getApplication().getSystemService(AudioManager::class.java)
        audio.ringerMode = AudioManager.RINGER_MODE_NORMAL
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SoundOff() } }
        assertEquals(0, compose.onAllNodesWithText(Attendance.SOUND_OFF).fetchSemanticsNodes().size)
    }

    /** P318 (owner and MD 20 Dec): team marking and registration keep the red cross for a capture to take again. */
    @Test
    fun teamMarkingKeepsTheCrossForACaptureToTakeAgain() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Column {
                    FaceCard(Check(own = false, byName = false, team = null).apply { live = false; finished = true; good = false; headline = "Take it again" },
                        emptyList(), face = true, run = null, onAgain = {}, onDone = {}, cue = null)
                }
            }
        }
        compose.onNodeWithText("✗").assertExists()
    }

    /** P318: off the self check-in the cross shows while checking too, as before. */
    @Test
    fun teamMarkingKeepsTheCrossWhileChecking() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                Column { FaceCard(Check(own = false, byName = false, team = null).apply { live = true; finished = true }, emptyList(), face = true, run = null, onAgain = {}, onDone = {}, cue = null) }
            }
        }
        compose.onNodeWithText("✗").assertExists()
    }

    /** P318: the red ring and buzz for a capture to take again: none on the self check-in, kept elsewhere. */
    @Test
    fun ringAndBuzzOnlyOffTheSelfCheckIn() {
        assertEquals(null, ringOutcome(false, live = false, calm = true))
        assertEquals(false, ringOutcome(false, live = false, calm = false))
        assertEquals(false, ringOutcome(false, live = true, calm = true))
        assertEquals(true, ringOutcome(true, live = true, calm = true))
    }

    /** P318: the self check-in's voice on the media volume; registration, team marking and the trial as before. */
    @Test
    fun theOldVoicePathOffTheSelfCheckIn() {
        assertEquals(android.media.AudioAttributes.USAGE_MEDIA, voiceUsage(true))
        assertEquals(android.media.AudioAttributes.USAGE_ASSISTANCE_SONIFICATION, voiceUsage(false))
    }
}
