package com.example.erp.face

import android.graphics.Bitmap
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** What `face_enrol` gets from one straight-on frame, and the live step's moves (synthetic frames only). */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class EnrolShotTest {
    @Test
    fun theFivePoints_inTheServersOrder_scaledIntoThePhotoSent() {
        // Each landmark i at (i, 2i): the points are then easy to tell apart.
        val uv = FloatArray(POINTS * 2) { k -> if (k % 2 == 0) (k / 2).toFloat() else (k / 2 * 2).toFloat() }
        val bitmap = Bitmap.createBitmap(2560, 1440, Bitmap.Config.ARGB_8888) // over 1280 px: the photo is half the size
        val shot = enrolShot(bitmap, Frame(1, uv = uv))!!
        assertTrue(shot.photo.startsWith("data:image/jpeg;base64,"))
        fun half(x: Double, y: Double) = x * 0.5 to y * 0.5
        assertEquals(listOf(
            half((33 + 133) / 2.0, (66 + 266) / 2.0), // the eye centre on the picture's left
            half((362 + 263) / 2.0, (724 + 526) / 2.0), // the other eye centre
            half(1.0, 2.0), // the nose tip
            half(61.0, 122.0), // the mouth corner on the left
            half(291.0, 582.0), // the one on the right
        ), shot.points)
        // No landmarks, no shot.
        assertEquals(null, enrolShot(bitmap, Frame(1)))
    }

    @Test
    fun theLiveStepNamesOnlyTheServersThreeMoves() {
        val all = liveActionsOf(Step.entries.toList() + Step.entries.toList())
        assertTrue(all.all { it in setOf("blink", "turn_left", "turn_right") })
        assertEquals(listOf("blink", "turn_left", "turn_right"), all)
        assertEquals(listOf("turn_right", "blink"), liveActionsOf(listOf(Step.STRAIGHT, Step.LITTLE_RIGHT, Step.UP, Step.BLINK_ONCE, Step.RIGHT)))
        assertEquals(emptyList<String>(), liveActionsOf(listOf(Step.STRAIGHT, Step.UP, Step.DOWN, Step.LOOK)))
    }
}
