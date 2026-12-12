package com.example.erp.core

/*
 * The good-photo rule of the in-app camera (face plan of 30 November 2026, piece F-1; the trial's limits of version
 * 5.13, seen on the Samsung): a photo can be taken only when the frame holds one face, at a good size, in the middle,
 * in enough light and sharp. The phone checks this so a bad photo never leaves; the server decides again.
 *
 * Path table (rule R1, written before the code; one test per row in PhotoCheckTest, named by its number):
 *
 * | #   | Rule              | Valid row                                    | Invalid row / edge                                     |
 * |-----|-------------------|----------------------------------------------|--------------------------------------------------------|
 * | P1  | one face          | exactly one                                  | none: "No face in view."; two: "Only one face, please." |
 * | P2  | size              | eye gap 10 to 32 % of the frame's width      | below 10 %: "Come a little closer."; above: "Move back" |
 * | P3  | in the middle     | centre within 18 % across and 22 % down      | further out: "Move the face to the middle."            |
 * | P4  | light             | face brightness 60 to 225 (35 with the light | darker: "More light, please." (and the light goes on); |
 * |     |                   | on: the screen for a selfie, the torch)      | brighter: "Too bright. Move out of the direct light."  |
 * | P5  | sharp             | sharpness at least 25                        | below: "Hold the phone still."                         |
 * | P6  | steady            | good in 3 frames in a row: the button wakes  | one bad frame starts the count again                   |
 * | P7  | the light         | 5 frames in a row darker than 70: light on   | brighter frames reset the count; it never goes off by  |
 * |     |                   |                                              | itself while the camera is open; no light to put on (a |
 * |     |                   |                                              | rear camera without a torch): the darker limit never   |
 * |     |                   |                                              | applies                                                |
 * | P8  | brightness and    | the face's mean grey (0 to 255); sharpness:  | an empty or one-pixel area: 0 (never "good")           |
 * |     | sharpness         | the variance of the Laplacian at 160 px wide |                                                        |
 */

/** One camera frame as the rule reads it: what the phone's face finder saw, and the face area's grey values. */
data class FrameFacts(
    val faces: Int,
    /** The distance between the eyes, as a share of the frame's width. */
    val eyeGap: Double = 0.0,
    /** The face's centre, as shares of the frame's width and height. */
    val centreX: Double = 0.5,
    val centreY: Double = 0.5,
    val brightness: Double = 0.0,
    val sharpness: Double = 0.0,
)

object PhotoCheck {
    /**
     * S2 (`photo_max_side_px`): the size a photo is sent at, its long side at most [maxSide] (never made larger). The
     * server keeps at most 1280 px a side and refuses a photo over about 3 MB or 20 megapixels: within 640 to 1920 px
     * a JPEG stays far below both.
     */
    fun fit(width: Int, height: Int, maxSide: Int): Pair<Int, Int> {
        val scale = minOf(1.0, maxSide.toDouble() / maxOf(width, height, 1))
        return if (scale >= 1.0) width to height else Math.round(width * scale).toInt() to Math.round(height * scale).toInt()
    }

    const val SIZE_MIN = 0.10
    const val SIZE_MAX = 0.32
    const val OFF_X = 0.18
    const val OFF_Y = 0.22
    const val MIDDLE_Y = 0.48
    const val DARK = 60.0
    const val DARK_LIT = 35.0
    const val BRIGHT = 225.0
    const val SHARP_MIN = 25.0
    const val GOOD_FRAMES = 3
    const val LIGHT_BELOW = 70.0
    const val LIGHT_FRAMES = 5

    /** P1 to P5: what is wrong with this frame in words for the person, or null when it would make a good photo. */
    fun problem(f: FrameFacts, lit: Boolean): String? = when {
        f.faces == 0 -> "No face in view."
        f.faces > 1 -> "Only one face, please."
        f.eyeGap < SIZE_MIN -> "Come a little closer."
        f.eyeGap > SIZE_MAX -> "Move back a little."
        kotlin.math.abs(f.centreX - 0.5) > OFF_X || kotlin.math.abs(f.centreY - MIDDLE_Y) > OFF_Y -> "Move the face to the middle."
        f.brightness < (if (lit) DARK_LIT else DARK) -> "More light, please."
        f.brightness > BRIGHT -> "Too bright. Move out of the direct light."
        f.sharpness < SHARP_MIN -> "Hold the phone still."
        else -> null
    }

    /** P6, P7: the count of good frames and of dark frames in a row, carried from frame to frame. */
    data class Steady(val good: Int = 0, val dark: Int = 0, val lit: Boolean = false) {
        val ready: Boolean get() = good >= GOOD_FRAMES

        /**
         * The next state after one frame of this overall [frameBrightness]. [canLight]: there is a light to put on (the
         * screen for a selfie, a torch on the rear camera); without one the darker limit never applies.
         */
        fun next(f: FrameFacts, frameBrightness: Double, canLight: Boolean = true): Steady {
            val darkNow = if (frameBrightness < LIGHT_BELOW) dark + 1 else 0
            val light = canLight && (lit || darkNow >= LIGHT_FRAMES)
            return Steady(if (problem(f, light) == null) good + 1 else 0, darkNow, light)
        }
    }

    /** P8: the mean of grey values (0 to 255); 0 for nothing. */
    fun brightness(grey: IntArray): Double = if (grey.isEmpty()) 0.0 else grey.average()

    /** P8: the variance of the 4-neighbour Laplacian over the inside of a [width] x [height] grey picture; 0 when too small. */
    fun sharpness(grey: IntArray, width: Int, height: Int): Double {
        if (width < 3 || height < 3 || grey.size < width * height) return 0.0
        var sum = 0.0
        var squares = 0.0
        var n = 0
        for (y in 1 until height - 1) for (x in 1 until width - 1) {
            val i = y * width + x
            val l = (grey[i - 1] + grey[i + 1] + grey[i - width] + grey[i + width] - 4 * grey[i]).toDouble()
            sum += l
            squares += l * l
            n++
        }
        val mean = sum / n
        return squares / n - mean * mean
    }
}
