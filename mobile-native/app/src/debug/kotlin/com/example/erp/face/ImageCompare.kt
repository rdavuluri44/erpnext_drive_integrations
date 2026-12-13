package com.example.erp.face

import android.graphics.Bitmap
import org.opencv.android.OpenCVLoader
import org.opencv.android.Utils
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfDouble
import org.opencv.core.MatOfPoint2f
import org.opencv.core.Point
import org.opencv.geometry.Geometry
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.dnn.Dnn
import org.opencv.imgproc.Imgproc
import kotlin.math.abs
import kotlin.math.max

/**
 * Test builds only: each of the face's image steps rewritten in Kotlin (FaceImage) against this phone's own OpenCV,
 * the way the old code called it, on the synthetic pictures of FasSynthetic (the same cases as the computer test).
 * The phone's OpenCV build carries extensions of its own (carotene, KleidiCV) that the PC's does not, so this is
 * where a difference between the two would show.
 */
internal object ImageCompare {
    fun run(): String {
        check(OpenCVLoader.initLocal()) { "OpenCV did not load" }
        return listOf(quality(), warp(), maths(), homography(), brighten()).joinToString("\n")
    }

    private fun bitmap(argb: IntArray, w: Int, h: Int) = Bitmap.createBitmap(argb, w, h, Bitmap.Config.ARGB_8888)

    private fun gap(a: Double, b: Double) = abs(a - b) / max(1.0, abs(b))

    /** quality(): grey bytes, brightness and sharpness. */
    private fun quality(): String {
        var greyDiffer = 0
        var worst = 0.0
        for (i in 0 until 300) {
            val (seed, h) = FasSynthetic.qualityCase(i)
            val argb = FasSynthetic.picture(seed, 160, h)
            val rgba = Mat()
            Utils.bitmapToMat(bitmap(argb, 160, h), rgba)
            val grey = Mat()
            Imgproc.cvtColor(rgba, grey, Imgproc.COLOR_RGBA2GRAY)
            val lap = Mat()
            Imgproc.Laplacian(grey, lap, CvType.CV_64F)
            val mean = MatOfDouble()
            val sd = MatOfDouble()
            Core.meanStdDev(lap, mean, sd)
            val theirs = ByteArray(160 * h).also { grey.get(0, 0, it) }
            if (!theirs.contentEquals(FaceImage.grey(argb))) greyDiffer++
            val (b, s) = FaceImage.quality(argb, 160, h)
            worst = maxOf(worst, gap(b, Core.mean(grey).`val`[0]), gap(s, sd.toArray()[0].let { it * it }))
            listOf(rgba, grey, lap, mean, sd).forEach { it.release() }
        }
        return "Sharpness and brightness, 300 pictures: grey differs in $greyDiffer, largest difference ${"%.3g".format(worst)}"
    }

    /** arcCrop()'s warpAffine and auraEmbed()'s blob, on matrices like the PC test's: whole numbers of 1/2^20. */
    private fun warp(): String {
        var bytesDiffer = 0
        var floatsDiffer = 0
        for (i in 0 until 100) {
            val c = FasSynthetic.case(i) // a frame size and picture of the MiniFASNet cases; its face box gives the turn
            val argb = FasSynthetic.picture(c.seed, c.width, c.height)
            val m = FasSynthetic.lineUp(i)
            val rgba = Mat()
            Utils.bitmapToMat(bitmap(argb, c.width, c.height), rgba)
            val bgr = Mat()
            Imgproc.cvtColor(rgba, bgr, Imgproc.COLOR_RGBA2BGR)
            val mat = Mat(2, 3, CvType.CV_64F).apply { put(0, 0, *m) }
            val out = Mat()
            Imgproc.warpAffine(bgr, out, mat, Size(112.0, 112.0), Imgproc.INTER_LINEAR)
            val theirs = ByteArray(112 * 112 * 3).also { out.get(0, 0, it) }
            val mine = FaceImage.warp(argb, c.width, c.height, m)
            bytesDiffer += mine.indices.count { mine[it] != theirs[it] }
            val blob = Dnn.blobFromImage(out, 1 / 127.5, Size(112.0, 112.0), Scalar(127.5, 127.5, 127.5), true, false)
            val floats = FloatArray(3 * 112 * 112).also { blob.get(intArrayOf(0, 0, 0, 0), it) }
            val ours = FaceImage.auraBlob(theirs)
            floatsDiffer += floats.indices.count { floats[it] != ours[it] }
            listOf(rgba, bgr, mat, out, blob).forEach { it.release() }
        }
        return "Face line-up, 100 frames: $bytesDiffer bytes differ from this phone's warpAffine, $floatsDiffer floats from its blob"
    }

