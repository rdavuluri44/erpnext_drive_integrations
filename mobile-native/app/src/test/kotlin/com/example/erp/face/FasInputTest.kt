package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.MessageDigest

/**
 * MiniFASNet's input in Kotlin against OpenCV 5.0 itself (MD, 1 Dec: a step replaces OpenCV only once proven equal).
 * OpenCV's bytes for the same synthetic pictures are in fas_opencv.txt (mobile-native/tools/fas_fixture.py write):
 * 600 frames with a face box (crop, then resize to 80 x 80) and 225 resize-only sizes from 2 to 641 pixels each way
 * (up, down, exactly half). Allowed difference: none; every byte must be the same.
 */
class FasInputTest {
    private val expected = javaClass.getResourceAsStream("/fas_opencv.txt")!!.bufferedReader().readLines()
        .filter { !it.startsWith("#") }.associate { line ->
            val p = line.split(" ")
            (p[0] + " " + p[1] + if (p[0] == "size") " " + p[2] else "") to p.drop(if (p[0] == "size") 3 else 2)
        }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    @Test
    fun cropAndResizeMatchOpenCvByteForByte() {
        val wrong = mutableListOf<String>()
        for (i in 0 until FasSynthetic.CASES) {
            val c = FasSynthetic.case(i)
            val want = expected.getValue("frame $i")
            val box = FasInput.cropBox(c.width, c.height, c.box, c.scale)
            assertEquals("frame $i crop", want.dropLast(1).joinToString(" "), box?.joinToString(" ") ?: "-")
            val got = FasInput.bgr(FasSynthetic.picture(c.seed, c.width, c.height), c.width, c.height, c.box, c.scale)
            if ((got?.let(::sha) ?: "-") != want.last()) wrong += "frame $i"
        }
        assertEquals("frames that differ from OpenCV", emptyList<String>(), wrong)
    }

    @Test
    fun resizeMatchesOpenCvAtEverySize() {
        val wrong = mutableListOf<String>()
        for (w in FasSynthetic.SIZES) for (h in FasSynthetic.SIZES) {
            if (sha(FasInput.resize(FasSynthetic.sized(w, h), w, h)) != expected.getValue("size $w $h").last()) wrong += "${w}x$h"
        }
        assertEquals("sizes that differ from OpenCV", emptyList<String>(), wrong)
        assertEquals(825, expected.size)
    }

    @Test
    fun aBoxOutsideThePictureGivesNoInput() {
        val argb = IntArray(100 * 100)
        assertEquals(null, FasInput.bgr(argb, 100, 100, floatArrayOf(300f, 300f, 20f, 20f), 2.7))
        assertTrue(FasInput.bgr(argb, 100, 100, floatArrayOf(40f, 40f, 20f, 20f), 2.7)!!.size == 80 * 80 * 3)
    }
}
