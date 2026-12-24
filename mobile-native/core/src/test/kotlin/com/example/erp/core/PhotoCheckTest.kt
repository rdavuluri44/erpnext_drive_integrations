package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in PhotoCheck.kt. */
class PhotoCheckTest {
    private val good = FrameFacts(faces = 1, eyeGap = 0.2, centreX = 0.5, centreY = 0.48, brightness = 120.0, sharpness = 80.0)

    @Test
    fun p1OneFaceOnly() {
        assertNull(PhotoCheck.problem(good, lit = false))
        assertEquals("No face in view.", PhotoCheck.problem(good.copy(faces = 0), lit = false))
        assertEquals("Only one face, please.", PhotoCheck.problem(good.copy(faces = 2), lit = false))
    }

    @Test
    fun p2TheSize() {
        assertNull(PhotoCheck.problem(good.copy(eyeGap = 0.10), lit = false))
        assertNull(PhotoCheck.problem(good.copy(eyeGap = 0.32), lit = false))
        assertEquals("Come a little closer.", PhotoCheck.problem(good.copy(eyeGap = 0.099), lit = false))
        assertEquals("Move back a little.", PhotoCheck.problem(good.copy(eyeGap = 0.321), lit = false))
    }

    @Test
    fun p3InTheMiddle() {
        assertNull(PhotoCheck.problem(good.copy(centreX = 0.675, centreY = 0.695), lit = false)) // just inside both limits
        assertEquals("Move the face to the middle.", PhotoCheck.problem(good.copy(centreX = 0.69), lit = false))
        assertEquals("Move the face to the middle.", PhotoCheck.problem(good.copy(centreY = 0.25), lit = false))
    }

    @Test
    fun p4TheLight() {
        assertNull(PhotoCheck.problem(good.copy(brightness = 60.0), lit = false))
        assertEquals("More light, please.", PhotoCheck.problem(good.copy(brightness = 59.0), lit = false))
        // With the screen light or the torch on, a darker face is enough.
        assertNull(PhotoCheck.problem(good.copy(brightness = 35.0), lit = true))
        assertEquals("More light, please.", PhotoCheck.problem(good.copy(brightness = 34.0), lit = true))
        assertNull(PhotoCheck.problem(good.copy(brightness = 225.0), lit = false))
        assertEquals("Too bright. Move out of the direct light.", PhotoCheck.problem(good.copy(brightness = 226.0), lit = false))
    }

    @Test
    fun p5Sharp() {
        assertNull(PhotoCheck.problem(good.copy(sharpness = 25.0), lit = false))
        assertEquals("Hold the phone still.", PhotoCheck.problem(good.copy(sharpness = 24.9), lit = false))
    }

    @Test
    fun p6ThreeGoodFramesInARow() {
        var s = PhotoCheck.Steady()
        repeat(2) { s = s.next(good, 120.0) }
        assertFalse(s.ready)
        s = s.next(good.copy(sharpness = 1.0), 120.0) // one bad frame starts again
        assertFalse(s.ready)
        repeat(3) { s = s.next(good, 120.0) }
        assertTrue(s.ready)
    }

    @Test
    fun p7TheLightGoesOnAfterFiveDarkFramesAndStays() {
        var s = PhotoCheck.Steady()
        repeat(4) { s = s.next(good, 50.0) }
        assertFalse(s.lit)
        s = s.next(good, 80.0) // a brighter frame resets the count
        repeat(4) { s = s.next(good, 50.0) }
        assertFalse(s.lit)
        s = s.next(good, 50.0)
        assertTrue(s.lit)
        repeat(10) { s = s.next(good, 200.0) }
        assertTrue("never off by itself while the camera is open", s.lit)
        // No light to put on (a rear camera without a torch): a face at 40 never becomes ready, however dark.
        var none = PhotoCheck.Steady()
        repeat(10) { none = none.next(good.copy(brightness = 40.0), 40.0, canLight = false) }
        assertFalse(none.lit)
        assertFalse(none.ready)
        // Lit, a face at 40 is good enough.
        s = PhotoCheck.Steady(lit = true)
        repeat(3) { s = s.next(good.copy(brightness = 40.0), 40.0) }
        assertTrue(s.ready)
    }

    @Test
    fun p8BrightnessAndSharpness() {
        assertEquals(0.0, PhotoCheck.brightness(IntArray(0)), 0.0)
        assertEquals(100.0, PhotoCheck.brightness(IntArray(16) { 100 }), 0.0)
        // A flat picture has no edges; a checkerboard is very sharp.
        assertEquals(0.0, PhotoCheck.sharpness(IntArray(25) { 128 }, 5, 5), 0.0)
        val board = IntArray(36) { i -> if ((i % 6 + i / 6) % 2 == 0) 0 else 255 }
        assertTrue(PhotoCheck.sharpness(board, 6, 6) > 1_000.0)
        assertEquals("too small", 0.0, PhotoCheck.sharpness(IntArray(4) { it * 60 }, 2, 2), 0.0)
        assertEquals("fewer values than the size says", 0.0, PhotoCheck.sharpness(IntArray(8), 3, 3), 0.0)
    }

    /** S2 (`photo_max_side_px`): the long side at most the setting, never made larger. */
    @Test
    fun photoSideFollowsTheSetting() {
        assertEquals(1280 to 960, PhotoCheck.fit(1920, 1440, 1280))
        assertEquals(480 to 640, PhotoCheck.fit(1440, 1920, 640))
        assertEquals(1920 to 1440, PhotoCheck.fit(1920, 1440, 1920))
        assertEquals(640 to 480, PhotoCheck.fit(640, 480, 1280))
    }
}