    /** similarity()'s eigen and FaceModel's Cholesky inverse, on the PC test's seeded matrices. */
    private fun maths(): String {
        var worst = 0.0
        for (i in 0 until 300) {
            val ints = List(9) { k -> (FasSynthetic.mix(9_000_000L + i * 9 + k) % 4001 - 2000) / 1024.0 }
            val n4 = quaternionMatrix(Array(3) { r -> DoubleArray(3) { ints[r * 3 + it] } })
            val m = Mat(4, 4, CvType.CV_64F).apply { put(0, 0, *n4) }
            val vals = Mat()
            val vecs = Mat()
            Core.eigen(m, vals, vecs)
            val theirs = DoubleArray(4).also { vecs.get(0, 0, it) }
            val (value, vector) = FaceMaths.topEigen(n4)
            worst = maxOf(worst, gap(value, vals.get(0, 0)[0]), 1 - abs((0..3).sumOf { vector[it] * theirs[it] }))
            listOf(m, vals, vecs).forEach { it.release() }
        }
        for ((i, n) in listOf(1, 2, 3, 4, 10, 50, 120, 153).withIndex()) {
            val b = Array(n) { k -> IntArray(n) { c -> (FasSynthetic.mix(9_500_000L + i * 100_000 + k * n + c) % 17 - 8).toInt() } }
            val a = DoubleArray(n * n) { k -> (0 until n).sumOf { c -> b[k / n][c] * b[k % n][c] }.toDouble() + if (k / n == k % n) n else 0 }
            val m = Mat(n, n, CvType.CV_64F).apply { put(0, 0, *a) }
            val inv = Mat()
            Core.invert(m, inv, Core.DECOMP_CHOLESKY)
            val theirs = DoubleArray(n * n).also { inv.get(0, 0, it) }
            val mine = FaceMaths.choleskyInverse(a, n)
            worst = maxOf(worst, mine.indices.maxOf { gap(mine[it], theirs[it]) })
            listOf(m, inv).forEach { it.release() }
        }
        return "Shape maths (eigen, Cholesky inverse): largest difference from this phone's OpenCV ${"%.3g".format(worst)}"
    }

    /** flatScore()'s homography against this phone's findHomography(RANSAC, 3.0), on the PC test's 400 point sets. */
    private fun homography(): String {
        var worst = 0.0
        var changed = 0
        var missing = 0
        for (i in 0 until 400) {
            val (src, dst) = FasSynthetic.homographyCase(i)
            fun pts(p: DoubleArray) = MatOfPoint2f(*Array(p.size / 2) { Point(p[2 * it], p[2 * it + 1]) })
            val a = pts(src)
            val b = pts(dst)
            val mask = Mat()
            val h = Geometry.findHomography(a, b, 8, 3.0, mask)
            val mine = FaceMaths.homography(src, dst)
            if (h.empty() || mine == null) {
                if (h.empty() != (mine == null)) missing++
            } else {
                val theirs = DoubleArray(9).also { h.get(0, 0, it) }
                val x = medianDistance(src, dst, theirs) / 60
                val y = medianDistance(src, dst, mine) / 60
                worst = maxOf(worst, abs(x - y))
                if ((x >= FLAT_MIN) != (y >= FLAT_MIN)) changed++
            }
            listOf(a, b, mask, h).forEach { it.release() }
        }
        return "Flat-picture check, 400 point sets: largest score difference ${"%.3g".format(worst)}, decisions changed $changed, " +
            "found by one side only $missing"
    }

    /** brighten(): the old OpenCV steps (bitmapToMat, RGBA2RGB, RGB2Lab, CLAHE(2.0, 8 x 8), mean, LUT, Lab2RGB) against
     *  FaceLab, on the PC test's 200 seeded frames. */
    private fun brighten(): String {
        val clahe = Imgproc.createCLAHE(2.0, Size(8.0, 8.0))
        var frames = 0
        var bytes = 0
        for (i in 0 until 200) {
            val (argb, w, h) = FasSynthetic.brightenCase(i)
            val rgba = Mat()
            Utils.bitmapToMat(bitmap(argb, w, h), rgba)
            val rgb = Mat()
            Imgproc.cvtColor(rgba, rgb, Imgproc.COLOR_RGBA2RGB)
            val lab = Mat()
            Imgproc.cvtColor(rgb, lab, Imgproc.COLOR_RGB2Lab)
            val parts = ArrayList<Mat>()
            Core.split(lab, parts)
            clahe.apply(parts[0], parts[0])
            val mean = Core.mean(parts[0]).`val`[0].coerceIn(1.0, 254.0)
            if (mean < 110) {
                val lut = Mat(1, 256, CvType.CV_8U).apply { put(0, 0, FaceLab.gammaLut(mean)) }
                Core.LUT(parts[0], lut, parts[0])
                lut.release()
            }
            Core.merge(parts, lab)
            Imgproc.cvtColor(lab, rgb, Imgproc.COLOR_Lab2RGB)
            val theirs = ByteArray(w * h * 3).also { rgb.get(0, 0, it) }
            val mine = FaceLab.brighten(argb, w, h)
            val differ = (0 until w * h * 3).count { k -> theirs[k] != (mine[k / 3] shr (16 - 8 * (k % 3))).toByte() }
            if (differ > 0) frames++
            bytes += differ
            (parts + listOf(rgba, rgb, lab)).forEach { it.release() }
        }
        return "Dim-light brightening, 200 frames: $frames frames and $bytes bytes differ from this phone's OpenCV"
    }
}
