// ---------------------------------------------------------------------------------------------------------------
// FaceMaths.homography and its helpers (findHomography with RANSAC). The rest of this file is not ported code.
// Ported from OpenCV 5.0.0 (the opencv/opencv repository, tag 5.0.0; Apache License 2.0, with BSD-3-Clause
// portions), files: modules/geometry/src/fundam.cpp, modules/geometry/src/ptsetreg.cpp, modules/geometry/src/precomp.hpp.
// Changed by unformat.in, 1 December 2026: translated from C++ to Kotlin, reduced to the cases this app uses;
// the results are checked against OpenCV 5.0.0 itself (FaceImageTest). Each file's copyright lines, conditions
// and disclaimer follow word for word; only the lines that carry a web address are left out here. The full
// notices, with their addresses, are in mobile-native/THIRD-PARTY-NOTICES.md.
// ---------------------------------------------------------------------------------------------------------------
//
// ===== modules/geometry/src/fundam.cpp =====
//
// /*M///////////////////////////////////////////////////////////////////////////////////////
// //
// //  IMPORTANT: READ BEFORE DOWNLOADING, COPYING, INSTALLING OR USING.
// //
// //  By downloading, copying, installing or using the software you agree to this license.
// //  If you do not agree to this license, do not download, install,
// //  copy or use the software.
// //
// //
// //                          License Agreement
// //                For Open Source Computer Vision Library
// //
// // Copyright (C) 2000, Intel Corporation, all rights reserved.
// // Copyright (C) 2013, OpenCV Foundation, all rights reserved.
// // Third party copyrights are property of their respective owners.
// //
// // Redistribution and use in source and binary forms, with or without modification,
// // are permitted provided that the following conditions are met:
// //
// //   * Redistribution's of source code must retain the above copyright notice,
// //     this list of conditions and the following disclaimer.
// //
// //   * Redistribution's in binary form must reproduce the above copyright notice,
// //     this list of conditions and the following disclaimer in the documentation
// //     and/or other materials provided with the distribution.
// //
// //   * The name of the copyright holders may not be used to endorse or promote products
// //     derived from this software without specific prior written permission.
// //
// // This software is provided by the copyright holders and contributors "as is" and
// // any express or implied warranties, including, but not limited to, the implied
// // warranties of merchantability and fitness for a particular purpose are disclaimed.
// // In no event shall the Intel Corporation or contributors be liable for any direct,
// // indirect, incidental, special, exemplary, or consequential damages
// // (including, but not limited to, procurement of substitute goods or services;
// // loss of use, data, or profits; or business interruption) however caused
// // and on any theory of liability, whether in contract, strict liability,
// // or tort (including negligence or otherwise) arising in any way out of
// // the use of this software, even if advised of the possibility of such damage.
// //
// //M*/
//
// ===== modules/geometry/src/ptsetreg.cpp =====
//
// /*M///////////////////////////////////////////////////////////////////////////////////////
// //
// //  IMPORTANT: READ BEFORE DOWNLOADING, COPYING, INSTALLING OR USING.
// //
// //  By downloading, copying, installing or using the software you agree to this license.
// //  If you do not agree to this license, do not download, install,
// //  copy or use the software.
// //
// //
// //                          License Agreement
// //                For Open Source Computer Vision Library
// //
// // Copyright (C) 2000-2008, Intel Corporation, all rights reserved.
// // Copyright (C) 2009, Willow Garage Inc., all rights reserved.
// // Copyright (C) 2013, OpenCV Foundation, all rights reserved.
// // Third party copyrights are property of their respective owners.
// //
// // Redistribution and use in source and binary forms, with or without modification,
// // are permitted provided that the following conditions are met:
// //
// //   * Redistribution's of source code must retain the above copyright notice,
// //     this list of conditions and the following disclaimer.
// //
// //   * Redistribution's in binary form must reproduce the above copyright notice,
// //     this list of conditions and the following disclaimer in the documentation
// //     and/or other materials provided with the distribution.
// //
// //   * The name of the copyright holders may not be used to endorse or promote products
// //     derived from this software without specific prior written permission.
// //
// // This software is provided by the copyright holders and contributors "as is" and
// // any express or implied warranties, including, but not limited to, the implied
// // warranties of merchantability and fitness for a particular purpose are disclaimed.
// // In no event shall the Intel Corporation or contributors be liable for any direct,
// // indirect, incidental, special, exemplary, or consequential damages
// // (including, but not limited to, procurement of substitute goods or services;
// // loss of use, data, or profits; or business interruption) however caused
// // and on any theory of liability, whether in contract, strict liability,
// // or tort (including negligence or otherwise) arising in any way out of
// // the use of this software, even if advised of the possibility of such damage.
// //
// //M*/
//
// ===== modules/geometry/src/precomp.hpp =====
//
// /*M///////////////////////////////////////////////////////////////////////////////////////
// //
// //  IMPORTANT: READ BEFORE DOWNLOADING, COPYING, INSTALLING OR USING.
// //
// //  By downloading, copying, installing or using the software you agree to this license.
// //  If you do not agree to this license, do not download, install,
// //  copy or use the software.
// //
// //
// //                          License Agreement
// //                For Open Source Computer Vision Library
// //
// // Copyright (C) 2000-2008, Intel Corporation, all rights reserved.
// // Copyright (C) 2009, Willow Garage Inc., all rights reserved.
// // Third party copyrights are property of their respective owners.
// //
// // Redistribution and use in source and binary forms, with or without modification,
// // are permitted provided that the following conditions are met:
// //
// //   * Redistribution's of source code must retain the above copyright notice,
// //     this list of conditions and the following disclaimer.
// //
// //   * Redistribution's in binary form must reproduce the above copyright notice,
// //     this list of conditions and the following disclaimer in the documentation
// //     and/or other materials provided with the distribution.
// //
// //   * The name of the copyright holders may not be used to endorse or promote products
// //     derived from this software without specific prior written permission.
// //
// // This software is provided by the copyright holders and contributors "as is" and
// // any express or implied warranties, including, but not limited to, the implied
// // warranties of merchantability and fitness for a particular purpose are disclaimed.
// // In no event shall the Intel Corporation or contributors be liable for any direct,
// // indirect, incidental, special, exemplary, or consequential damages
// // (including, but not limited to, procurement of substitute goods or services;
// // loss of use, data, or profits; or business interruption) however caused
// // and on any theory of liability, whether in contract, strict liability,
// // or tort (including negligence or otherwise) arising in any way out of
// // the use of this software, even if advised of the possibility of such damage.
// //
// //M*/
// ---------------------------------------------------------------------------------------------------------------
package com.example.erp.face

