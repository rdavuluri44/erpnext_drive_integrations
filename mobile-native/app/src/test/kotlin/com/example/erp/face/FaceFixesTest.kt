package com.example.erp.face

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.util.Base64
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The plan of 1 Dec: the small fixes of the face trial's port that can be checked without the models. */
class FaceFixesTest {
    private val face = FloatArray(AURA_SIZE) { 0.044f }
    private val hour = 60 * 60_000L

    @Test
    fun fix1TheFailedChecksCountTheGroupedAttempts() {
        val now = 10 * 24 * hour
        // Three tries within ten minutes ("Again" twice) are one attempt; a try two hours later is the second.
        val fails = listOf(now - 3 * hour, now - 3 * hour + 60_000, now - 3 * hour + 120_000, now - hour)
            .map { Failure("Worker A", face, it) }
        assertEquals(" · failed checks 2 of 3", failedNote("Worker A", fails, now))
        assertEquals("", failedNote("Worker B", fails, now))
        // Older than 7 days: not counted.
        assertEquals("", failedNote("Worker A", listOf(Failure("Worker A", face, now - 8 * 24 * hour)), now))
    }

    @Test
    fun fix2ThePanelNamesOnlyTheLightReallyAdded() {
        assertEquals(" · torch on", lightNote("torch"))
        assertEquals(" · screen light on", lightNote("screen"))
        assertEquals("", lightNote("none")) // the back camera of a phone without a torch
    }

    @Test
    fun fix3AStepThatStoppedIsNotCalledNotLive() {
        // A timeout after some readings: the step's own words.
        assertEquals("Could not finish: little left", checkTitle("Not a live face", null, true, true, Step.LITTLE_LEFT))
        assertEquals("Could not finish: look", checkTitle("Not a live face", null, true, true, Step.LOOK))
        // The photo-or-screen check or the flatness said not live: kept.
        assertEquals("Not a live face", checkTitle("Not a live face", null, true, false, Step.AGAIN))
        // A session failure title still comes first when there is a template, as in the trial.
        assertEquals("Only one person, please. Try again.", checkTitle("Not a live face", "Only one person, please. Try again.", true, true, Step.LOOK))
        assertEquals("No face seen. Try again.", checkTitle("No face seen. Try again.", "The face left the picture. Try again.", false, true, Step.LOOK))
        // Any other title of the check is never replaced by a stopped step.
        assertEquals("No face seen. Try again.", checkTitle("No face seen. Try again.", null, false, true, Step.LOOK))
    }

    @Test
    fun fix4ARegistrationSentToThePmIsGreen() {
        assertTrue(resultGood("Registration of Worker A sent to the PM for approval."))
        assertTrue(resultGood("Re-registration of Worker A sent to the PM for approval."))
        assertTrue(resultGood("Recognised: Worker A"))
        assertTrue(resultGood("Registration complete: Worker A"))
        assertFalse(resultGood("Not a live face"))
        assertFalse(resultGood("Could not finish: look"))
        assertFalse(resultGood("Not saved: the request could not be kept"))
        assertFalse(resultGood("Registration of Worker A"))
    }

    @Test
    fun theReCheckPhotoIsAtMost1280() {
        assertEquals(1280 to 960, photoSize(1920, 1440))
        assertEquals(960 to 1280, photoSize(1440, 1920))
        assertEquals(640 to 480, photoSize(640, 480)) // the usual analysis frame: kept as it is
        assertEquals(1280 to 1280, photoSize(1280, 1280))
    }
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class FacePhotoTest {
    @Test
    fun thePhotoIsAJpegDataUrlAndTheFrameIsLeftAsItIs() {
        val frame = Bitmap.createBitmap(1600, 1200, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.GRAY) }
        val url = photoUrl(frame)
        assertTrue(url.startsWith("data:image/jpeg;base64,"))
        val bytes = Base64.decode(url.substringAfter(","), Base64.NO_WRAP)
        assertEquals(0xFF.toByte(), bytes[0]) // JPEG starts FF D8
        assertEquals(0xD8.toByte(), bytes[1])
        val back = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
        assertEquals(1280, back.width)
        assertEquals(960, back.height)
        assertFalse(frame.isRecycled) // the analyser recycles its own frame
        assertEquals(1600, frame.width)
    }

    /** MD hand test, 1 Dec: one count on the camera screen; "Step 1 of 1" never stands beside "Hold still (1 of 4)". */
    @Test
    fun theCameraScreenShowsOneCountOnly() {
        assertEquals("Attendance check · Photo", stepLine(1, 1, "Attendance check · Photo"))
        assertEquals("Step 3 of 8 · Registration of Worker A", stepLine(3, 8, "Registration of Worker A"))
    }
}
