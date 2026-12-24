package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File
import java.io.FileNotFoundException
import java.nio.file.Files
import kotlin.math.abs

/** The face models are used only when they are the pinned files, of the shape the app feeds (second review, 1 Dec). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class FacePinsTest {
    private val abc = "abc".toByteArray()
    private val abcSha = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" // FIPS 180-2's example

    @Test
    fun aModelIsUsedOnlyWithItsPinnedChecksum() {
        assertEquals(abcSha, sha256Hex(abc.inputStream()))
        val buffer = pinned(abc, "abc", abcSha)
        assertTrue(buffer.isDirect)
        assertEquals(3, buffer.remaining())
        assertThrows(IllegalStateException::class.java) { pinned("abd".toByteArray(), "abd", abcSha) }
        assertThrows(IllegalStateException::class.java) { pinned(ByteArray(0), "empty", abcSha) }
    }

    @Test
    fun aMissingModelStopsTheStart() {
        assertThrows(FileNotFoundException::class.java) { pinnedModel(RuntimeEnvironment.getApplication(), "missing.tflite", abcSha) }
    }

    @Test
    fun aCopyWithAnotherChecksumIsDeletedAndRefused() {
        val dir = Files.createTempDirectory("pins").toFile()
        val good = File(dir, "good").apply { writeBytes(abc) }
        checkFile(good, abcSha)
        assertTrue(good.exists())
        val bad = File(dir, "bad").apply { writeBytes("abd".toByteArray()) }
        assertThrows(IllegalStateException::class.java) { checkFile(bad, abcSha) }
        assertFalse(bad.exists())
        dir.deleteRecursively()
    }

    @Test
    fun theOldModelCopiesAreFreed() {
        val dir = Files.createTempDirectory("old").toFile()
        val keep = File(dir, "auraface_glintr100.onnx").apply { writeText("x") }
        for (name in listOf("MiniFASNetV2.onnx", "MiniFASNetV1SE.onnx", "face_recognition_sface_2021dec.onnx")) File(dir, name).writeText("x")
        forgetOldModels(dir)
        assertEquals(listOf(keep.name), dir.list()!!.toList())
        dir.deleteRecursively()
    }

    @Test
    fun onlyTheShapeTheAppFeedsIsAccepted() {
        checkFasShape("m", intArrayOf(1, 80, 80, 3), true, intArrayOf(1, 3), true)
        // Channels first: the same number of bytes, the wrong order.
        assertThrows(IllegalStateException::class.java) { checkFasShape("m", intArrayOf(1, 3, 80, 80), true, intArrayOf(1, 3), true) }
        assertThrows(IllegalStateException::class.java) { checkFasShape("m", intArrayOf(1, 80, 80, 3), false, intArrayOf(1, 3), true) }
        assertThrows(IllegalStateException::class.java) { checkFasShape("m", intArrayOf(1, 80, 80, 3), true, intArrayOf(1, 2), true) }
        assertThrows(IllegalStateException::class.java) { checkFasShape("m", intArrayOf(1, 80, 80, 3), true, intArrayOf(1, 3), false) }
    }

    @Test
    fun theScoreIsTheChanceOfTheMiddleClass() {
        assertTrue(fasLive(floatArrayOf(0f, 10f, 0f)) > 0.99)
        assertTrue(fasLive(floatArrayOf(10f, 0f, 0f)) < 0.01)
        assertTrue(fasLive(floatArrayOf(0f, 0f, 10f)) < 0.01)
        assertEquals(1.0 / 3, fasLive(floatArrayOf(5f, 5f, 5f)), 1e-12)
    }

    @Test
    fun aWrongCopyIsMadeAgainOnceThenRefused() {
        val dir = Files.createTempDirectory("copy").toFile()
        var opened = 0
        val good = { opened++; abc.inputStream() }
        File(dir, "m").writeBytes("abd".toByteArray()) // the same size, another checksum: made again from the APK
        assertEquals("abc", copyChecked(dir, "m", 3, good, abcSha).readText())
        assertEquals(1, opened)
        assertEquals("abc", copyChecked(dir, "m", 3, good, abcSha).readText()) // a good copy is kept
        assertEquals(1, opened)
        File(dir, "m").delete()
        copyChecked(dir, "m", 3, good, null) // no checksum: the size only, as for files without a pin
        assertEquals(2, opened)
        val bad = { "abd".byteInputStream() } // the APK itself holds another file
        assertThrows(IllegalStateException::class.java) { copyChecked(dir, "x", 3, bad, abcSha) }
        assertFalse(File(dir, "x").exists())
        dir.deleteRecursively()
    }

    @Test
    fun theMathsRefuseWhatTheyCannotUse() {
        assertThrows(IllegalStateException::class.java) { FaceMaths.choleskyInverse(doubleArrayOf(1.0, 2.0, 2.0, 1.0), 2) }
        assertThrows(IllegalStateException::class.java) { FaceMaths.choleskyInverse(doubleArrayOf(Double.NaN, 0.0, 0.0, 1.0), 2) }
        val (value, vector) = FaceMaths.topEigen(DoubleArray(16))
        assertEquals(0.0, value, 0.0)
        assertEquals(1.0, vector.sumOf { it * it }, 1e-12) // a unit vector, so the turn it gives is a real one
        assertEquals(AURA_SIZE, checkAuraSize(FloatArray(AURA_SIZE)).size)
        assertThrows(IllegalStateException::class.java) { checkAuraSize(FloatArray(AURA_SIZE - 1)) }
    }

    /** The flat-picture check fails closed (second review, 1 Dec): no homography, no score, no registration. */
    @Test
    fun theFlatPictureCheckFailsClosed() {
        val line = DoubleArray(POINTS * 2) { if (it % 2 == 0) (it / 2).toDouble() else 2.0 * (it / 2) + 5 } // 468 points on one line
        assertEquals(null, FaceMaths.homography(line, line))
        val (src, dst) = FasSynthetic.homographyCase(0)
        assertTrue(FaceMaths.homography(src, dst) != null)
        assertEquals(null, FaceMaths.homography(src, dst.copyOf().also { it[7] = Double.NaN }))
        // Finite inputs whose homography overflows: four points near a double's largest value, whose sums (the centre,
        // the spread) go beyond its range. What comes out is never a homography that is not a number.
        val four = src.copyOf(8)
        val wide = dst.copyOf(8).let { d -> val top = d.maxOf { abs(it) }; DoubleArray(8) { d[it] / top * 1.7e308 } }
        assertTrue("the inputs are finite", (four + wide).all { it.isFinite() })
        assertEquals(null, FaceMaths.homography(four, wide))
        // 468 finite but huge points take the many-point path (RANSAC): float cannot hold them, so no set of four finds
        // inliers and the result is null, never a homography that is not a number.
        val huge = DoubleArray(src.size) { src[it] * 1e300 }
        val hugeDst = DoubleArray(dst.size) { dst[it] * 1e300 }
        assertTrue("the inputs are finite", (huge + hugeDst).all { it.isFinite() } && huge.size == POINTS * 2)
        assertEquals(null, FaceMaths.homography(huge, hugeDst))
        val uv = FloatArray(POINTS * 2) { line[it].toFloat() }
        val frames = (0 until 6).map { Frame(1, uv = uv, yaw = it * 12.0, iod = 60.0) }
        assertEquals(null, flatScore(frames))
        assertFalse(Rules.live(register = true, failed = false, flat = flatScore(frames), reals = listOf(0.95), stepUp = null, extraBlink = false))
    }
}