import kotlin.math.abs
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sqrt

/**
 * The face's image steps rewritten without OpenCV (MD, 1 Dec 2026: "1 a"), each proven against OpenCV 5.0 itself on
 * synthetic pictures (FaceImageTest; mobile-native/tools/fas_fixture.py) before the app uses it. Pixels are ARGB, as
 * Bitmap.getPixels gives them; camera frames are opaque.
 */
internal object FaceImage {
    /** OpenCV's COLOR_RGBA2GRAY for 8 bits: 0.299 R + 0.587 G + 0.114 B in 1/32768, rounded (exact). */
    fun grey(argb: IntArray): ByteArray = ByteArray(argb.size) { i ->
        val c = argb[i]
        (((c shr 16 and 0xff) * 9798 + (c shr 8 and 0xff) * 19235 + (c and 0xff) * 3735 + (1 shl 14)) shr 15).toByte()
    }

    /**
     * Trial.kt's quality numbers: the mean grey (brightness) and the variance of the grey picture's Laplacian
     * (sharpness): OpenCV's `Laplacian(CV_64F)` with its 3 x 3 kernel and reflect-101 border, then `meanStdDev`, squared.
     * The sums are whole numbers, so they are exact; OpenCV's own arithmetic differs by about 1e-15.
     */
    fun quality(argb: IntArray, w: Int, h: Int): Pair<Double, Double> {
        val g = grey(argb)
        fun at(x: Int, y: Int) = g[reflect(y, h) * w + reflect(x, w)].toInt() and 0xff
        var sum = 0L
        var squares = 0L
        var greys = 0L
        for (y in 0 until h) for (x in 0 until w) {
            val c = at(x, y)
            val v = (at(x - 1, y) + at(x + 1, y) + at(x, y - 1) + at(x, y + 1) - 4 * c).toLong()
            sum += v
            squares += v * v
            greys += c
        }
        val n = (w * h).toDouble()
        val mean = sum / n
        val sd = sqrt(max(squares / n - mean * mean, 0.0))
        return greys / n to sd * sd
    }

