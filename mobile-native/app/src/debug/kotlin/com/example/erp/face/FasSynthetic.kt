package com.example.erp.face

/**
 * Synthetic pictures for MiniFASNet's input, computed from a case number only: no file and no person (rule P95). The same
 * pictures as mobile-native/tools/fas_fixture.py, which records OpenCV's answers for them (src/test/resources/
 * fas_opencv.txt). Used by the computer test (FasInputTest) and by the phone's comparison in the test build (FasCompare).
 */
internal object FasSynthetic {
    const val SEED = 20261201L
    const val CASES = 600
    private val FRAMES = listOf(240 to 320, 320 to 240, 480 to 640, 640 to 480, 720 to 1280, 1280 to 720)
    val SIZES = listOf(2, 3, 7, 40, 79, 80, 81, 120, 159, 160, 161, 240, 320, 400, 641)
    val SCALES = listOf(2.7, 4.0) // MiniFASNetV2, MiniFASNetV1SE

    /** lowbias32 (Chris Wellons), on the low 32 bits; the result is 0..2^32-1. */
    fun mix(v: Long): Long {
        var h = v and M
        h = h xor (h ushr 16)
        h = (h * 0x7FEB352DL) and M
        h = h xor (h ushr 15)
        h = (h * 0x846CA68BL) and M
        return h xor (h ushr 16)
    }

    fun r(case: Int, k: Int) = mix(SEED + case * 0x9E3779B9L + k * 0x85EBCA6BL)

    /** ARGB pixels (as Bitmap.getPixels gives them), w x h. */
    fun picture(seed: Long, w: Int, h: Int): IntArray {
        val mode = seed % 4
        val out = IntArray(w * h) { -0x1000000 }
        for (c in 0..2) { // 0 red, 1 green, 2 blue
            val ax = ((seed ushr (4 + 3 * c)) % 7 + 1).toInt()
            val ay = ((seed ushr (13 + 3 * c)) % 7 + 1).toInt()
            val b = ((seed ushr 22) % 5 + 1).toInt()
            for (y in 0 until h) for (x in 0 until w) {
                val noise = mix(seed + (y.toLong() * w + x) * 3 + c).toInt()
                val grad = ((x * ax + y * ay + c * 85) shr 2) and 255
                val v = when (mode) {
                    0L -> noise and 255
                    1L -> grad
                    2L -> if ((((x shr b) + (y shr b)) and 1) == 1) 255 - 30 * c else 10 * c
                    else -> (grad + (noise and 63) - 32).coerceIn(0, 255)
                }
                out[y * w + x] = out[y * w + x] or (v shl (16 - 8 * c))
            }
        }
        return out
    }

    /** Case i: the frame's size, the face box (x, y, w, h) and the crop scale, and the picture's seed. */
    class Case(val width: Int, val height: Int, val box: FloatArray, val scale: Double, val seed: Long)

    fun case(i: Int): Case {
        val (fw, fh) = FRAMES[(r(i, 0) % FRAMES.size).toInt()]
        val side = minOf(fw, fh)
        val bw = 8 + r(i, 1) % side + (r(i, 5) % 16) / 16.0
        val bh = bw * (0.9 + (r(i, 6) % 8) / 16.0)
        val bx = -bw / 3 + r(i, 2) % fw + (r(i, 7) % 16) / 16.0
        val by = -bh / 3 + r(i, 3) % fh + (r(i, 8) % 16) / 16.0
        return Case(fw, fh, floatArrayOf(bx.toFloat(), by.toFloat(), bw.toFloat(), bh.toFloat()), SCALES[i % 2], r(i, 4))
    }

    /** The picture of the resize-only case w x h, as B, G, R bytes. */
    fun sized(w: Int, h: Int): ByteArray {
        val p = picture(mix(w * 1000L + h), w, h)
        return ByteArray(w * h * 3) { k -> (p[k / 3] shr (8 * (k % 3))).toByte() }
    }

