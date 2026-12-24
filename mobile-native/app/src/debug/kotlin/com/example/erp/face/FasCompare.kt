package com.example.erp.face

import android.content.Context
import org.opencv.android.OpenCVLoader
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.dnn.Dnn
import org.opencv.imgproc.Imgproc
import org.tensorflow.lite.Interpreter
import kotlin.math.abs
import kotlin.math.max

/**
 * Test builds only: the app's new MiniFASNet path (Kotlin crop and resize, LiteRT float32) against the old one (OpenCV
 * resize and OpenCV DNN on the .onnx) on this phone, on the synthetic pictures of FasSynthetic (the same inputs as the
 * computer test and mobile-native/tools/fas_fixture.py models). LiteRT cannot run in a computer test (its engine is
 * built for Android only), so this is where the two runtimes meet. Since P324 no APK packs the .onnx pair, so the
 * MiniFASNet comparison is skipped; it runs again only if the pair is put back in the assets by hand.
 */
internal object FasCompare {
    fun run(context: Context): String {
        // P324: the APK no longer packs the .onnx pair (build.gradle.kts ignoreAssetsPatterns); the other comparisons still run.
        if ("MiniFASNetV2.onnx" !in context.assets.list("").orEmpty()) return "MiniFASNet: not compared (its .onnx files are not in this APK, P324)"
        check(OpenCVLoader.initLocal()) { "OpenCV did not load" }
        val lines = mutableListOf<String>()
        var bytesDiffer = 0
        var worstByte = 0
        var inputs = 0
        for ((m, model) in FAS_MODELS.withIndex()) {
            val net = Dnn.readNetFromONNX(copyAsset(context, model.file.replace("_float32.tflite", ".onnx")).path)
            val lite = Interpreter(FaceFiles.bytes(context, model.file), Interpreter.Options().setNumThreads(1))
            val input = java.nio.ByteBuffer.allocateDirect(80 * 80 * 3 * 4).order(java.nio.ByteOrder.nativeOrder())
            val output = arrayOf(FloatArray(3))
            var worst = 0.0
            var changed = 0
            val decisions = IntArray(3)
            fun one(crop: ByteArray, w: Int, h: Int) {
                val mine = FasInput.resize(crop, w, h)
                val src = Mat(h, w, CvType.CV_8UC3).apply { put(0, 0, crop) }
                val small = Mat()
                Imgproc.resize(src, small, Size(80.0, 80.0))
                val theirs = ByteArray(80 * 80 * 3).also { small.get(0, 0, it) }
                for (k in mine.indices) {
                    val d = abs((mine[k].toInt() and 0xff) - (theirs[k].toInt() and 0xff))
                    if (d != 0) { bytesDiffer++; worstByte = max(worstByte, d) }
                }
                val blob = Dnn.blobFromImage(small, 1.0, Size(80.0, 80.0), Scalar(0.0, 0.0, 0.0), false, false)
                net.setInput(blob)
                val result = net.forward()
                val v = FloatArray(3).also { result.get(0, 0, it) }
                val a = fasLive(v)
                input.rewind()
                for (b in mine) input.putFloat((b.toInt() and 0xff).toFloat())
                input.rewind()
                lite.run(input, output)
                val b = fasLive(output[0])
                worst = max(worst, abs(a - b))
                if (decide(a) != decide(b)) changed++
                decisions[decide(a)]++
                inputs++
                listOf(src, small, blob, result).forEach { it.release() }
            }
            for (i in m until FasSynthetic.CASES step 2) { // the frames made with this model's scale, as on the PC
                val c = FasSynthetic.case(i)
                val r = FasInput.cropBox(c.width, c.height, c.box, c.scale) ?: continue
                one(FasInput.crop(FasSynthetic.picture(c.seed, c.width, c.height), c.width, r), r[2] - r[0] + 1, r[3] - r[1] + 1)
            }
            for (w in FasSynthetic.SIZES) for (h in FasSynthetic.SIZES) one(FasSynthetic.sized(w, h), w, h)
            lite.close()
            lines += "${model.file}: largest score difference ${"%.3g".format(worst)}, decisions changed $changed " +
                "(OpenCV: ${decisions[0]} not live, ${decisions[1]} unsure, ${decisions[2]} live)"
        }
        return (listOf("MiniFASNet, $inputs inputs: Kotlin resize differs from this phone's OpenCV in $bytesDiffer bytes " +
            "(largest $worstByte)") + lines).joinToString("\n")
    }

    private fun decide(p: Double) = if (p >= FAS_HIGH) 2 else if (p < FAS_LOW) 0 else 1
}