    /**
     * OpenCV 5.0's `warpAffine(INTER_LINEAR)` with a constant border of 0, from ARGB pixels to [side] x [side] B, G, R
     * bytes; [m] is the 2 x 3 matrix from the picture to the result, row by row. As OpenCV: the matrix is inverted in
     * double and then used in float; each source position is (m0 x + (m1 y + m2)) with a fused multiply-add, as its
     * vector code does; the two linear steps are fused multiply-adds as well; a neighbour outside the picture is 0; the
     * value is rounded to the nearest, halves to even.
     */
    fun warp(argb: IntArray, w: Int, h: Int, m: DoubleArray, side: Int = 112): ByteArray {
        var d = m[0] * m[4] - m[1] * m[3]
        d = if (d != 0.0) 1.0 / d else 0.0
        val i0 = m[4] * d
        val i4 = m[0] * d
        val i1 = -m[1] * d
        val i3 = -m[3] * d
        val m0 = i0.toFloat()
        val m1 = i1.toFloat()
        val m2 = (-i0 * m[2] - i1 * m[5]).toFloat()
        val m3 = i3.toFloat()
        val m4 = i4.toFloat()
        val m5 = (-i3 * m[2] - i4 * m[5]).toFloat()
        val out = ByteArray(side * side * 3)
        fun px(x: Int, y: Int, c: Int) = if (x < 0 || y < 0 || x >= w || y >= h) 0f else (argb[y * w + x] shr (8 * c) and 0xff).toFloat()
        for (y in 0 until side) {
            val bx = m1 * y + m2
            val by = m4 * y + m5
            for (x in 0 until side) {
                val sx = fma(m0, x.toFloat(), bx)
                val sy = fma(m3, x.toFloat(), by)
                val ix = floor(sx).toInt()
                val iy = floor(sy).toInt()
                val a = sx - ix
                val b = sy - iy
                for (c in 0..2) {
                    val p00 = px(ix, iy, c)
                    val p10 = px(ix, iy + 1, c)
                    val top = fma(a, px(ix + 1, iy, c) - p00, p00)
                    val bottom = fma(a, px(ix + 1, iy + 1, c) - p10, p10)
                    out[(y * side + x) * 3 + c] = Math.rint(fma(b, bottom - top, top).toDouble()).toInt().coerceIn(0, 255).toByte()
                }
            }
        }
        return out
    }

    /** AuraFace's input from 112 x 112 B, G, R bytes, as OpenCV's `blobFromImage(1 / 127.5, mean 127.5, swapRB)`:
     *  the R, G and B planes (NCHW) of (x - 127.5) * (float) (1 / 127.5), in float. */
    fun auraBlob(bgr: ByteArray, side: Int = 112): FloatArray {
        val n = side * side
        val scale = (1 / 127.5).toFloat()
        return FloatArray(3 * n) { k -> ((bgr[(k % n) * 3 + 2 - k / n].toInt() and 0xff) - 127.5f) * scale }
    }

    /** a * b + c as OpenCV's fused multiply-add: the product of two floats is exact in a double, but the sum is rounded
     *  twice (to a double, then to a float), which can differ from one fused rounding; on the PC's 300 frames (FaceImageTest)
     *  it never did. Android's Math.fma needs API 33. */
    private fun fma(a: Float, b: Float, c: Float) = (a.toDouble() * b + c).toFloat()

    /** OpenCV's BORDER_REFLECT_101 (gfedcb|abcdefgh|gfedcba); a row or column of one pixel repeats it. */
    private fun reflect(i: Int, n: Int) = when {
        n == 1 -> 0
        i < 0 -> -i
        i >= n -> 2 * n - 2 - i
        else -> i
    }
}

/**
 * The two pieces of linear algebra the face shape used from OpenCV (MD, 1 Dec 2026: "1 a"), checked against OpenCV 5.0's
 * `eigen` and `invert(DECOMP_CHOLESKY)` within 1e-9 (FaceImageTest; about 1e-15 measured).
 */
