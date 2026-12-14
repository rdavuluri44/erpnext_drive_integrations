package com.example.erp.face

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.MessageDigest
import kotlin.math.abs
import kotlin.math.max

/**
 * The face's image steps in Kotlin against OpenCV 5.0 itself, on the synthetic pictures of FasSynthetic. OpenCV's
 * answers are in src/test/resources (mobile-native/tools/fas_fixture.py, opencv-python 5.0.0). Each test states the
 * difference it allows.
 */
class FaceImageTest {
    private fun rows(name: String) = javaClass.getResourceAsStream("/$name")!!.bufferedReader().readLines()
        .filter { !it.startsWith("#") }.map { it.split(" ") }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    /** How far apart, relative to the size of the number (never less than 1). */
    private fun gap(a: Double, b: Double) = abs(a - b) / max(1.0, abs(b))

    /** quality(): the grey bytes identical; brightness and sharpness within 1e-9 (relative). */
    @Test
    fun qualityMatchesOpenCv() {
        val cases = rows("quality_opencv.txt")
        assertEquals(300, cases.size)
        var worst = 0.0
        for ((i, h, grey, bright, sharp) in cases) {
            val (seed, height) = FasSynthetic.qualityCase(i.toInt())
            assertEquals("case $i height", h.toInt(), height)
            val argb = FasSynthetic.picture(seed, 160, height)
            assertEquals("case $i grey", grey, sha(FaceImage.grey(argb)))
            val (b, s) = FaceImage.quality(argb, 160, height)
            worst = maxOf(worst, gap(b, bright.toDouble()), gap(s, sharp.toDouble()))
        }
        assertTrue("largest difference $worst", worst < 1e-9)
    }

    /** arcCrop()'s warpAffine and auraEmbed()'s blob: every byte and every float identical. */
    @Test
    fun faceLineUpAndBlobMatchOpenCv() {
        val cases = rows("warp_opencv.txt")
        assertEquals(300, cases.size)
        val wrong = mutableListOf<String>()
        for (p in cases) {
            val i = p[0].toInt()
            val w = p[1].toInt()
            val h = p[2].toInt()
            val (a, b, tx, ty) = p.subList(3, 7).map { it.toLong() / (1 shl 20).toDouble() }
            val face = FaceImage.warp(FasSynthetic.picture(FasSynthetic.r(i, 31), w, h), w, h, doubleArrayOf(a, -b, tx, b, a, ty))
            if (sha(face) != p[7]) wrong += "warp $i"
            val blob = java.nio.ByteBuffer.allocate(3 * 112 * 112 * 4).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            FaceImage.auraBlob(face).forEach { blob.putFloat(it) }
            if (sha(blob.array()) != p[8]) wrong += "blob $i"
        }
        assertEquals("cases that differ from OpenCV", emptyList<String>(), wrong)
    }

    /**
     * eigen (Horn's 4 x 4 in similarity()) and invert(DECOMP_CHOLESKY) (FaceModel), alone and inside fit(fuse()) on six
     * views of 20 made-up faces. Allowed: 1e-9 (relative to the number, never less than 1); the decisions they feed
     * (the self-check's lines: fit error under 0.01 cm, identity numbers under 0.05) must be the same in every case.
     */
    @Test
    fun shapeMathsMatchOpenCv() {
        val all = rows("maths_opencv.txt")
        assertEquals(300, all.count { it[0] == "eigen" })
        assertEquals(8, all.count { it[0] == "invert" })
        var worst = 0.0
        for (p in all.filter { it[0] == "eigen" }) {
            val ints = p.subList(2, 11).map { it.toDouble() / 1024 }
            val (value, vector) = FaceMaths.topEigen(quaternionMatrix(Array(3) { r -> DoubleArray(3) { ints[r * 3 + it] } }))
            val theirs = p.subList(12, 16).map { it.toDouble() }
            val dot = abs((0..3).sumOf { vector[it] * theirs[it] }) // q and -q are the same turn
            worst = maxOf(worst, gap(value, p[11].toDouble()), 1 - dot)
        }
        for (p in all.filter { it[0] == "invert" }) {
            val i = p[1].toInt()
            val n = p[2].toInt()
            val b = Array(n) { k -> IntArray(n) { c -> (FasSynthetic.mix(9_500_000L + i * 100_000 + k * n + c) % 17 - 8).toInt() } }
            val a = DoubleArray(n * n) { k -> (0 until n).sumOf { c -> b[k / n][c] * b[k % n][c] }.toDouble() + if (k / n == k % n) n else 0 }
            val inv = FaceMaths.choleskyInverse(a, n)
            for (r in 0 until n) worst = maxOf(worst, gap((0 until n).sumOf { c -> inv[r * n + c] * (c + 1) }, p[3 + r].toDouble()))
        }
        val model = FasSynthetic.model()
        val fits = all.filter { it[0] == "fit" }
        assertEquals(20, fits.size)
        val decisions = mutableListOf<Boolean>()
        for (p in fits) {
            val (alpha, rms) = model.fit(model.fuse(FasSynthetic.frames(p[1].toInt(), model)))
            val theirs = p.subList(3, 103).map { it.toDouble() }
            worst = maxOf(worst, gap(rms, p[2].toDouble()), alpha.indices.maxOf { gap(alpha[it], theirs[it]) })
            val mine = rms < 0.01 && alpha.maxOf { abs(it) } < 0.05
            assertEquals("case ${p[1]}: the decision", p[2].toDouble() < 0.01 && theirs.maxOf { abs(it) } < 0.05, mine)
            decisions += mine
        }
        assertTrue("both decisions are among the cases", decisions.toSet().size == 2)
        assertTrue("largest difference $worst", worst < 1e-9)
        println("shape maths: largest difference from OpenCV $worst")
    }

