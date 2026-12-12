package com.example.erp.face

import android.content.Context
import org.opencv.android.OpenCVLoader
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.dnn.Dnn
import kotlin.math.roundToInt

/**
 * Test builds only: AuraFace on ONNX Runtime (the app's engine since 1 Dec) against OpenCV's DNN (the trial's), on this
 * phone, on synthetic faces (FasSynthetic.face) and chains of blends between two of them that cross the match line. The
 * decision is the phone's: the best of the OpenCV templates and the strangers, at MATCH_AURA with MARGIN over the next.
 * On the PC: mobile-native/tools/fas_fixture.py aura. AuraFace takes about 0.7 s per face, so this takes a minute or two.
 */
internal object AuraCompare {
    fun run(context: Context): String {
        val engine = FaceKit.engine ?: return "AuraFace: the face engine has not started"
        check(OpenCVLoader.initLocal()) { "OpenCV did not load" }
        val net = Dnn.readNetFromONNX(copyAsset(context, "auraface_glintr100.onnx").path)
        fun opencv(face: ByteArray): FloatArray {
            val m = Mat(112, 112, CvType.CV_8UC3).apply { put(0, 0, face) }
            val blob = Dnn.blobFromImage(m, 1 / 127.5, Size(112.0, 112.0), Scalar(127.5, 127.5, 127.5), true, false)
            net.setInput(blob)
            val out = net.forward()
            val v = FloatArray(AURA_SIZE).also { out.get(0, 0, it) }
            listOf(m, blob, out).forEach { it.release() }
            return unit(v)
        }
        val pairs = listOf(0 to 1, 2 to 3, 4 to 5)
        val templates = pairs.flatMap { listOf(it.first, it.second) }.associateWith { opencv(FasSynthetic.face(it)) }
        val gallery = templates.entries.map { it.key to it.value } + engine.strangers.aura.map { -1 to it }
        fun decide(v: FloatArray): Int? {
            val scores = gallery.map { (who, t) -> who to (0 until AURA_SIZE).sumOf { (t[it] * v[it]).toDouble() } }.sortedByDescending { it.second }
            val (best, second) = scores
            return best.first.takeIf { it >= 0 && best.second >= MATCH_AURA && best.second - second.second >= MARGIN }
        }
        val probes = (0 until 20).map { FasSynthetic.face(it) } + pairs.flatMap { (p, q) ->
            val a = FasSynthetic.face(p)
            val b = FasSynthetic.face(q)
            (0..20).map { t -> ByteArray(a.size) { k -> ((1 - t / 20.0) * (a[k].toInt() and 0xff) + t / 20.0 * (b[k].toInt() and 0xff)).roundToInt().toByte() } }
        }
        var lowest = 1.0
        var changed = 0
        var matches = 0
        for (face in probes) {
            val a = opencv(face)
            val b = engine.auraEmbed(face)
            lowest = minOf(lowest, (0 until AURA_SIZE).sumOf { (a[it] * b[it]).toDouble() })
            val d = decide(a)
            if (d != decide(b)) changed++
            if (d != null) matches++
        }
        return "AuraFace, ${probes.size} faces: lowest cosine ONNX Runtime to OpenCV DNN ${"%.7f".format(lowest)}, " +
            "match decisions changed $changed (OpenCV: $matches matches)"
    }
}