    /** Case i of the sharpness check (Trial.kt's quality()): the picture's seed and its height; its width is 160. */
    fun qualityCase(i: Int): Pair<Long, Int> = r(i, 20) to if (i < 4) i + 1 else 1 + (r(i, 21) % 640).toInt()

    /** A line-up matrix for frame case i (the phone comparisons): the box's corner to the middle of 112 x 112, the face
     *  40 to 600 pixels across, turned up to 0.8 rad, in whole numbers of 1/2^20. */
    fun lineUp(i: Int): DoubleArray {
        val c = case(i)
        val s = 112.0 / (40 + r(i, 32) % 560)
        val t = (r(i, 33) % 1601 - 800) / 1000.0
        val one = (1 shl 20).toDouble()
        val a = Math.round(s * Math.cos(t) * one) / one
        val b = Math.round(s * Math.sin(t) * one) / one
        return doubleArrayOf(a, -b, 56 - (a * c.box[0] - b * c.box[1]), b, a, 56 - (b * c.box[0] + a * c.box[1]))
    }

    /** The lined-up synthetic face of frame case i, as B, G, R bytes (112 x 112). */
    fun face(i: Int): ByteArray = case(i).let { FaceImage.warp(picture(it.seed, it.width, it.height), it.width, it.height, lineUp(i)) }

    /**
     * Case i of the flat-picture check: 468 points seen by a camera (600 px focal length, 40 cm away), then again after a
     * turn (pictures 0 to 25 degrees, heads 0 to 4, so the heads' scores cross the 0.02 line) and a tilt of up to 5, with
     * 0.5 pixels of noise. Kinds by i % 4: a flat picture; a head (depth +-4 cm); a head with 20% of the points
     * elsewhere; a flat picture with 30% elsewhere. Rounded to float, as the frame's points are. x, y pairs.
     */
    fun homographyCase(i: Int): Pair<DoubleArray, DoubleArray> {
        val kind = i % 4
        val flat = kind == 0 || kind == 3
        val turn = (mix(13_000_000L + i) % (if (flat) 2501 else 401)) / 100.0 * Math.PI / 180
        val tilt = (mix(13_100_000L + i) % 1001 - 500) / 100.0 * Math.PI / 180
        val depth = if (flat) 0.0 else 4.0
        val p = Array(POINTS) { k -> DoubleArray(3) { c -> unitish(13_200_000L + i * 2000 + k * 3 + c) * doubleArrayOf(6.0, 8.0, depth)[c] } }
        val (cy, sy) = Math.cos(turn) to Math.sin(turn)
        val (cx, sx) = Math.cos(tilt) to Math.sin(tilt)
        // rx @ ry, row by row
        val r = doubleArrayOf(cy, 0.0, sy, sx * sy, cx, -sx * cy, -cx * sy, sx, cx * cy)
        fun seen(x: Double, y: Double, z: Double) = doubleArrayOf(600 * x / (z + 40) + 240, 600 * y / (z + 40) + 320)
        val src = DoubleArray(POINTS * 2)
        val dst = DoubleArray(POINTS * 2)
        val share = when (kind) { 2 -> 200; 3 -> 300; else -> 0 }
        for (k in 0 until POINTS) {
            val (x, y, z) = p[k]
            seen(x, y, z).forEachIndexed { c, v -> src[2 * k + c] = v.toFloat().toDouble() }
            val q = seen(r[0] * x + r[1] * y + r[2] * z, r[3] * x + r[4] * y + r[5] * z, r[6] * x + r[7] * y + r[8] * z)
            for (c in 0..1) dst[2 * k + c] = (q[c] + unitish(13_300_000L + i * 2000 + k * 2 + c) * 0.5).toFloat().toDouble()
            if (mix(13_400_000L + i * 1000 + k) % 1000 < share) {
                dst[2 * k] = (mix(13_500_000L + i * 2000 + k * 2) % 480).toDouble()
                dst[2 * k + 1] = (mix(13_500_001L + i * 2000 + k * 2) % 640).toDouble()
            }
        }
        return src to dst
    }

