package com.example.erp.face

import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

/**
 * MiniFASNet's input made without OpenCV (MD, 1 Dec 2026: "1 a"): the face box widened by the model's scale, cut out,
 * made 80 x 80 and given as B, G, R values 0..255, exactly as Trial.kt did it with OpenCV 5.0 (`Mat(bgr, Rect)`,
 * `Imgproc.resize` INTER_LINEAR, `blobFromImage` with scale 1, no mean, no swap). Bit for bit the same bytes as OpenCV on
 * the PC (FasInputTest: 825 synthetic cases); on the phone the test build compares it with the phone's own OpenCV.
 */
internal object FasInput {
    const val SIDE = 80
    private const val ONE = 2048 // OpenCV's INTER_RESIZE_COEF_SCALE

    /** Trial.kt's crop: x1, y1, x2, y2 (inclusive), or null when nothing is left after clamping to the picture. */
    fun cropBox(sw: Int, sh: Int, box: FloatArray, scale: Double): IntArray? {
        val x = box[0].toDouble()
        val y = box[1].toDouble()
        val w = box[2].toDouble().coerceAtLeast(1.0)
        val h = box[3].toDouble().coerceAtLeast(1.0)
        val s = min(min((sh - 1) / h, (sw - 1) / w), scale)
        val cx = x + w / 2
        val cy = y + h / 2
        val x1 = max(0, (cx - w * s / 2).toInt())
        val y1 = max(0, (cy - h * s / 2).toInt())
        val x2 = min(sw - 1, (cx + w * s / 2).toInt())
        val y2 = min(sh - 1, (cy + h * s / 2).toInt())
        return if (x2 <= x1 || y2 <= y1) null else intArrayOf(x1, y1, x2, y2)
    }

    /** The 80 x 80 B, G, R bytes (row by row) for MiniFASNet from ARGB pixels (Bitmap.getPixels), or null (no crop). */
    fun bgr(argb: IntArray, width: Int, height: Int, box: FloatArray, scale: Double): ByteArray? {
        val r = cropBox(width, height, box, scale) ?: return null
        return resize(crop(argb, width, r), r[2] - r[0] + 1, r[3] - r[1] + 1)
    }

    /** The pixels x1..x2, y1..y2 (inclusive) of ARGB pixels as B, G, R bytes, row by row (OpenCV's `Mat(bgr, Rect)`). */
    fun crop(argb: IntArray, width: Int, r: IntArray): ByteArray {
        val (x1, y1, x2, y2) = r
        val w = x2 - x1 + 1
        val out = ByteArray(w * (y2 - y1 + 1) * 3)
        for (y in y1..y2) for (x in x1..x2) {
            val c = argb[y * width + x]
            val o = ((y - y1) * w + x - x1) * 3
            out[o] = c.toByte() // blue
            out[o + 1] = (c shr 8).toByte()
            out[o + 2] = (c shr 16).toByte()
        }
        return out
    }

    /**
     * OpenCV 5.0's `resize(INTER_LINEAR)` of 8-bit, 3-channel rows to 80 x 80, its generic path: pixel centres
     * matched, weights in 1/2048 (float, rounded to even), the horizontal pass in whole numbers, the vertical pass as its
     * 128-bit vector code rounds ((a >> 4) * w >> 16 for each row, then + 2 >> 2), columns clamped with weight 0 at the
     * edges, rows only clamped (their weights stay). Exactly half the size in both directions is OpenCV's 2 x 2 average.
     */
    fun resize(src: ByteArray, w: Int, h: Int): ByteArray {
        val d = SIDE
        val out = ByteArray(d * d * 3)
        val scaleX = 1.0 / (d.toDouble() / w)
        val scaleY = 1.0 / (d.toDouble() / h)
        fun px(x: Int, y: Int, c: Int) = src[(y * w + x) * 3 + c].toInt() and 0xff
        if (scaleX == 2.0 && scaleY == 2.0) { // OpenCV: "INTER_AREA (fast) is equal to INTER_LINEAR" here
            for (y in 0 until d) for (x in 0 until d) for (c in 0..2) {
                val sum = px(2 * x, 2 * y, c) + px(2 * x + 1, 2 * y, c) + px(2 * x, 2 * y + 1, c) + px(2 * x + 1, 2 * y + 1, c)
                out[(y * d + x) * 3 + c] = ((sum + 2) shr 2).toByte()
            }
            return out
        }
        val xs = IntArray(d)
        val xa = IntArray(d)
        val xb = IntArray(d)
        for (i in 0 until d) {
            var f = ((i + 0.5) * scaleX - 0.5).toFloat()
            var s = floor(f).toInt()
            f -= s
            if (s < 0) { f = 0f; s = 0 }
            if (s >= w - 1) { f = 0f; s = w - 1 }
            xs[i] = s; xa[i] = weight(1f - f); xb[i] = weight(f)
        }
        // The horizontal pass only for the rows the output reads (at most 160 of a tall crop).
        val made = arrayOfNulls<IntArray>(h)
        fun row(y: Int) = made[y] ?: IntArray(d * 3) { k ->
            val i = k / 3
            val c = k % 3
            val s = xs[i]
            px(s, y, c) * xa[i] + (if (xb[i] != 0) px(s + 1, y, c) * xb[i] else 0)
        }.also { made[y] = it }
        for (i in 0 until d) {
            var f = ((i + 0.5) * scaleY - 0.5).toFloat()
            val s = floor(f).toInt()
            f -= s
            val b0 = weight(1f - f)
            val b1 = weight(f)
            val r0 = row(s.coerceIn(0, h - 1))
            val r1 = row((s + 1).coerceIn(0, h - 1))
            for (k in 0 until d * 3) {
                val v = (((r0[k] shr 4) * b0) shr 16) + (((r1[k] shr 4) * b1) shr 16)
                out[i * d * 3 + k] = ((v + 2) shr 2).coerceIn(0, 255).toByte()
            }
        }
        return out
    }

    /** saturate_cast<short>(f * 2048): rounded to the nearest, halves to even. */
    private fun weight(f: Float) = Math.rint((f * ONE).toDouble()).toInt()
}