internal object FaceMaths {
    /** The unit eigenvector of the largest eigenvalue of a symmetric 4 x 4 matrix (row by row), and that eigenvalue. The
     *  sign is free: q and -q are the same rotation. */
    fun topEigen(m: DoubleArray): Pair<Double, DoubleArray> {
        val (values, vectors) = eigen(m, 4)
        val top = values.indices.maxBy { values[it] }
        return values[top] to vectors[top]
    }

    /** The eigenvalues and unit eigenvectors (one array each) of a symmetric n x n matrix (row by row), by cyclic Jacobi
     *  rotations, as OpenCV's eigen for a symmetric matrix; in no particular order. */
    fun eigen(m: DoubleArray, n: Int): Pair<DoubleArray, Array<DoubleArray>> {
        val a = Array(n) { r -> DoubleArray(n) { m[r * n + it] } }
        val v = Array(n) { r -> DoubleArray(n) { if (it == r) 1.0 else 0.0 } }
        for (sweep in 0 until 50) { // converges in a few sweeps
            var off = 0.0
            var all = 0.0
            for (p in 0 until n) for (q in 0 until n) if (p < q) off += a[p][q] * a[p][q] else if (p == q) all += a[p][p] * a[p][p]
            if (off <= 1e-34 * (all + off)) break
            for (p in 0 until n) for (q in p + 1 until n) {
                if (a[p][q] == 0.0) continue
                val theta = (a[q][q] - a[p][p]) / (2 * a[p][q])
                val t = (if (theta >= 0) 1.0 else -1.0) / (abs(theta) + sqrt(theta * theta + 1))
                val c = 1 / sqrt(t * t + 1)
                val s = t * c
                for (k in 0 until n) { // columns p and q, then rows p and q
                    val kp = a[k][p]
                    val kq = a[k][q]
                    a[k][p] = c * kp - s * kq
                    a[k][q] = s * kp + c * kq
                }
                for (k in 0 until n) {
                    val pk = a[p][k]
                    val qk = a[q][k]
                    a[p][k] = c * pk - s * qk
                    a[q][k] = s * pk + c * qk
                }
                for (k in 0 until n) {
                    val kp = v[k][p]
                    val kq = v[k][q]
                    v[k][p] = c * kp - s * kq
                    v[k][q] = s * kp + c * kq
                }
            }
        }
        return DoubleArray(n) { a[it][it] } to Array(n) { c -> DoubleArray(n) { v[it][c] } }
    }

    /** The inverse of a symmetric positive definite n x n matrix (row by row) through its Cholesky factor, as OpenCV's
     *  invert(DECOMP_CHOLESKY). A matrix that is not positive definite throws (OpenCV gave zeros and false). */
    fun choleskyInverse(m: DoubleArray, n: Int): DoubleArray {
        val l = DoubleArray(n * n)
        for (j in 0 until n) {
            var d = m[j * n + j]
            for (k in 0 until j) d -= l[j * n + k] * l[j * n + k]
            check(d > 0) { "the matrix is not positive definite" }
            val ljj = sqrt(d)
            l[j * n + j] = ljj
            for (i in j + 1 until n) {
                var s = m[i * n + j]
                for (k in 0 until j) s -= l[i * n + k] * l[j * n + k]
                l[i * n + j] = s / ljj
            }
        }
        val li = DoubleArray(n * n) // the inverse of L, lower triangular
        for (j in 0 until n) {
            li[j * n + j] = 1 / l[j * n + j]
            for (i in j + 1 until n) {
                var s = 0.0
                for (k in j until i) s -= l[i * n + k] * li[k * n + j]
                li[i * n + j] = s / l[i * n + i]
            }
        }
        val inv = DoubleArray(n * n) // (L^-1)^T L^-1
        for (i in 0 until n) for (j in 0..i) {
            var s = 0.0
            for (k in i until n) s += li[k * n + i] * li[k * n + j]
            inv[i * n + j] = s
            inv[j * n + i] = s
        }
        return inv
    }