    private val BRIGHTEN_SIZES = listOf(8 to 8, 9 to 7, 33 to 17, 64 to 48, 100 to 75, 255 to 129, 480 to 640, 640 to 480)

    /** Case i of the dim-light brightening: the synthetic picture darkened to 1/8 .. 8/8 of its values (rounded down),
     *  as opaque ARGB, with its width and height. */
    fun brightenCase(i: Int): Triple<IntArray, Int, Int> {
        val (w, h) = BRIGHTEN_SIZES[i % BRIGHTEN_SIZES.size]
        val dark = (1 + r(i, 41) % 8).toInt()
        val p = picture(r(i, 40), w, h)
        return Triple(IntArray(p.size) { k ->
            val c = p[k]
            (0xff shl 24) or ((c shr 16 and 0xff) * dark / 8 shl 16) or ((c shr 8 and 0xff) * dark / 8 shl 8) or ((c and 0xff) * dark / 8)
        }, w, h)
    }

    /** -1 .. 1 in steps of 1/1000 from a number. */
    fun unitish(k: Long) = ((mix(k) % 2001) - 1000) / 1000.0

    /** A made-up face model of Trial.kt's shape: 100 identity and 20 expression columns over the 468 points, a weight
     *  and a rigid flag per point; its canonical face is its neutral face. */
    fun model(): FaceModel {
        val columns = Array(120) { k -> DoubleArray(POINTS * 3) { i -> unitish(10_000_000L + k * POINTS * 3 + i) / 10 } }
        val neutral = DoubleArray(POINTS * 3) { unitish(1_000_000L + it) * 8 }
        val weight = DoubleArray(POINTS) { (1 + mix(2_000_000L + it) % 4) / 4.0 }
        val rigid = BooleanArray(POINTS) { mix(3_000_000L + it) % 2 == 0L }
        return FaceModel(neutral, neutral, columns, weight, rigid)
    }

    /** Case j: six views (turned, scaled, moved, with noise) of one made-up face; even cases small numbers, odd large. */
    fun frames(j: Int, m: FaceModel): List<DoubleArray> {
        val big = j % 2 == 1
        val coef = DoubleArray(120) { k -> unitish(4_000_000L + j * 200 + k) * (if (big) 1.0 else 0.01) * (if (k < 100) 1.0 else 0.5) }
        val face = DoubleArray(POINTS * 3) { i -> m.neutral[i] + (0 until 120).sumOf { k -> coef[k] * m.column(k)[i] } }
        return List(6) { f ->
            val q = doubleArrayOf(8.0) + DoubleArray(3) { c -> (mix(5_000_000L + j * 100 + f * 10 + c) % 5 - 2).toDouble() }
            val norm = kotlin.math.sqrt(q.sumOf { it * it })
            val (q0, qx, qy, qz) = q.map { it / norm }
            val r = doubleArrayOf(
                q0 * q0 + qx * qx - qy * qy - qz * qz, 2 * (qx * qy - q0 * qz), 2 * (qx * qz + q0 * qy),
                2 * (qy * qx + q0 * qz), q0 * q0 - qx * qx + qy * qy - qz * qz, 2 * (qy * qz - q0 * qx),
                2 * (qz * qx - q0 * qy), 2 * (qz * qy + q0 * qx), q0 * q0 - qx * qx - qy * qy + qz * qz,
            )
            val s = 1 + (mix(6_000_000L + j * 10 + f) % 5) / 10.0
            val t = DoubleArray(3) { c -> unitish(7_000_000L + j * 10 + f * 3 + c) * 10 }
            val p = DoubleArray(POINTS * 3) { i -> face[i] + unitish(8_000_000L + j * 10_000 + f * 1500 + i) * (if (big) 0.05 else 0.001) }
            Sim(s, r, t).apply(p)
        }
    }

    private const val M = 0xFFFFFFFFL
}