    /**
     * flatScore()'s homography against OpenCV's findHomography(RANSAC, 3.0) on 400 seeded point sets (flat pictures and
     * heads, with and without points elsewhere, 25 of them within 0.003 of the 0.02 line). Allowed: 0.0001 on the score
     * (the eye distance's share); the decision at FLAT_MIN must be the same in every case.
     */
    @Test
    fun homographyMatchesOpenCvDecisions() {
        val cases = rows("homography_opencv.txt")
        assertEquals(400, cases.size)
        var worst = 0.0
        val changed = mutableListOf<String>()
        for ((i, theirs) in cases) {
            val (src, dst) = FasSynthetic.homographyCase(i.toInt())
            val m = FaceMaths.homography(src, dst)
            assertTrue("case $i: OpenCV found one, so must this", m != null || theirs == "-")
            if (m == null) continue
            val mine = medianDistance(src, dst, m) / 60
            worst = maxOf(worst, abs(mine - theirs.toDouble()))
            if ((mine >= FLAT_MIN) != (theirs.toDouble() >= FLAT_MIN)) changed += "case $i ($mine, $theirs)"
        }
        println("homography: largest score difference from OpenCV $worst")
        assertEquals("decisions changed", emptyList<String>(), changed)
        assertTrue("largest difference $worst", worst < 1e-4)
    }

    /**
     * brighten(): COLOR_RGB2Lab and COLOR_Lab2RGB on every one of the 2^24 inputs, then CLAHE(2.0, 8 x 8), the mean, the
     * gamma table and the whole brightening on 200 seeded frames of 8 x 8 to 640 x 480, from bright to 1/8 of the light.
     * Allowed difference: none (the mean: exact).
     */
    @Test
    fun brighteningMatchesOpenCv() {
        val all = rows("brighten_opencv.txt")
        val (labSha, rgbSha) = all.single { it[0] == "all" }.drop(1)
        // b76: the 2^24 inputs in slices of 2^18 (both steps work colour by colour, so the hash of the joined slices is
        // the hash of the whole); the whole cube at once held about 270 MB and ran the test JVM out of memory.
        val labHash = MessageDigest.getInstance("SHA-256")
        val rgbHash = MessageDigest.getInstance("SHA-256")
        val slice = 1 shl 18
        for (start in 0 until (1 shl 24) step slice) {
            val cube = IntArray(slice) { start + it }
            labHash.update(FaceLab.rgbToLab(cube))
            val rgb = FaceLab.labToRgb(ByteArray(3 * slice) { k -> (cube[k / 3] shr (16 - 8 * (k % 3))).toByte() })
            rgbHash.update(ByteArray(3 * slice) { k -> (rgb[k / 3] shr (16 - 8 * (k % 3))).toByte() })
        }
        fun hex(d: MessageDigest) = d.digest().joinToString("") { "%02x".format(it) }
        assertEquals("RGB2Lab of every colour", labSha, hex(labHash))
        assertEquals("Lab2RGB of every triple", rgbSha, hex(rgbHash))
        val cases = all.filter { it[0] == "case" }
        assertEquals(200, cases.size)
        val wrong = mutableListOf<String>()
        var withLut = 0
        for (p in cases) {
            val (argb, w, h) = FasSynthetic.brightenCase(p[1].toInt())
            val labs = FaceLab.rgbToLab(argb)
            if (sha(labs) != p[2]) wrong += "lab ${p[1]}"
            val light = FaceLab.clahe(ByteArray(w * h) { labs[3 * it] }, w, h)
            if (sha(light) != p[3]) wrong += "clahe ${p[1]}"
            val mean = (light.sumOf { (it.toInt() and 0xff).toLong() } * (1.0 / light.size)).coerceIn(1.0, 254.0)
            if (mean != p[4].toDouble()) wrong += "mean ${p[1]}"
            if (p[5] != "-") { withLut++; if (sha(FaceLab.gammaLut(mean)) != p[5]) wrong += "lut ${p[1]}" }
            val out = FaceLab.brighten(argb, w, h)
            if (sha(ByteArray(out.size * 3) { k -> (out[k / 3] shr (16 - 8 * (k % 3))).toByte() }) != p[6]) wrong += "rgb ${p[1]}"
        }
        assertEquals("steps that differ from OpenCV", emptyList<String>(), wrong)
        assertTrue("the gamma table is used in some cases and not in others: $withLut", withLut in 1..199)
    }
}