    /**
     * OpenCV 5.0's findHomography(RANSAC, 3.0) (maxIters 2000, confidence 0.995), ported from its source: the same
     * random draws (cv::RNG seeded with all ones), the same check of each set of four, the same normalised DLT through
     * the smallest eigenvector, inliers by the squared error in float (<= 9), the same update of the number of tries,
     * then the DLT again on the inliers. OpenCV then refines with up to 10 Levenberg-Marquardt steps; here damped
     * Gauss-Newton on the same squared distances runs to convergence (the one part not ported line by line). The
     * homography row by row with h33 = 1, or null where OpenCV gives an empty matrix. [src] and [dst] are x, y pairs of
     * float values (as MatOfPoint2f holds them).
     */
    fun homography(src: DoubleArray, dst: DoubleArray, threshold: Double = 3.0): DoubleArray? {
        val n = src.size / 2
        // Fail closed (second review, 1 Dec): a point that is not a number gives no homography, so no flat-picture score.
        if (n < 4 || src.any { !it.isFinite() } || dst.any { !it.isFinite() }) return null
        val all = IntArray(n) { it }
        if (n == 4) return kernel(src, dst, all)?.takeIf { h -> h.all { it.isFinite() } }
        var state = -1L // cv::RNG((uint64)-1)
        fun uniform(b: Int): Int {
            state = (state and 0xFFFFFFFFL) * 4164903690L + (state ushr 32)
            return ((state and 0xFFFFFFFFL) % b).toInt()
        }
        var niters = 2000
        var maxGood = 0
        var best: DoubleArray? = null
        val pick = IntArray(4)
        var iter = 0
        while (iter < niters) {
            var found = false
            for (attempt in 0 until 10_000) {
                for (k in 0..3) {
                    var p = uniform(n)
                    while ((0 until k).any { pick[it] == p }) p = uniform(n)
                    pick[k] = p
                }
                if (subsetOk(src, dst, pick)) { found = true; break }
            }
            if (!found) { if (iter == 0) return null; break }
            iter++
            val model = kernel(src, dst, pick) ?: continue
            val good = inliers(model, src, dst, threshold).size
            if (good > max(maxGood, 3)) {
                best = model
                maxGood = good
                niters = updateTries(0.995, (n - good).toDouble() / n, niters)
            }
        }
        val model = best ?: return null
        val chosen = inliers(model, src, dst, threshold)
        val again = kernel(src, dst, chosen.toIntArray()) ?: model
        val refined = refine(again, src, dst, chosen)
        val h = if (abs(refined[8]) > 1.1920929e-7) DoubleArray(9) { refined[it] / refined[8] } else refined
        // A defensive guard with no test: no finite input found reaches it with a number that is not finite. The inlier
        // test runs in float, so a model is found only for points a float can hold, and the double arithmetic after it
        // cannot overflow on those; refine() only takes steps that lower a finite cost. (FacePinsTest proves the
        // four-point guard above and the many-point path's null for huge points.)
        return h.takeIf { m -> m.all { it.isFinite() } }
    }

    /** cv::RANSACUpdateNumIters. */
    private fun updateTries(p: Double, ep: Double, maxIters: Int): Int {
        val num = ln(max(1 - p, java.lang.Double.MIN_NORMAL))
        val d = 1 - (1 - ep.coerceIn(0.0, 1.0)).pow(4)
        if (d < java.lang.Double.MIN_NORMAL) return 0
        val denom = ln(d)
        return if (denom >= 0 || -num >= maxIters * -denom) maxIters else Math.rint(num / denom).toInt()
    }

    /** The points whose squared distance (in float, as OpenCV's computeError) is at most threshold squared. */
    private fun inliers(h: DoubleArray, src: DoubleArray, dst: DoubleArray, threshold: Double): List<Int> {
        val f = FloatArray(9) { h[it].toFloat() }
        val t = (threshold * threshold).toFloat()
        return (0 until src.size / 2).filter { i ->
            val x = src[2 * i].toFloat()
            val y = src[2 * i + 1].toFloat()
            val ww = 1f / (f[6] * x + f[7] * y + f[8])
            val dx = (f[0] * x + f[1] * y + f[2]) * ww - dst[2 * i].toFloat()
            val dy = (f[3] * x + f[4] * y + f[5]) * ww - dst[2 * i + 1].toFloat()
            dx * dx + dy * dy <= t
        }
    }

    /** HomographyEstimatorCallback::checkSubset: no three of the four on a line, and the same turn of every three. */
    private fun subsetOk(src: DoubleArray, dst: DoubleArray, pick: IntArray): Boolean {
        fun collinear(p: DoubleArray): Boolean {
            val i = pick[3]
            for (j in 0 until 3) {
                val dx1 = (p[2 * pick[j]].toFloat() - p[2 * i].toFloat()).toDouble()
                val dy1 = (p[2 * pick[j] + 1].toFloat() - p[2 * i + 1].toFloat()).toDouble()
                for (k in 0 until j) {
                    val dx2 = (p[2 * pick[k]].toFloat() - p[2 * i].toFloat()).toDouble()
                    val dy2 = (p[2 * pick[k] + 1].toFloat() - p[2 * i + 1].toFloat()).toDouble()
                    if (abs(dx2 * dy1 - dy2 * dx1) <= 1.1920929e-7 * (abs(dx1) + abs(dy1) + abs(dx2) + abs(dy2))) return true
                }
            }
            return false
        }
        if (collinear(src) || collinear(dst)) return false
        fun det(p: DoubleArray, a: Int, b: Int, c: Int): Double {
            val (x0, y0) = p[2 * a] to p[2 * a + 1]
            val (x1, y1) = p[2 * b] to p[2 * b + 1]
            val (x2, y2) = p[2 * c] to p[2 * c + 1]
            return x0 * (y1 - y2) - y0 * (x1 - x2) + (x1 * y2 - x2 * y1)
        }
        var negative = 0
        for (t in listOf(intArrayOf(0, 1, 2), intArrayOf(1, 2, 3), intArrayOf(0, 2, 3), intArrayOf(0, 1, 3))) {
            val (a, b, c) = t.map { pick[it] }
            if (det(src, a, b, c) * det(dst, a, b, c) < 0) negative++
        }
        return negative == 0 || negative == 4
    }

    /** HomographyEstimatorCallback::runKernel: the normalised DLT through the points [use], or null (degenerate). */
    private fun kernel(src: DoubleArray, dst: DoubleArray, use: IntArray): DoubleArray? {
        val count = use.size
        var cmx = 0.0; var cmy = 0.0; var cMx = 0.0; var cMy = 0.0
        for (i in use) { cmx += dst[2 * i]; cmy += dst[2 * i + 1]; cMx += src[2 * i]; cMy += src[2 * i + 1] }
        cmx /= count; cmy /= count; cMx /= count; cMy /= count
        var smx = 0.0; var smy = 0.0; var sMx = 0.0; var sMy = 0.0
        for (i in use) {
            smx += abs(dst[2 * i] - cmx); smy += abs(dst[2 * i + 1] - cmy)
            sMx += abs(src[2 * i] - cMx); sMy += abs(src[2 * i + 1] - cMy)
        }
        val eps = Math.ulp(1.0)
        if (abs(smx) < eps || abs(smy) < eps || abs(sMx) < eps || abs(sMy) < eps) return null
        smx = count / smx; smy = count / smy; sMx = count / sMx; sMy = count / sMy
        val ltl = DoubleArray(81)
        for (i in use) {
            val x = (dst[2 * i] - cmx) * smx
            val y = (dst[2 * i + 1] - cmy) * smy
            val bx = (src[2 * i] - cMx) * sMx
            val by = (src[2 * i + 1] - cMy) * sMy
            val lx = doubleArrayOf(bx, by, 1.0, 0.0, 0.0, 0.0, -x * bx, -x * by, -x)
            val ly = doubleArrayOf(0.0, 0.0, 0.0, bx, by, 1.0, -y * bx, -y * by, -y)
            for (j in 0 until 9) for (k in j until 9) ltl[j * 9 + k] += lx[j] * lx[k] + ly[j] * ly[k]
        }
        for (j in 0 until 9) for (k in 0 until j) ltl[j * 9 + k] = ltl[k * 9 + j]
        val (values, vectors) = eigen(ltl, 9)
        val h0 = vectors[values.indices.minBy { values[it] }]
        val inv = doubleArrayOf(1 / smx, 0.0, cmx, 0.0, 1 / smy, cmy, 0.0, 0.0, 1.0)
        val norm = doubleArrayOf(sMx, 0.0, -cMx * sMx, 0.0, sMy, -cMy * sMy, 0.0, 0.0, 1.0)
        val h = times(times(inv, h0), norm)
        val scale = if (abs(h[8]) > 1.1920929e-7) 1 / h[8] else 1.0
        return DoubleArray(9) { h[it] * scale }
    }

    private fun times(a: DoubleArray, b: DoubleArray) = DoubleArray(9) { k -> (0..2).sumOf { a[k / 3 * 3 + it] * b[it * 3 + k % 3] } }

    private fun distance2(h: DoubleArray, src: DoubleArray, dst: DoubleArray, i: Int): Double {
        val x = src[2 * i]
        val y = src[2 * i + 1]
        val z = h[6] * x + h[7] * y + h[8]
        val dx = (h[0] * x + h[1] * y + h[2]) / z - dst[2 * i]
        val dy = (h[3] * x + h[4] * y + h[5]) / z - dst[2 * i + 1]
        return dx * dx + dy * dy
    }

    /** Gaussian elimination with partial pivoting of an n x (n + 1) system; null when (nearly) singular. */
    private fun solve(a: Array<DoubleArray>): DoubleArray? {
        val n = a.size
        val scale = a.maxOf { r -> r.maxOf { abs(it) } }.coerceAtLeast(1e-300)
        for (c in 0 until n) {
            val p = (c until n).maxBy { abs(a[it][c]) }
            if (abs(a[p][c]) < 1e-12 * scale) return null
            val tmp = a[p]; a[p] = a[c]; a[c] = tmp
            for (r in c + 1 until n) {
                val f = a[r][c] / a[c][c]
                if (f != 0.0) for (k in c..n) a[r][k] -= f * a[c][k]
            }
        }
        val x = DoubleArray(n)
        for (r in n - 1 downTo 0) {
            var s = a[r][n]
            for (k in r + 1 until n) s -= a[r][k] * x[k]
            x[r] = s / a[r][r]
        }
        return x
    }

    /** Damped Gauss-Newton on the 8 numbers (h33 = 1): the squared distances of the [inliers], never made worse. */
    private fun refine(start: DoubleArray, src: DoubleArray, dst: DoubleArray, inliers: List<Int>): DoubleArray {
        if (inliers.size < 5) return start
        var h = start.map { it / start[8] }.toDoubleArray()
        fun cost(m: DoubleArray) = inliers.sumOf { distance2(m, src, dst, it) }
        var current = cost(h)
        var lambda = 1e-3
        repeat(30) {
            val jtj = Array(8) { DoubleArray(9) }
            for (i in inliers) {
                val x = src[2 * i]
                val y = src[2 * i + 1]
                val z = h[6] * x + h[7] * y + 1
                val px = (h[0] * x + h[1] * y + h[2]) / z
                val py = (h[3] * x + h[4] * y + h[5]) / z
                val rows = arrayOf(
                    doubleArrayOf(x / z, y / z, 1 / z, 0.0, 0.0, 0.0, -px * x / z, -px * y / z) to px - dst[2 * i],
                    doubleArrayOf(0.0, 0.0, 0.0, x / z, y / z, 1 / z, -py * x / z, -py * y / z) to py - dst[2 * i + 1],
                )
                for ((j, r) in rows) for (p in 0..7) {
                    for (q in 0..7) jtj[p][q] += j[p] * j[q]
                    jtj[p][8] -= j[p] * r
                }
            }
            val damped = Array(8) { p -> DoubleArray(9) { q -> jtj[p][q] + if (p == q) lambda * jtj[p][p] else 0.0 } }
            val step = solve(damped)
            val next = if (step == null) null else DoubleArray(9) { if (it < 8) h[it] + step[it] else 1.0 }
            val c = next?.let(::cost) ?: Double.MAX_VALUE
            if (next != null && c < current) {
                val done = current - c <= 1e-12 * current
                h = next; current = c; lambda = (lambda / 10).coerceAtLeast(1e-12)
                if (done) return h
            } else {
                lambda *= 10
                if (lambda > 1e8) return h
            }
        }
        return h
    }
}
