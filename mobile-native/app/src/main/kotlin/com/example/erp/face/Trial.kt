package com.example.erp.face

import com.example.erp.core.EnrolShot
import com.example.erp.core.FaceRegistration
import kotlin.random.asKotlinRandom
import androidx.core.graphics.createBitmap
import android.content.Context
import android.graphics.Bitmap
import android.util.AtomicFile
import android.util.Base64
import android.util.Log
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import androidx.core.graphics.scale
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.ByteBuffer
import java.nio.FloatBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import org.tensorflow.lite.DataType
import org.tensorflow.lite.Interpreter
import java.util.Locale
import kotlin.math.abs
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sqrt

const val POINTS = 468 // MediaPipe's face points without the iris
// AuraFace decides. 0.30 -> 0.40 on 29 Nov (synthetic strangers reached 0.32 against masked faces); 0.40 -> 0.45 on
// 30 Nov (ravi reached 0.44 against asha's face; no two different people reached 0.45).
// P310: the stored face download's `match_line`, never below 0.45 (core FaceNumbers).
val MATCH_AURA: Double get() = com.example.erp.core.FaceNumbers.matchLine

// P310: "this face is someone else's" refusals use the stored `match_line` only when lower (stricter there), never above 0.45.
val SAME_FACE_AURA: Double get() = com.example.erp.core.FaceNumbers.sameFaceLine
// As the server (custom_hr/face.py `margin`): a match also needs this gap over the next person or stranger, so two
// look-alikes are never decided by the phone. Without it: "Not sure", and a person decides (30 Nov).
val MARGIN: Double get() = com.example.erp.core.FaceNumbers.matchMargin // P310: the stored `match_margin`, never below 0.05
// The photos of one registration must all be one person: two straight-on photos of one face score well above this.
const val SAME_SESSION = 0.6
// A re-registration must still look like the person (30 Nov): different people scored at most 0.44 and mostly under
// 0.30; below this it is another person and is refused; from here to the match line the PM checks in person.
const val REREG_FLOOR = 0.30

// P310: "not the same person" (a re-registration's face against the earlier one) refuses below the stored
// `resembles_floor`, never below 0.30 (a higher floor refuses more). The look-alike flag keeps 0.30: there a higher
// floor would flag fewer faces to the PM.
val SAME_PERSON_FLOOR: Double get() = com.example.erp.core.FaceNumbers.resemblesFloor
const val DIM = 90.0 // below this average brightness the face finder gets a brightened copy of the picture
const val FLAT_MIN = 0.02 // below this the movement fits one flat picture (PC self-check: photo 0.009, head 0.039)
const val SHARP_MIN = 25.0 // Laplacian variance of the face at 160 px; below it the picture is blurred
/** The order of the moves and the one request come from the phone's secure random, so a video made beforehand cannot
 *  know them (MD, 1 Dec: "random steps"). The default random of Kotlin can be guessed from earlier draws. */
internal val UNGUESSABLE = java.security.SecureRandom().asKotlinRandom()

const val TURN_GOAL = 0.12 // the nose's move between the face's sides that counts as a turn
const val NOD_GOAL = 0.07 // the nose's move between eyes and chin that counts as up or down
const val FAS_HIGH = 0.80 // MiniFASNet's chance of a live face at or above this: live, nothing is asked
const val FAS_LOW = 0.30 // below this: a photo or a screen
private const val SIGMA_CM = 0.15
// AuraFace-v1's own recognition model (fal, Apache-2.0, sha256 a7933ea5...). Not the other files in its download,
// which are InsightFace's non-commercial models.
private const val AURA = "auraface_glintr100.onnx"
// The publisher files' own sums (deployment/face-models.json): a downloaded copy must have them too (FaceFiles.PINS).
internal const val AURA_SHA256 = "a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60"
internal const val STRANGERS_SHA256 = "5cab33954d3a87d39c30716c4b8bc745989fa102e9584d06d052982bca7c1f32"
internal const val ICT_SHA256 = "5615de8402a2aa16ead451171c22e095ccfadcce3b6913139d359fff680f483c"
/** Google's Face Landmarker model (Apache-2.0), the one the trial ran on the Samsung; FaceCamera's as well. */
internal const val LANDMARKER = "face_landmarker.task"
internal const val LANDMARKER_SHA256 = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
/** Copies of older models left in the app's files, freed at the engine's start: SFace (until 5.4), MiniFASNet as ONNX. */
internal val OLD_MODELS = listOf("face_recognition_sface_2021dec.onnx", "MiniFASNetV2.onnx", "MiniFASNetV1SE.onnx")
// The ArcFace face layout (112 x 112): eye on the picture's left, other eye, nose tip, mouth corners left and right.
private val ARC = doubleArrayOf(38.2946, 51.6963, 73.5318, 51.5014, 56.0252, 71.7366, 41.5493, 92.3655, 70.7299, 92.2041)
// Silent-Face's MiniFASNet weights (Apache-2.0) in float32 LiteRT, each with its crop scale (MD, 1 Dec 2026: "2 a";
// float16 and int8 changed decisions: never used). Their SHA-256 is the server's manifest's for a downloaded copy (the owner's
// own build, #229; cleanup 2.60), and in the field build its APK's (FaceFiles); FaceFiles checks it at every load.
internal class FasModel(val file: String, val scale: Double)
internal val FAS_MODELS = listOf(FasModel("MiniFASNetV2_float32.tflite", 2.7), FasModel("MiniFASNetV1SE_float32.tflite", 4.0))

/** What one camera frame shows. Pixel points are on the upright, unmirrored frame. */
class Frame(
    val faces: Int,
    val uv: FloatArray? = null,
    val xyz: DoubleArray? = null, // MediaPipe's own 3D, canonical axes: x right, y up, z towards the camera
    val blink: Float = 0f,
    val calm: Boolean = false,
    val yaw: Double = 0.0,
    val pitch: Double = 0.0,
    val turn: Double = 0.5, // nose between the face's sides: above 0.5 the person turns to their own left
    val nod: Double = 0.0, // nose between the eyes and the chin: smaller when looking up
    val iod: Double = 0.0,
    val cx: Double = 0.5,
    val cy: Double = 0.5,
    val width: Int = 0,
    val height: Int = 0,
    val bright: Double = 0.0,
    val sharp: Double = 0.0,
    val enhanced: Boolean = false, // the face finder saw a brightened copy (dim light)
)

/** MediaPipe (points, blink, head angles; it also finds the face), LiteRT (MiniFASNet) and ONNX Runtime (AuraFace). One thread only. */
class Engine(context: Context) {
    private val app = context.applicationContext
    var gpu = true
        private set
    private var landmarker = make(app, Delegate.GPU) ?: make(app, Delegate.CPU).also { gpu = false }!!
    private val fas: List<Pair<Interpreter, Double>>
    private val fasIn = ByteBuffer.allocateDirect(FasInput.SIDE * FasInput.SIDE * 3 * 4).order(ByteOrder.nativeOrder())
    private val fasOut = arrayOf(FloatArray(3))
    private var frame = IntArray(0) // the frame's pixels, kept between frames of the same size
    private val ort: OrtEnvironment = OrtEnvironment.getEnvironment()
    private val aura: OrtSession
    val model = FaceModel.load(context)
    val strangers = Strangers.load(context)
    private var lastTs = 0L

    init {
        forgetOldModels(context.filesDir)
        // One thread and LiteRT's default CPU kernels, as on the PC; never the graphics chip or a float16 path.
        fas = FAS_MODELS.map { m ->
            val net = Interpreter(FaceFiles.bytes(context, m.file), Interpreter.Options().setNumThreads(1))
            val input = net.getInputTensor(0)
            val output = net.getOutputTensor(0)
            checkFasShape(m.file, input.shape(), input.dataType() == DataType.FLOAT32, output.shape(), output.dataType() == DataType.FLOAT32)
            net to m.scale
        }
        // AuraFace on ONNX Runtime, the voice's engine (MD, 1 Dec 2026: "b"), instead of OpenCV's DNN: the same pinned .onnx,
        // the same input; on the PC its 512 numbers point the same way as OpenCV's (fas_fixture.py aura). Its usage
        // statistics stay off, as for the voice. Accepted gap (second review, 1 Dec): ONNX Runtime opens the copy by its
        // path after copyAsset checked it, instead of the checked bytes, because handing it 250 MB in memory is too much
        // for a 4 GB phone; the copy lies in the app's own files, which nothing else can write.
        ort.setTelemetry(false)
        aura = ort.createSession(FaceFiles.file(context, AURA).path, OrtSession.SessionOptions().apply { setIntraOpNumThreads(4) })
    }

    private fun make(context: Context, delegate: Delegate): FaceLandmarker? = try {
        FaceLandmarker.createFromOptions(
            context,
            FaceLandmarker.FaceLandmarkerOptions.builder()
                .setBaseOptions(BaseOptions.builder().setModelAssetBuffer(pinnedModel(context, LANDMARKER, LANDMARKER_SHA256)).setDelegate(delegate).build())
                .setRunningMode(RunningMode.VIDEO)
                .setNumFaces(2)
                .setOutputFaceBlendshapes(true)
                .setOutputFacialTransformationMatrixes(true)
                .build(),
        )
    } catch (e: Exception) {
        if (delegate == Delegate.CPU) throw e else null
    }

    fun analyse(bitmap: Bitmap, now: Long, dim: Boolean = false): Frame {
        val ts = max(now, lastTs + 1).also { lastTs = it }
        val lit = if (dim) brighten(bitmap) else bitmap // only the face finder sees the brightened copy
        val image = BitmapImageBuilder(lit).build()
        val r = try {
            landmarker.detectForVideo(image, ts)
        } catch (e: Exception) {
            if (!gpu) throw e
            gpu = false // the graphics chip failed: carry on with the main processor
            landmarker.close()
            landmarker = make(app, Delegate.CPU)!!
            landmarker.detectForVideo(image, ts)
        }
        if (lit !== bitmap) lit.recycle()
        val faces = r.faceLandmarks().size
        if (faces != 1) return Frame(faces, width = bitmap.width, height = bitmap.height, enhanced = dim)
        val w = bitmap.width
        val h = bitmap.height
        val lm = r.faceLandmarks()[0]
        val uv = FloatArray(POINTS * 2)
        val xyz = DoubleArray(POINTS * 3)
        var x0 = Double.MAX_VALUE
        var y0 = Double.MAX_VALUE
        var x1 = -Double.MAX_VALUE
        var y1 = -Double.MAX_VALUE
        for (i in 0 until POINTS) {
            val p = lm[i]
            val px = p.x() * w
            val py = p.y() * h
            uv[2 * i] = px
            uv[2 * i + 1] = py
            xyz[3 * i] = px.toDouble()
            xyz[3 * i + 1] = -py.toDouble()
            xyz[3 * i + 2] = -p.z().toDouble() * w
            x0 = min(x0, px.toDouble()); x1 = max(x1, px.toDouble())
            y0 = min(y0, py.toDouble()); y1 = max(y1, py.toDouble())
        }
        val shapes = r.faceBlendshapes().orElse(null)?.getOrNull(0)?.associate { it.categoryName() to it.score() } ?: emptyMap()
        val blink = max(shapes["eyeBlinkLeft"] ?: 0f, shapes["eyeBlinkRight"] ?: 0f)
        val calm = (shapes["jawOpen"] ?: 0f) < 0.15f && (shapes["mouthSmileLeft"] ?: 0f) < 0.3f &&
            (shapes["mouthSmileRight"] ?: 0f) < 0.3f && blink < 0.4f
        val (yaw, pitch) = angles(r.facialTransformationMatrixes().orElse(null)?.getOrNull(0))
        fun x(i: Int) = uv[2 * i].toDouble()
        fun y(i: Int) = uv[2 * i + 1].toDouble()
        val sides = x(454) - x(234)
        val eyes = (y(33) + y(263)) / 2
        val (bright, sharp) = quality(bitmap, x0, y0, x1, y1)
        return Frame(
            faces = 1, uv = uv, xyz = xyz, blink = blink, calm = calm, yaw = yaw, pitch = pitch,
            turn = if (abs(sides) > 1) (x(1) - x(234)) / sides else 0.5,
            nod = if (abs(y(152) - eyes) > 1) (y(1) - eyes) / (y(152) - eyes) else 0.0,
            iod = hypot(x(33) - x(263), y(33) - y(263)), cx = (x0 + x1) / 2 / w, cy = (y0 + y1) / 2 / h,
            width = w, height = h, bright = bright, sharp = sharp, enhanced = dim,
        )
    }

    /** Classical brightening, no trained model: contrast lifted locally (CLAHE on the lightness), then a gamma curve that
     *  brings a dark picture's middle up towards mid-grey. */
    fun brighten(bitmap: Bitmap): Bitmap {
        // OpenCV's Lab, CLAHE(2.0, 8 x 8) and LUT, ported to Kotlin (FaceLab; FaceImageTest: every byte the same).
        val w = bitmap.width
        val h = bitmap.height
        val argb = IntArray(w * h)
        bitmap.getPixels(argb, 0, w, 0, 0, w, h)
        val out = createBitmap(w, h) // ARGB_8888, as before (the KTX form lint asks for)
        out.setPixels(FaceLab.brighten(argb, w, h), 0, w, 0, 0, w, h)
        return out
    }

    /** AuraFace's 512 numbers for a face already lined up at 112 x 112 (RGB, scaled to -1..1, as InsightFace feeds it). */
    fun auraEmbed(face: ByteArray): FloatArray {
        // OpenCV's blobFromImage(1 / 127.5, mean 127.5, swapRB), made in Kotlin (FaceImageTest: every float the same).
        val v = OnnxTensor.createTensor(ort, FloatBuffer.wrap(FaceImage.auraBlob(face)), longArrayOf(1, 3, 112, 112)).use { input ->
            aura.run(mapOf(aura.inputNames.first() to input)).use { out ->
                @Suppress("UNCHECKED_CAST")
                (out[0].value as Array<FloatArray>)[0]
            }
        }
        return unit(checkAuraSize(v))
    }

    /** Head angles from MediaPipe's transformation matrix (its layout is detected: translation is large). */
    private fun angles(m: FloatArray?): Pair<Double, Double> {
        if (m == null || m.size < 16) return 0.0 to 0.0
        val columnMajor = abs(m[12]) + abs(m[13]) + abs(m[14]) > abs(m[3]) + abs(m[7]) + abs(m[11])
        fun r(row: Int, col: Int) = (if (columnMajor) m[col * 4 + row] else m[row * 4 + col]).toDouble()
        val n0 = sqrt(r(0, 2) * r(0, 2) + r(1, 2) * r(1, 2) + r(2, 2) * r(2, 2)).coerceAtLeast(1e-9)
        return Math.toDegrees(atan2(r(0, 2), r(2, 2))) to Math.toDegrees(asin((-r(1, 2) / n0).coerceIn(-1.0, 1.0)))
    }

    private fun quality(bitmap: Bitmap, x0: Double, y0: Double, x1: Double, y1: Double): Pair<Double, Double> {
        val l = x0.toInt().coerceIn(0, bitmap.width - 2)
        val t = y0.toInt().coerceIn(0, bitmap.height - 2)
        val w = (x1.toInt() - l).coerceIn(1, bitmap.width - l)
        val h = (y1.toInt() - t).coerceIn(1, bitmap.height - t)
        val crop = Bitmap.createBitmap(bitmap, l, t, w, h)
        val small = crop.scale(160, max(1, 160 * h / w)) // filtered, as before (the KTX form lint asks for)
        val argb = IntArray(small.width * small.height)
        small.getPixels(argb, 0, small.width, 0, 0, small.width, small.height)
        val result = FaceImage.quality(argb, small.width, small.height) // OpenCV's grey, Laplacian and meanStdDev
        if (small !== crop) small.recycle()
        if (crop !== bitmap) crop.recycle()
        return result
    }

    /** One reading of the face MediaPipe found in this frame: MiniFASNet's chance that it is a live face, not a print
     *  or a screen, and the face lined up for AuraFace from MediaPipe's own points (eye centres, nose tip, mouth
     *  corners), so no separate face finder is needed. */
    fun read(bitmap: Bitmap, f: Frame): Reading? {
        val uv = f.uv ?: return null
        fun px(i: Int) = uv[2 * i]
        fun py(i: Int) = uv[2 * i + 1]
        var x0 = Float.MAX_VALUE
        var y0 = Float.MAX_VALUE
        var x1 = -Float.MAX_VALUE
        var y1 = -Float.MAX_VALUE
        for (i in 0 until POINTS) {
            x0 = min(x0, px(i)); x1 = max(x1, px(i)); y0 = min(y0, py(i)); y1 = max(y1, py(i))
        }
        val box = floatArrayOf(
            x0, y0, x1 - x0, y1 - y0,
            (px(33) + px(133)) / 2, (py(33) + py(133)) / 2, // the eye on the picture's left (the person's right)
            (px(362) + px(263)) / 2, (py(362) + py(263)) / 2,
            px(1), py(1),
            px(61), py(61),
            px(291), py(291),
        )
        if (frame.size != bitmap.width * bitmap.height) frame = IntArray(bitmap.width * bitmap.height)
        val argb = frame
        bitmap.getPixels(argb, 0, bitmap.width, 0, 0, bitmap.width, bitmap.height) // camera frames are opaque
        val real = fas.map { (net, scale) -> live(argb, bitmap.width, bitmap.height, box, net, scale) }.average()
        return Reading(real, FaceImage.warp(argb, bitmap.width, bitmap.height, arcMatrix(box)))
    }

    /** The scale, turn and shift that best move the five points onto the ArcFace layout (least squares), as the 2 x 3
     *  matrix FaceImage.warp takes (OpenCV's warpAffine, made in Kotlin: FaceImageTest, every byte the same). */
    private fun arcMatrix(box: FloatArray): DoubleArray {
        val src = DoubleArray(10) { box[4 + it].toDouble() }
        var sx = 0.0; var sy = 0.0; var dx = 0.0; var dy = 0.0
        for (i in 0..4) { sx += src[2 * i] / 5; sy += src[2 * i + 1] / 5; dx += ARC[2 * i] / 5; dy += ARC[2 * i + 1] / 5 }
        var dot = 0.0; var cross = 0.0; var norm = 0.0
        for (i in 0..4) {
            val ax = src[2 * i] - sx; val ay = src[2 * i + 1] - sy
            val bx = ARC[2 * i] - dx; val by = ARC[2 * i + 1] - dy
            dot += ax * bx + ay * by; cross += ax * by - ay * bx; norm += ax * ax + ay * ay
        }
        val a = dot / norm // scale x cos
        val b = cross / norm // scale x sin
        return doubleArrayOf(a, -b, dx - (a * sx - b * sy), b, a, dy - (b * sx + a * sy))
    }

    /** MiniFASNet on the face box widened by its scale, 80 x 80, BGR, 0..255 (as UniFace and Silent-Face do it), in the
     *  model's own order: rows, columns, then B, G, R (NHWC). */
    private fun live(argb: IntArray, width: Int, height: Int, box: FloatArray, net: Interpreter, scale: Double): Double {
        val small = FasInput.bgr(argb, width, height, box, scale) ?: return 0.0
        fasIn.rewind()
        for (b in small) fasIn.putFloat((b.toInt() and 0xff).toFloat())
        fasIn.rewind()
        net.run(fasIn, fasOut)
        return fasLive(fasOut[0])
    }
}

/** Synthetic people from ControlFace10K (HuMInGameLab, CC BY 4.0), as numbers only: one AuraFace template each (mean
 *  of its three poses), made on the PC with the same points and line-up as this app. Every attendance check is made
 *  among the registered people and these strangers, as in a company of 3,000 or more. */
class Strangers(val race: ByteArray, val gender: ByteArray, val age: ShortArray, val aura: Array<FloatArray>) {
    val size get() = aura.size

    fun describe(i: Int) = "${listOf("African", "Asian", "Caucasian", "Indian").getOrElse(race[i].toInt()) { "?" }} " +
        (if (gender[i].toInt() == 0) "woman" else "man") + ", ${age[i]}"

    companion object {
        /** Throws when the file cannot be read: without strangers no check may run (audit T-H8), so the app shows
         *  "Could not start" instead of quietly checking against the registered people only. */
        fun load(context: Context): Strangers {
            val b = FaceFiles.bytes(context, "strangers.bin").order(ByteOrder.LITTLE_ENDIAN)
            val n = b.int
            val da = b.int
            val skip = 4 * b.int // numbers of a second model (SFace's, before version 5.4): skipped
            val race = ByteArray(n)
            val gender = ByteArray(n)
            val age = ShortArray(n)
            val aura = arrayOfNulls<FloatArray>(n)
            for (i in 0 until n) {
                race[i] = b.get(); gender[i] = b.get(); age[i] = b.short
                aura[i] = FloatArray(da) { b.float }
                b.position(b.position() + skip)
            }
            check(n > 0 && da == AURA_SIZE) { "strangers.bin: $n strangers of $da numbers" }
            return Strangers(race, gender, age, aura.requireNoNulls())
        }
    }
}

/** A model from the app's files, copied out of the APK once. A copy of another size (a cut-off copy, or an older model
 *  of the same name after an update) is made again (audit T-H9); the copy is synced to storage before it is used. With
 *  [sha256], the copy is used only when its checksum is that one (checked at every start); otherwise it is deleted. */
fun copyAsset(context: Context, name: String, sha256: String? = null): File =
    // models are stored uncompressed (build.gradle.kts), so the asset's length is the file's
    copyChecked(context.filesDir, name, context.assets.openFd(name).use { it.length }, { context.assets.open(name) }, sha256)

/** copyAsset's work: a copy of another size is made again; with [sha256], a copy with another checksum is made again
 *  once from the APK and checked again before it is refused (second review, 1 Dec). */
internal fun copyChecked(dir: File, name: String, size: Long, open: () -> java.io.InputStream, sha256: String?): File {
    val f = File(dir, name)
    fun copy() {
        val part = File(dir, "$name.part")
        open().use { i -> java.io.FileOutputStream(part).use { o -> i.copyTo(o); o.fd.sync() } }
        check(part.renameTo(f)) { "could not keep $name" }
    }
    if (f.length() != size) copy()
    if (sha256 != null && f.inputStream().use { sha256Hex(it) } != sha256) {
        f.delete()
        copy()
        checkFile(f, sha256)
    }
    return f
}

/** AuraFace must give its 512 numbers; anything else stops the check. */
internal fun checkAuraSize(v: FloatArray): FloatArray {
    check(v.size == AURA_SIZE) { "AuraFace gave ${v.size} numbers, not $AURA_SIZE" }
    return v
}

/** [f] is kept only when its SHA-256 is [sha256]; otherwise it is deleted (the next start copies it again) and refused. */
internal fun checkFile(f: File, sha256: String) {
    val got = f.inputStream().use { sha256Hex(it) }
    if (got != sha256) f.delete()
    check(got == sha256) { "${f.name}: checksum $got is not the pinned one" }
}

/** The SHA-256 of everything the stream holds, in small letters. */
internal fun sha256Hex(input: java.io.InputStream): String {
    val digest = MessageDigest.getInstance("SHA-256")
    val buffer = ByteArray(1 shl 16)
    while (true) {
        val n = input.read(buffer)
        if (n < 0) break
        digest.update(buffer, 0, n)
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}

/** Frees the copies of [OLD_MODELS] in [dir]. */
internal fun forgetOldModels(dir: File) = OLD_MODELS.forEach { File(dir, it).delete() }

/** MiniFASNet's model must take one picture of 80 x 80 x 3 floats, rows first and B, G, R last (NHWC), and give three
 *  floats. A channels-first model has the same number of bytes and would run silently on the wrong order: refused. */
internal fun checkFasShape(name: String, input: IntArray, inputFloat: Boolean, output: IntArray, outputFloat: Boolean) {
    check(input.contentEquals(intArrayOf(1, FasInput.SIDE, FasInput.SIDE, 3)) && inputFloat) { "$name: input ${input.contentToString()} is not [1, 80, 80, 3] float32" }
    check(output.contentEquals(intArrayOf(1, 3)) && outputFloat) { "$name: output ${output.contentToString()} is not [1, 3] float32" }
}

/** MiniFASNet's three numbers to its chance of a live face (softmax, index 1), in double precision. */
internal fun fasLive(v: FloatArray): Double {
    val top = v.max()
    val e = v.map { kotlin.math.exp((it - top).toDouble()) }
    return e[1] / e.sum()
}

/** A model from the app's files, used only when its SHA-256 is the pinned one: a changed, cut-off or missing file stops
 *  the start (a missing one throws the asset manager's FileNotFoundException). */
internal fun pinnedModel(context: Context, name: String, sha256: String): ByteBuffer =
    pinned(context.assets.open(name).use { it.readBytes() }, name, sha256)

/** [bytes] in a direct buffer (as LiteRT and MediaPipe take a model), only when their SHA-256 is [sha256]. */
internal fun pinned(bytes: ByteArray, name: String, sha256: String): ByteBuffer {
    val got = sha256Hex(bytes.inputStream())
    check(got == sha256) { "$name: checksum $got is not the pinned one" }
    return ByteBuffer.allocateDirect(bytes.size).order(ByteOrder.nativeOrder()).put(bytes).also { it.rewind() }
}

/** One frame's reading: MiniFASNet's chance of a live face, and [face] (112 x 112, lined up, B, G, R) for AuraFace. */
class Reading(val real: Double, val face: ByteArray)

/** Scale, rotation (row-major 3x3) and shift that best move src onto dst, weighted (Horn's quaternion method). */
class Sim(val s: Double, val r: DoubleArray, val t: DoubleArray) {
    fun apply(p: DoubleArray): DoubleArray {
        val out = DoubleArray(p.size)
        for (i in 0 until p.size / 3) for (k in 0..2)
            out[3 * i + k] = s * (r[3 * k] * p[3 * i] + r[3 * k + 1] * p[3 * i + 1] + r[3 * k + 2] * p[3 * i + 2]) + t[k]
        return out
    }
}

/** Horn's symmetric 4 x 4 matrix (row by row) of the 3 x 3 sums; its top eigenvector is the rotation's quaternion. */
internal fun quaternionMatrix(s: Array<DoubleArray>): DoubleArray {
    val (xx, xy, xz) = s[0]
    val (yx, yy, yz) = s[1]
    val (zx, zy, zz) = s[2]
    return doubleArrayOf(
        xx + yy + zz, yz - zy, zx - xz, xy - yx,
        yz - zy, xx - yy - zz, xy + yx, zx + xz,
        zx - xz, xy + yx, -xx + yy - zz, yz + zy,
        xy - yx, zx + xz, yz + zy, -xx - yy + zz,
    )
}

fun similarity(src: DoubleArray, dst: DoubleArray, w: DoubleArray): Sim {
    val n = w.size
    val wt = w.sum()
    val ma = DoubleArray(3)
    val mb = DoubleArray(3)
    for (i in 0 until n) for (k in 0..2) { ma[k] += w[i] * src[3 * i + k] / wt; mb[k] += w[i] * dst[3 * i + k] / wt }
    val s = Array(3) { DoubleArray(3) }
    var aa = 0.0
    for (i in 0 until n) {
        for (p in 0..2) {
            val a = src[3 * i + p] - ma[p]
            aa += w[i] * a * a
            for (q in 0..2) s[p][q] += w[i] * a * (dst[3 * i + q] - mb[q])
        }
    }
    val (q0, qx, qy, qz) = FaceMaths.topEigen(quaternionMatrix(s)).second
    val r = doubleArrayOf(
        q0 * q0 + qx * qx - qy * qy - qz * qz, 2 * (qx * qy - q0 * qz), 2 * (qx * qz + q0 * qy),
        2 * (qy * qx + q0 * qz), q0 * q0 - qx * qx + qy * qy - qz * qz, 2 * (qy * qz - q0 * qx),
        2 * (qz * qx - q0 * qy), 2 * (qz * qy + q0 * qx), q0 * q0 - qx * qx - qy * qy + qz * qz,
    )
    var ba = 0.0
    for (i in 0 until n) {
        val a = DoubleArray(3) { src[3 * i + it] - ma[it] }
        for (k in 0..2) ba += w[i] * (dst[3 * i + k] - mb[k]) * (r[3 * k] * a[0] + r[3 * k + 1] * a[1] + r[3 * k + 2] * a[2])
    }
    val sc = ba / aa
    val t = DoubleArray(3) { k -> mb[k] - sc * (r[3 * k] * ma[0] + r[3 * k + 1] * ma[1] + r[3 * k + 2] * ma[2]) }
    return Sim(sc, r, t)
}

/** MediaPipe's canonical face and the ICT Face Model Light (MIT) at its 468 points, from ict468.bin (cm). */
class FaceModel(
    val canon: DoubleArray,
    val neutral: DoubleArray,
    private val columns: Array<DoubleArray>, // identity 0..99, then expressions, each 468*3
    val weight: DoubleArray,
    val rigid: BooleanArray,
) {
    private val sw = DoubleArray(POINTS * 3) { sqrt(weight[it / 3]) / SIGMA_CM }

    /** Column [k] of the model (identity numbers first, then expressions). */
    internal fun column(k: Int) = columns[k]
    private val inverse: DoubleArray

    init {
        val n = columns.size
        val m = DoubleArray(n * n)
        for (a in 0 until n) for (b in a until n) {
            var v = 0.0
            for (i in 0 until POINTS * 3) v += columns[a][i] * columns[b][i] * sw[i] * sw[i]
            if (a == b) v += if (a < 100) 1.0 else 0.5 // prior: identity numbers ~ N(0, 1), expressions freer
            m[a * n + b] = v
            m[b * n + a] = v
        }
        // was OpenCV's invert(DECOMP_CHOLESKY); a matrix that is not positive definite is a broken model file
        inverse = try {
            FaceMaths.choleskyInverse(m, n)
        } catch (e: IllegalStateException) { // only the matrix's own refusal; anything else (out of memory) goes on as it is
            throw IllegalStateException("The face shape model (ict468.bin) is unusable", e)
        }
    }

    /** The 100 identity numbers that best explain a shape (expressions are fitted and set aside), and the rigid-part error in cm. */
    fun fit(shape: DoubleArray): Pair<DoubleArray, Double> {
        val n = columns.size
        var coef = DoubleArray(n)
        var moved = shape
        var target = neutral
        repeat(8) {
            target = DoubleArray(POINTS * 3) { i -> neutral[i] + (0 until n).sumOf { k -> coef[k] * columns[k][i] } }
            moved = similarity(shape, target, weight).apply(shape)
            val rhs = DoubleArray(n) { k -> (0 until POINTS * 3).sumOf { i -> columns[k][i] * sw[i] * sw[i] * (moved[i] - neutral[i]) } }
            val next = DoubleArray(n)
            for (a in 0 until n) { var v = 0.0; for (b in 0 until n) v += inverse[a * n + b] * rhs[b]; next[a] = v }
            coef = next
        }
        target = DoubleArray(POINTS * 3) { i -> neutral[i] + (0 until n).sumOf { k -> coef[k] * columns[k][i] } }
        var sum = 0.0
        var count = 0
        for (i in 0 until POINTS) if (rigid[i]) {
            sum += (0..2).sumOf { (moved[3 * i + it] - target[3 * i + it]).let { d -> d * d } }; count++
        }
        return coef.copyOf(100) to sqrt(sum / max(count, 1))
    }

    /** One face from many frames of MediaPipe's own 3D points, each lined up with the others, then averaged. */
    fun fuse(frames: List<DoubleArray>): DoubleArray {
        var ref = canon
        repeat(2) {
            val acc = DoubleArray(POINTS * 3)
            for (f in frames) similarity(f, ref, weight).apply(f).forEachIndexed { i, v -> acc[i] += v / frames.size }
            ref = acc
        }
        return ref
    }

    companion object {
        fun load(context: Context): FaceModel {
            val b = FaceFiles.bytes(context, "ict468.bin").order(ByteOrder.LITTLE_ENDIAN)
            val expr = b.int
            fun read(n: Int) = DoubleArray(n) { b.float.toDouble() }
            val canon = read(POINTS * 3)
            val neutral = read(POINTS * 3)
            val columns = Array(100 + expr) { read(POINTS * 3) }
            val weight = read(POINTS)
            val rigid = read(POINTS).map { it > 0.5 }.toBooleanArray()
            return FaceModel(canon, neutral, columns, weight, rigid)
        }
    }
}

/** How badly one flat picture explains the movement: a real head turning shows depth, a photo does not. */
fun flatScore(frames: List<Frame>, minYaw: Double = 10.0, minPitch: Double = 8.0): Double? {
    if (frames.size < 4) return null
    val ref = frames.minBy { abs(it.yaw) + abs(it.pitch) }
    val iod = frames.map { it.iod }.sorted()[frames.size / 2]
    val a = DoubleArray(POINTS * 2) { ref.uv!![it].toDouble() }
    val scores = mutableListOf<Double>()
    for (f in frames) {
        if (abs(f.yaw - ref.yaw) < minYaw && abs(f.pitch - ref.pitch) < minPitch) continue
        val b = DoubleArray(POINTS * 2) { f.uv!![it].toDouble() }
        // OpenCV's findHomography(RANSAC, 3.0) before, now deterministic in Kotlin (FaceImageTest: same decisions).
        val m = FaceMaths.homography(a, b) ?: continue
        val score = medianDistance(a, b, m) / iod
        if (score.isFinite()) scores += score // a score that is not a number counts as none (fail closed)
    }
    return if (scores.isEmpty()) null else scores.sorted()[scores.size / 2]
}

/** The middle (upper median) of the distances between the points [src] moved by the homography [m] and [dst]. */
internal fun medianDistance(src: DoubleArray, dst: DoubleArray, m: DoubleArray): Double {
    val n = src.size / 2
    val d = DoubleArray(n) { i ->
        val x = src[2 * i]
        val y = src[2 * i + 1]
        val z = m[6] * x + m[7] * y + m[8]
        hypot((m[0] * x + m[1] * y + m[2]) / z - dst[2 * i], (m[3] * x + m[4] * y + m[5]) / z - dst[2 * i + 1])
    }.sorted()
    return d[n / 2]
}


/** b136 (O45): what a frame does before the online check-in's step: [WAIT] reads nothing, [TAKE] adds the given step. */
internal enum class StepGate { GO, WAIT, TAKE }

/**
 * b136 (O45): with a step watch ([watching]) and no step yet ([cue] null) at the straight-on look, a frame waits (no
 * reading, so no photo) until the step is [given]; then the step joins the plan. Otherwise nothing changes.
 */
internal fun stepGate(watching: Boolean, cue: Step?, given: Step?, step: Step): StepGate = when {
    !watching || cue != null || step != Step.LOOK -> StepGate.GO
    given == null -> StepGate.WAIT
    else -> StepGate.TAKE
}

enum class Step(val say: String) {
    POSITION("Hold the phone in front of your face."),
    STRAIGHT("Look straight at the phone."),
    BLINK("Blink your eyes twice."),
    LEFT("Turn your head slowly to your left."),
    RIGHT("Turn your head slowly to your right."),
    UP("Look up slowly."),
    DOWN("Look down slowly."),
    LOOK("Look at the phone."),
    BLINK_ONCE("Blink once."),
    LITTLE_LEFT("Turn your head a little to your left."),
    LITTLE_RIGHT("Turn your head a little to your right."),
    // The last straight-on reading after every move, which must be the same face as the first ones: the person who
    // moved is the person who was read (audit T-C1, T-H1: a photo first, then someone else's live face).
    AGAIN("Look at the phone again."),
}

/** [failedFace]: a live, good check that was not recognised; the supervisor may say whose it was. */
class Result(val title: String, val ok: Boolean, val lines: List<String>, val failedFace: FloatArray? = null)

class Ui(val text: String, val step: Int, val steps: Int, val good: Boolean, val result: Result? = null)

/** What the guide ring draws, once per camera frame. `x` > 0: the head turns to the person's own left; `y` > 0: up
 *  (both in steps of a full move, smoothed). `done`: the steps finished. `problem`: the sentence of what is wrong. */
class Guide(val step: Step?, val progress: Float, val done: Set<String>, val x: Float, val y: Float, val problem: String?, val blinks: Int)

/** The one-euro filter (Casiez, Roussel and Vogel 2012): calm when the head is still, quick when it moves. */
class OneEuro(private val minCutoff: Double = 1.5, private val beta: Double = 0.8, private val dCutoff: Double = 1.0) {
    private var x = Double.NaN
    private var dx = 0.0
    private var t = 0L

    fun filter(value: Double, now: Long): Double {
        if (x.isNaN()) { x = value; t = now; return value }
        val dt = (now - t).coerceAtLeast(1) / 1000.0
        t = now
        fun alpha(cutoff: Double) = 1.0 / (1.0 + 1.0 / (2 * Math.PI * cutoff * dt))
        dx += alpha(dCutoff) * ((value - x) / dt - dx)
        x += alpha(minCutoff + beta * abs(dx)) * (value - x)
        return x
    }
}

/** One registration (spoken moves) or one attendance check (nothing asked, like Face ID; one quick request only when
 *  the photo-or-screen check is unsure): checks every frame, then decides (Rules) and saves.
 *  The face that is read and the face that proves it is live are one face (audit T-C1, T-H1): once reading has begun,
 *  a second face stops the session, a lost face starts the reading again, and after any move a last straight-on
 *  reading must be the same face as the first ones. */
class Session(
    val register: Boolean,
    val label: String,
    val tag: String,
    val camera: String,
    private val engine: Engine,
    private val store: Store,
    private val voice: Voice,
    // False where the screen that asked says the outcome itself (check-in and team marking, plan of 1 Dec): the
    // trial's own titles there name labels and steps the caller's rules may overrule. The trial's page keeps true.
    private val speakResult: Boolean = true,
    // False for check-in and team marking (second review, 1 Dec): the attempts record (face points, every person's
    // score) is the trial's tool for the PC, kept for the trial's page and registration only.
    private val record: Boolean = true,
    // The app's registration (P155): who registers (never blank); then a first registration waits for the PM like any
    // other, and its maker may not approve it (Rules.registerFor). Null: the trial's own page, saved at once.
    private val registeredBy: String? = null,
    // The app's registration through the server (P155, `face_enrol`): the live face and its photo only; nothing is
    // decided or kept on this phone, the server registers and its project manager confirms.
    private val forServer: Boolean = false,
    // P172 (O30): the own check-in's step (blink once, turn left, turn right), asked after the straight-on reading (LOOK,
    // which gives the photo) and followed by the last straight-on reading (AGAIN), which must be the same face: the
    // photo comes from before the step, and AGAIN binds it. Attendance only; null: nothing is asked (the trial).
    cue: Step? = null,
    // b136 (O45): the online check-in's step, asked only once one steady, good face is in view ([stepWatch] says when,
    // [askStep] asks; the answer comes through [giveStep]). Until it is given nothing is read, so the photo is always of
    // a reading after the step's answer. [waitWords]: what the panel says while the answer is on its way.
    private val stepWatch: com.example.erp.core.StepWatch? = null,
    private val askStep: (() -> Unit)? = null,
    private val waitWords: String = "Hold still.",
    // P318, P381: the self check-in's voice (the media volume, also on a silent phone); false elsewhere, as before.
    private val checkInVoice: Boolean = false,
) {
    @Volatile private var cue: Step? = cue
    // b136: the step given by the screen (main thread), taken into the plan on the next frame (the face thread).
    @Volatile private var given: Step? = null

    /** b136: the server's step arrived; it is asked from the next frame on. */
    fun giveStep(step: Step) { given = step }

    /** b136 (O48): when the first reading the photo may come from was made (the steady clock), or null before any. */
    @Volatile var firstReadingAt: Long? = null
        private set
    /** The live step's moves as the server names them (`face_enrol` `live_step`). */
    val liveActions: List<String> get() = liveActionsOf(plan)

    @Volatile var intrinsics: DoubleArray? = null
    @Volatile var done = false
        private set
    @Volatile private var cancelled = false
    /** The session ended by an error ([crash]); set before `ui` gets the result. */
    @Volatile var crashed = false
        private set
    val ui = MutableStateFlow(Ui("Starting", 0, 1, false))
    private val plan = mutableListOf<Step>()
    private val reals = mutableListOf<Double>()
    private val look = mutableListOf<Frame>()
    private var stepUp: Step? = null
    private var extraBlink = false // a small turn that could not be measured: a blink was asked as well
    private var hint = ""
    private var hintSince = 0L
    private var index = 0
    private var stepStart = 0L
    private var timeouts = 0
    private var okFrames = 0
    private var said = ""
    private var saidAt = 0L
    private var otherWay = false
    private val faces = mutableListOf<ByteArray>() // lined-up faces for AuraFace (112 x 112, B, G, R)
    private var auraList: List<FloatArray>? = null // AuraFace numbers of `faces`, made once
    private var auraMs = 0L
    private var againScore: Double? = null // the last straight-on face against the first ones
    private var againReal: Double? = null
    private var failTitle: String? = null
    private var fasFailed = false // the photo-or-screen check itself ended the session: a real "not live" (fix 3)
    private var enhancedFrames = 0
    private val calm = mutableListOf<Frame>()
    private val baseTurn = mutableListOf<Double>()
    private val baseNod = mutableListOf<Double>()
    private var turn0 = 0.5
    private var nod0 = 0.0
    private var blinks = 0
    private var blinksAtStep = 0
    private var eyesOpen = true
    private var frames = 0
    private var twoFaces = 0
    private var restarts = 0 // the face left the picture while it was being read: reading started again
    private var lost = 0 // frames in a row without a face
    private val passed = mutableListOf<String>()
    private var yawMin = 0.0
    private var yawMax = 0.0
    private var pitchMin = 0.0
    private var pitchMax = 0.0
    private val sharp = mutableListOf<Double>()
    private val bright = mutableListOf<Double>()
    private val started = System.currentTimeMillis()

    init {
        if (register) {
            plan += listOf(Step.POSITION, Step.STRAIGHT) + listOf(Step.BLINK, Step.LEFT, Step.RIGHT, Step.UP, Step.DOWN).shuffled(UNGUESSABLE) + Step.AGAIN
        } else {
            plan += Step.LOOK
            if (cue != null) plan += listOf(cue, Step.AGAIN)
        }
    }

    /** O30: the check-in's step was done, and the session ended live with the same face. Set before `ui` gets the result. */
    @Volatile var cueSeen = false
        private set

    // What the decision found, for the caller (plan of 1 Dec, addition 7). Read only; set before `ui` gets the result.
    /** The capture's AuraFace template, the one the decision used (null when nothing was read). */
    @Volatile var template: FloatArray? = null
        private set
    @Volatile var live: Boolean? = null
        private set
    /** Attendance only: what [Rules.attendance] found (the scores per person, whether recognised). */
    @Volatile var check: Rules.Check? = null
        private set
    /** The title shown is the session's own failure (a changed, second or lost face, or a step not finished). */
    @Volatile var failed = false
        private set

    // The photo for the server's re-check (plan of 1 Dec, addition 6): attendance only, the reading with the highest
    // photo-or-screen "real" value, compressed when it is read so no picture is held. Memory only: never a file, never
    // logged, never in the attempts record.
    @Volatile private var bestPhoto: String? = null
    // Only the first and the latest readings are compared (the same face from the start to the end): the photo comes
    // from one of those two, the one with the higher "real" value (second review, 1 Dec).
    private var firstShot: Pair<Double, EnrolShot>? = null
    private var latestShot: Pair<Double, EnrolShot>? = null
    /** The chosen reading's five points in the photo's pixels (API.md "The phone's alignment points"), or null. */
    @Volatile private var bestPoints: List<Pair<Double, Double>>? = null
    /** The chosen reading's live-face ("real") value, 0 to 1, or null. */
    @Volatile private var bestReal: Double? = null
    /** `data:image/jpeg;base64,...` of the best reading of an attendance check, or null. Cleared by [cancel]. */
    val photo: String? get() = if (cancelled) null else bestPhoto
    /** The five points [photo] was lined up on (b38: sent with a team mark without signal), or null. */
    val points: List<Pair<Double, Double>>? get() = if (cancelled) null else bestPoints
    /** The phone's live-face reading of [photo] (`phone.live`), or null. */
    val liveReading: Double? get() = if (cancelled) null else bestReal

    private val shots = mutableListOf<EnrolShot>()

    /** The straight-on frames for `face_enrol` (forServer), each with its five points; empty when cancelled. */
    val enrolShots: List<EnrolShot> get() = if (cancelled) emptyList() else synchronized(shots) { shots.toList() }

    fun cancel() { cancelled = true; done = true; bestPhoto = null; bestPoints = null; bestReal = null; synchronized(shots) { shots.clear() } }

    /** Registration keeps up to 5 faces. Attendance keeps the first and the latest, so a face that changed during
     *  the four readings is seen (audit T-C1). */
    private fun keepReading(r: Reading, bitmap: Bitmap, f: Frame) {
        reals += r.real // one per reading, so reals.size counts the readings
        auraList = null
        when {
            register -> if (faces.size < 5) faces += r.face
            faces.size < 2 -> faces += r.face
            else -> faces[1] = r.face
        }
        if (!register && !cancelled) { // (plan of 1 Dec, addition 6)
            val shot = r.real to (enrolShot(bitmap, f) ?: EnrolShot(photoUrl(bitmap), emptyList()))
            if (reals.size == 1) { firstShot = shot; firstReadingAt = android.os.SystemClock.elapsedRealtime() } else latestShot = shot
            val best = listOfNotNull(firstShot, latestShot).maxBy { it.first }
            bestPhoto = best.second.photo
            bestPoints = best.second.points.takeIf { it.size == 5 }
            bestReal = best.first
        }
    }

    private fun resetReadings() {
        synchronized(shots) { shots.clear() }
        // The readings are thrown away, so is their photo: the photo is always of the face that is decided on.
        bestPhoto = null
        bestPoints = null
        bestReal = null
        firstShot = null
        latestShot = null
        firstReadingAt = null
        reals.clear()
        faces.clear()
        auraList = null
        look.clear()
        baseTurn.clear()
        baseNod.clear()
        restarts++
    }

    private fun embedAll(): List<FloatArray> = auraList ?: run {
        val t0 = System.currentTimeMillis()
        faces.map { engine.auraEmbed(it) }.also { auraList = it; auraMs = if (it.isEmpty()) 0L else (System.currentTimeMillis() - t0) / it.size }
    }

    private fun decideRegistration(alpha: DoubleArray) = Rules.decide(registeredBy, label, embedAll(), System.currentTimeMillis(), alpha,
        store.people.value, store.removed.value, store.pending.value, store.failures.value)

    /** The light the phone added (set by the screen): none, screen, torch. Recorded with the attempt. */
    @Volatile var light = "none"
    private val cells = HashMap<Int, Int>()

    private fun keep(f: Frame) {
        val cell = (f.yaw / 5).toInt().coerceIn(-9, 9) * 100 + (f.pitch / 5).toInt().coerceIn(-9, 9)
        val n = cells.getOrDefault(cell, 0)
        if (n >= 4 || calm.size >= 120) return
        cells[cell] = n + 1
        calm += f
    }

    private val reading get() = plan.getOrNull(index) in setOf(Step.STRAIGHT, Step.LOOK)

    fun onFrame(f: Frame, bitmap: Bitmap, now: Long) {
        if (done) return
        if (stepStart == 0L) { stepStart = now; if (register) say(plan[0].say, now) else show(Step.LOOK.say, false) }
        frames++
        if (f.enhanced) enhancedFrames++
        if (f.faces > 1) {
            twoFaces++
            okFrames = 0
            if (reals.isNotEmpty()) { // reading has begun: a second face may be the one that moves (audit T-H1)
                failTitle = "Only one person, please. " + if (register) "Not saved." else "Try again."
                finish(fail = "Another face came into the picture")
                return
            }
            tell("Only one person, please.", now)
            show("Only one person, please.", false)
            emitGuide(null, "Only one person, please.", now)
            timeout(now) // two faces before reading starts: the step's clock still runs (plan of 1 Dec, fix 5)
            return
        }
        if (f.faces == 0) {
            okFrames = 0
            lost++
            if (reading && reals.isNotEmpty()) resetReadings() // the face that comes back is read afresh
            // After the reading, the face that moves must stay the face that was read (review F2): the one request at
            // attendance allows no gap; the registration moves allow a short one (a big turn can lose the face).
            else if (reals.isNotEmpty() && !reading && (stepUp != null || lost >= LOST_MAX)) {
                failTitle = "The face left the picture. " + if (register) "Not saved." else "Try again."
                finish(fail = "The face left the picture after it was read")
                return
            }
            tell("I can't see a face. Hold the phone in front of your face.", now)
            show("No face found", false)
            emitGuide(null, "No face found", now)
            timeout(now)
            return
        }
        lost = 0
        yawMin = min(yawMin, f.yaw); yawMax = max(yawMax, f.yaw)
        pitchMin = min(pitchMin, f.pitch); pitchMax = max(pitchMax, f.pitch)
        sharp += f.sharp; bright += f.bright
        if (f.calm && frames % 2 == 0) keep(f)
        if (eyesOpen && f.blink > 0.5f) { blinks++; eyesOpen = false } else if (f.blink < 0.2f) eyesOpen = true
        // b136 (O45): no step yet: wait for a steady face, ask the step, and read nothing until it is given.
        val step = given
        when (stepGate(stepWatch != null, cue, step, plan[index])) {
            StepGate.GO -> Unit
            StepGate.WAIT -> { waitForStep(stepWatch!!, f, now); return }
            StepGate.TAKE -> {
                cue = step
                plan += listOf(step!!, Step.AGAIN)
                stepStart = now
                timeouts = 0
            }
        }
        when (plan[index]) {
            Step.POSITION -> position(f, now)
            Step.STRAIGHT -> straight(f, bitmap, now)
            Step.BLINK -> {
                val n = blinks - blinksAtStep
                show("Blink your eyes twice  ($n of 2)", n > 0)
                if (n >= 2) next(now) else timeout(now)
            }
            Step.LEFT -> move(f.turn - turn0, TURN_GOAL, now)
            Step.RIGHT -> move(turn0 - f.turn, TURN_GOAL, now)
            Step.UP -> move(nod0 - f.nod, NOD_GOAL, now)
            Step.DOWN -> move(f.nod - nod0, NOD_GOAL, now)
            Step.LOOK -> look(f, bitmap, now)
            Step.BLINK_ONCE -> {
                val n = blinks - blinksAtStep
                show("Blink once", n > 0)
                if (n >= 1) next(now) else timeout(now)
            }
            Step.LITTLE_LEFT -> move(f.turn - turn0, TURN_GOAL / 2, now)
            Step.LITTLE_RIGHT -> move(turn0 - f.turn, TURN_GOAL / 2, now)
            Step.AGAIN -> again(f, bitmap, now)
        }
        // Position, light and stillness matter while the face is read straight on, not while the head is turning.
        if (!done) emitGuide(f, problem(f).takeIf { plan.getOrNull(index) in setOf(Step.POSITION, Step.STRAIGHT, Step.LOOK, Step.AGAIN) }, now)
    }

    val guide = MutableStateFlow(Guide(null, 0f, emptySet(), 0f, 0f, null, 0))
    private var based = false // the straight-ahead head position is known
    private val dotX = OneEuro()
    private val dotY = OneEuro()

    private fun emitGuide(f: Frame?, problem: String?, now: Long) {
        val step = plan.getOrNull(index)
        val progress = when (step) {
            Step.POSITION -> okFrames / 10.0
            Step.STRAIGHT -> reals.size / (if (register) 5.0 else 3.0)
            Step.LOOK -> reals.size / 4.0
            Step.AGAIN -> 0.0
            Step.BLINK -> (blinks - blinksAtStep) / 2.0
            Step.BLINK_ONCE -> (blinks - blinksAtStep) / 1.0
            Step.LEFT -> if (f == null) 0.0 else (f.turn - turn0) / TURN_GOAL
            Step.RIGHT -> if (f == null) 0.0 else (turn0 - f.turn) / TURN_GOAL
            Step.UP -> if (f == null) 0.0 else (nod0 - f.nod) / NOD_GOAL
            Step.DOWN -> if (f == null) 0.0 else (f.nod - nod0) / NOD_GOAL
            Step.LITTLE_LEFT -> if (f == null) 0.0 else (f.turn - turn0) / (TURN_GOAL / 2)
            Step.LITTLE_RIGHT -> if (f == null) 0.0 else (turn0 - f.turn) / (TURN_GOAL / 2)
            null -> 1.0
        }
        val x = if (f == null) 0.0 else ((f.turn - turn0) / TURN_GOAL).coerceIn(-1.4, 1.4)
        val y = if (f == null || !based) 0.0 else ((nod0 - f.nod) / NOD_GOAL).coerceIn(-1.4, 1.4)
        guide.value = Guide(step, progress.toFloat().coerceIn(0f, 1f), passed.toSet(), dotX.filter(x, now).toFloat(),
            dotY.filter(y, now).toFloat(), problem, blinks)
    }

    private fun problem(f: Frame): String? {
        val size = f.iod / f.width
        return when {
            size < 0.10 -> "Come a little closer."
            size > 0.32 -> "Move back a little."
            abs(f.cx - 0.5) > 0.18 || abs(f.cy - 0.48) > 0.22 -> "Move your face to the middle."
            f.bright < (if (light == "screen") 35 else 60) -> "More light, please." // the screen light makes 35 workable (round 2)
            f.bright > 225 -> "Too bright. Move out of the direct light."
            f.sharp < SHARP_MIN -> "Hold the phone still."
            else -> null
        }
    }

    private fun position(f: Frame, now: Long) {
        val p = problem(f)
        if (p != null) {
            okFrames = 0
            say(p, now)
            show(p, false)
            timeout(now)
            return
        }
        okFrames++
        show("Hold it there", true)
        if (okFrames >= 10) next(now)
    }

    private fun straight(f: Frame, bitmap: Bitmap, now: Long) {
        val p = problem(f)
        if (p != null) { say(p, now); show(p, false); timeout(now); return }
        if (abs(f.yaw) > 10 || abs(f.pitch) > 10) {
            say(Step.STRAIGHT.say, now); show(Step.STRAIGHT.say, false); timeout(now); return
        }
        if (f.blink > 0.3f) { timeout(now); return } // eyes closed: the step's clock still runs (plan of 1 Dec, fix 5)
        baseTurn += f.turn
        baseNod += f.nod
        val need = if (register) 5 else 3
        if (frames % 2 == 0) engine.read(bitmap, f)?.let {
            keepReading(it, bitmap, f)
            // `face_enrol` (P155): each straight-on frame's photo and its five points, in the photo's pixels.
            if (register && forServer && !cancelled && shots.size < FaceRegistration.MOST_SHOTS) enrolShot(bitmap, f)?.let { s -> synchronized(shots) { shots += s } }
        }
        show("Look straight at the phone  (${reals.size} of $need)", true)
        if (reals.size >= need) {
            if (register) {
                show("Checking whether this face is already registered", true) // AuraFace takes about 0.7 s per face
                val early = decideRegistration(DoubleArray(0)) // refused at once, before any move is asked
                if (early is Rules.Reg.Refuse) { refusal = early; finish(fail = early.fail); return }
            }
            turn0 = baseTurn.sorted()[baseTurn.size / 2]
            based = true
            nod0 = baseNod.sorted()[baseNod.size / 2]
            next(now)
        } else {
            timeout(now)
        }
    }

    private var refusal: Rules.Reg.Refuse? = null

    /** Attendance: nothing is asked. Four good straight-on frames give who it is and the photo-or-screen check. */
    private fun look(f: Frame, bitmap: Bitmap, now: Long) {
        val p = problem(f)
        if (p != null) { tell(p, now); show(p, false); timeout(now); return }
        if (abs(f.yaw) > 12 || abs(f.pitch) > 12) { tell(Step.LOOK.say, now); show(Step.LOOK.say, false); timeout(now); return }
        if (f.blink > 0.4f) { timeout(now); return } // eyes closed: the step's clock still runs (plan of 1 Dec, fix 5)
        look += f
        baseTurn += f.turn
        baseNod += f.nod
        engine.read(bitmap, f)?.let { keepReading(it, bitmap, f) }
        show("Hold still  (${reals.size} of 4)", true)
        if (reals.size < 4) { timeout(now); return }
        turn0 = baseTurn.sorted()[baseTurn.size / 2]
        based = true
        nod0 = baseNod.sorted()[baseNod.size / 2]
        val real = reals.average()
        when {
            // Every reading live, not only the average (audit T-C1: two photo frames and two live ones averaged 0.53).
            real >= FAS_HIGH && reals.min() >= FAS_LOW -> next(now)
            real < FAS_LOW -> { fasFailed = true; finish("The photo-or-screen check says it is not a live face (%.2f)".format(real)) }
            else -> {
                val ask = listOf(Step.BLINK_ONCE, Step.LITTLE_LEFT, Step.LITTLE_RIGHT).random(UNGUESSABLE)
                stepUp = ask
                plan += listOf(ask, Step.AGAIN)
                next(now)
            }
        }
    }

    /**
     * b136 (O45): before the step: one good face looking straight (no problem, eyes open) for half a second asks it. A
     * good face waiting for the answer never runs the step's clock out; anything else is said as at [look].
     */
    private fun waitForStep(watch: com.example.erp.core.StepWatch, f: Frame, now: Long) {
        val p = problem(f)
        val straight = abs(f.yaw) <= 12 && abs(f.pitch) <= 12 && f.blink <= 0.4f
        if (watch.frame(p == null && straight, android.os.SystemClock.elapsedRealtime())) askStep?.invoke()
        when {
            p != null -> { tell(p, now); show(p, false); timeout(now) }
            !straight -> { tell(Step.LOOK.say, now); show(Step.LOOK.say, false); timeout(now) }
            else -> { stepStart = now; show(waitWords, true) }
        }
        emitGuide(f, p, now)
    }

    /** After the moves: one more straight-on reading, which must be the face read before and live. */
    private fun again(f: Frame, bitmap: Bitmap, now: Long) {
        val p = problem(f)
        if (p != null) { tell(p, now); show(p, false); timeout(now); return }
        if (abs(f.yaw) > 12 || abs(f.pitch) > 12) { tell(Step.AGAIN.say, now); show(Step.AGAIN.say, false); timeout(now); return }
        if (f.blink > 0.3f) { timeout(now); return } // eyes closed: the step's clock still runs (plan of 1 Dec, fix 5)
        val r = engine.read(bitmap, f) ?: run { timeout(now); return }
        show("Checking it is still you", true)
        val last = engine.auraEmbed(r.face)
        val first = embedAll()
        if (first.isEmpty()) { finish(fail = "No face reading before the moves"); return }
        val score = cosine(last, Rules.mean(first))
        againScore = score
        againReal = r.real
        if (!score.isFinite() || score < SAME_SESSION) {
            failTitle = "The face changed during " + if (register) "registration. Not saved." else "the check. Try again."
            finish(fail = "The face after the moves is not the face read before (AuraFace %.3f; one person scores %.1f or more)".format(score, SAME_SESSION))
            return
        }
        if (r.real < FAS_LOW) { fasFailed = true; finish(fail = "The last photo-or-screen check says it is not a live face (%.2f)".format(r.real)); return }
        next(now)
    }

    /** Registration speaks at once; attendance shows a hint and speaks it only when it lasts 3 seconds. */
    private fun tell(text: String, now: Long) {
        if (register) { say(text, now); return }
        if (text != hint) { hint = text; hintSince = now } else if (now - hintSince >= 3_000) say(text, now)
    }

    private fun move(progress: Double, goal: Double, now: Long) {
        val step = plan[index]
        show("${step.say}  ${(100 * progress / goal).toInt().coerceIn(0, 100)}%", progress > 0)
        when {
            progress >= goal -> next(now)
            progress <= -goal && !otherWay -> { otherWay = true; say("The other way, please.", now, force = true) }
            else -> timeout(now)
        }
    }

    private fun timeout(now: Long) {
        if (now - stepStart < (if (register) 12_000 else 8_000)) return
        timeouts++
        stepStart = now
        if (timeouts >= 2) finish(fail = "Could not finish: ${plan[index].name.lowercase()}") else say(plan[index].say, now, force = true)
    }

    private fun next(now: Long) {
        val step = plan[index]
        passed += step.name
        // A small turn whose depth cannot be measured (too few calm frames) proves nothing (audit T-H2): ask a blink too.
        if ((step == Step.LITTLE_LEFT || step == Step.LITTLE_RIGHT) && !extraBlink && flatScore(calm, 5.0, 5.0) == null) {
            extraBlink = true
            plan.add(index + 1, Step.BLINK_ONCE)
        }
        index++
        stepStart = now
        timeouts = 0
        otherWay = false
        okFrames = 0
        if (index >= plan.size) { finish(null); return }
        if (plan[index] == Step.BLINK || plan[index] == Step.BLINK_ONCE) blinksAtStep = blinks
        say((if (register) "Good. " else "") + plan[index].say, now, force = true)
        show(plan[index].say, false)
    }

    private fun say(text: String, now: Long, force: Boolean = false) {
        if (!force && text == said && now - saidAt < 3_500) return
        if (!force && now - saidAt < 1_500) return
        said = text
        saidAt = now
        voice.say(text, checkInVoice)
    }

    private fun show(text: String, good: Boolean) {
        ui.value = Ui(text, index + 1, plan.size, good)
    }

    /** The screen's camera failed (or a frame could not be read): the session ends with that error on its card. */
    fun crash(t: Throwable) {
        if (done && ui.value.result != null) return
        done = true
        crashed = true
        Log.e(TAG, "session stopped: ${t.javaClass.simpleName}")
        val r = Result("Error: ${t.javaClass.simpleName}. Not saved.", false, listOf(t.message ?: "", "Nothing was saved. Try again; if it repeats, tell the developer."))
        ui.value = Ui(r.title, plan.size, plan.size, false, r)
    }

    private fun finish(fail: String?) {
        done = true
        ui.value = Ui("Working", plan.size, plan.size, true)
        try {
            decide(fail)
        } catch (t: Throwable) { // never a screen stuck on "Working" (audit T-H7)
            crash(t)
            if (record) runCatching { store.addAttempt(JSONObject().put("time", System.currentTimeMillis()).put("mode", if (register) "register" else "check")
                .put("label", label).put("tag", tag).put("title", ui.value.text).put("error", t.toString())) }
                .onFailure { Log.e(TAG, "the error attempt could not be saved", it) }
        } finally {
            faces.clear()
        }
    }

    private fun num(v: Double?): Any = v?.takeIf { it.isFinite() } ?: JSONObject.NULL

    private fun decide(fail: String?) {
        val model = engine.model
        val fasMean = if (reals.isEmpty()) null else reals.average()
        val turned = stepUp == Step.LITTLE_LEFT || stepUp == Step.LITTLE_RIGHT
        val flat = (if (register) flatScore(calm) else if (turned) flatScore(calm, 5.0, 5.0) else null)?.takeIf { it.isFinite() }
        val micro = (if (register) null else flatScore(look, 1.5, 1.5))?.takeIf { it.isFinite() } // the hand's small shake: for learning only
        val naturalBlinks = if (stepUp == Step.BLINK_ONCE) blinksAtStep else blinks
        val movesDone = fail == null
        val auras = embedAll()
        // Attendance: the first and the latest of the four readings must be one face (audit T-C1).
        val firstLast = if (!register && auras.size == 2) cosine(auras[0], auras[1]) else null
        val changed = firstLast != null && !(firstLast >= SAME_SESSION)
        val live = Rules.live(register, fail != null || changed, flat, reals, stepUp, extraBlink)
        this.live = live // (plan of 1 Dec, addition 7)
        val asked = cue
        cueSeen = asked != null && live && fail == null && !changed && asked.name in passed
        if (changed) failTitle = "The face changed during the check. Try again."
        val how = when {
            register -> "moves"
            stepUp == null -> "nothing asked"
            else -> "one request (${stepUp!!.say.lowercase().trimEnd('.')})" + if (extraBlink) " and a blink" else ""
        }
        val fasText = fasMean?.let { "photo-or-screen check %.2f (lowest %.2f)".format(it, reals.min()) } ?: "photo-or-screen check not measured"
        val alpha = if (calm.size >= 6) model.fit(model.fuse(calm.map { it.xyz!! })).first else null
        val auraTemplate = if (auras.isEmpty()) null else Rules.mean(auras)
        template = auraTemplate // (plan of 1 Dec, addition 7)
        val seconds = (System.currentTimeMillis() - started) / 1000.0
        val flatText = if (flat == null) "" else ", flat picture check %.3f %s".format(flat, if (flat >= FLAT_MIN) "(3D, good)" else "(flat!)")
        val againText = againScore?.let { ", same face after the moves %.3f".format(it) } ?: ""
        val liveLine = if (register) {
            "Live: moves ${if (movesDone) "done" else "not done"}, $fasText$flatText$againText"
        } else {
            "Live: $how, $fasText$flatText$againText"
        }
        val learning = "For learning: natural blinks $naturalBlinks, small natural movement " + (micro?.let { "%.3f".format(it) } ?: "not measured")
        val lines = mutableListOf<String>()
        val result: Result
        val o = JSONObject().put("time", System.currentTimeMillis()).put("mode", if (register) "register" else "check")
            .put("label", label).put("tag", tag).put("camera", camera).put("gpu", engine.gpu).put("version", "5.13")
            .put("seconds", seconds).put("frames", frames).put("two_faces", twoFaces).put("blinks", blinks).put("restarts", restarts)
            .put("passed", JSONArray(passed)).put("fail", fail ?: JSONObject.NULL).put("flat", num(flat))
            .put("yaw", JSONArray(listOf(yawMin, yawMax))).put("pitch", JSONArray(listOf(pitchMin, pitchMax)))
            .put("sharp", median(sharp)).put("bright", median(bright)).put("calm_frames", calm.size)
            .put("how", how).put("fas", num(fasMean)).put("fas_frames", JSONArray(reals.map { num(it) }))
            .put("natural_blinks", naturalBlinks).put("micro_flat", num(micro)).put("extra_blink", extraBlink)
            .put("again_score", num(againScore)).put("again_fas", num(againReal)).put("first_last", num(firstLast))
            .put("step_up", stepUp?.name ?: JSONObject.NULL).put("light", light).put("finder", "mediapipe")
            .put("decider", "auraface").put("aura_ms", auraMs).put("aura_frames", auras.size).put("enhanced_frames", enhancedFrames)
        val stop = refusal
        if (cancelled) return // Cancel pressed: nothing is saved (audit T-M5)
        if (register && stop != null) {
            for ((k, v) in stop.record) o.put(k, if (v is Double) num(v) else v)
            result = Result(stop.title, false, stop.lines)
        } else if (register && forServer) {
            this.failed = !live && failTitle != null
            result = if (live && shots.size >= FaceRegistration.FEWEST_SHOTS) Result("Face taken.", true, listOf(liveLine))
            else Result(failTitle ?: "Not taken. Try again.", false, listOfNotNull(fail, liveLine))
        } else if (register) {
            val reg = if (live && auraTemplate != null && alpha != null) decideRegistration(alpha) else null
            this.failed = reg == null && failTitle != null // (plan of 1 Dec, addition 7)
            result = when (reg) {
                null -> Result(failTitle ?: "Not registered. Try again.", false, listOfNotNull(fail, liveLine))
                is Rules.Reg.Refuse -> {
                    for ((k, v) in reg.record) o.put(k, if (v is Double) num(v) else v)
                    Result(reg.title, false, reg.lines)
                }
                is Rules.Reg.Ask -> {
                    val r = reg.request
                    o.put("own_score", num(r.ownScore)).put("look_alike", r.lookAlike ?: JSONObject.NULL)
                        .put("fail_score", num(r.failScore)).put("fails", r.fails)
                        .put("look_alike_score", num(r.lookAlikeScore)).put("request", true)
                    if (!store.request(r)) Result("Not saved: ${store.broken.value ?: "the request could not be kept"}", false, emptyList())
                    else Result(
                        if (r.ownScore != null) "Re-registration of ${r.label} sent to the PM for approval."
                        else "Registration of ${r.label} sent to the PM for approval.", true,
                        listOfNotNull(
                            r.ownScore?.let { s ->
                                if (s >= MATCH_AURA) "The new face matches ${r.label}'s current registration: AuraFace %.3f".format(s)
                                else "The new face does NOT match ${r.label}'s current registration (AuraFace %.3f, match from %.2f): the PM checks the person in person".format(s, MATCH_AURA)
                            },
                            r.lookAlike?.let { "The face is close to ${it}'s (AuraFace %.3f; different people mostly score below %.2f): the PM checks both people in person".format(r.lookAlikeScore, REREG_FLOOR) },
                            "Until the PM approves, nothing changes; then the new face is the only one (never two).",
                            liveLine,
                        ),
                    )
                }
                // Only the trial's own page saves at once; the app's registrations come as Ask (Rules.registerFor).
                Rules.Reg.Save ->
                    if (!store.add(Person(Rules.clean(label), listOf(auraTemplate!!), alpha!!, System.currentTimeMillis())))
                        Result("Not saved: ${store.broken.value ?: "$label exists already"}", false, emptyList())
                    else Result(
                        "Registration complete: ${Rules.clean(label)}", true,
                        listOf(liveLine, "AuraFace: ${auras.size} frames, $auraMs ms each", "Light added: $light; brightened frames: $enhancedFrames"),
                    )
            }
        } else {
            val st = engine.strangers
            val c = Rules.attendance(auraTemplate, live, store.people.value, st.aura)
            check = c // (plan of 1 Dec, addition 7)
            val title = checkTitle(c.title, failTitle, auraTemplate != null, fail != null && !fasFailed, plan[index.coerceAtMost(plan.size - 1)])
            this.failed = title != c.title
            val best = c.scores.firstOrNull()
            val nearest = c.strangerTop.firstOrNull()
            if (best != null) lines += "AuraFace: ${best.first.label} %.3f (match from %.2f)".format(best.second, MATCH_AURA)
            c.scores.drop(1).firstOrNull()?.let { lines += "Next: ${it.first.label} %.3f".format(it.second) }
            if (nearest != null) lines += "Among ${c.known + st.size} people: closest stranger #$nearest (${st.describe(nearest)}) %.3f".format(c.nearestScore)
            lines += "AuraFace took $auraMs ms per frame; light added: $light; brightened frames: $enhancedFrames"
            if (alpha != null) for ((p, _) in c.scores) lines += "Face shape distance to ${p.label}: %.2f".format(dist(alpha, p.alpha))
            lines += liveLine
            lines += learning
            fail?.let { lines += it }
            firstLast?.let { lines += "First and last readings: AuraFace %.3f (one person scores %.1f or more)".format(it, SAME_SESSION) }
            lines += "Time %.1f s, two faces seen in $twoFaces frames, reading started again $restarts times".format(seconds)
            val recognised = c.recognised && failTitle == null
            if (recognised) store.clearFailures(c.scores.first().first.label)
            // Counts towards re-registration only a live face in good light and position (it passed every step) that
            // was not recognised (MD, 30 Nov). Photos, "not live" and a changed face never count.
            val failed = Rules.countsAsFailure(c, live, failTitle != null, auraTemplate)
            result = Result(title, recognised, lines, if (failed) auraTemplate else null)
            o.put("result", title)
            o.put("match_line", MATCH_AURA)
            o.put("margin", MARGIN)
            o.put("gap", num(c.gap))
            o.put("aura_scores", JSONObject().also { j -> for ((p, s) in c.scores) j.put(p.label, num(s)) })
            o.put("people_total", c.known + st.size)
            o.put("stranger_top5", JSONArray(c.strangerTop.map { i -> JSONObject().put("id", i).put("aura", num(c.strangerScores[i])).put("race", st.race[i].toInt()).put("gender", st.gender[i].toInt()).put("age", st.age[i].toInt()) }))
            o.put("stranger_wins", c.strangerWins)
            if (alpha != null) o.put("shape", JSONObject(c.scores.associate { it.first.label to dist(alpha, it.first.alpha) }))
        }
        o.put("title", result.title)
        // For the PC: the 2D points of up to 16 calm frames and the lens data, to re-run the full several-view 3D maths.
        val pick = calm.sortedBy { it.yaw }.let { s -> if (s.size <= 16) s else List(16) { s[it * (s.size - 1) / 15] } }
        o.put("intrinsics", intrinsics?.let { JSONArray(it.toList()) } ?: JSONObject.NULL)
        o.put("size", JSONArray(listOf(pick.firstOrNull()?.width ?: 0, pick.firstOrNull()?.height ?: 0)))
        o.put("uv", JSONArray(pick.map { f -> JSONArray(f.uv!!.map { Math.round(it * 10) / 10.0 }) }))
        // The registration is saved already: a failed results line never turns it into "Not saved" (review F6).
        val shown = if (!record) result else try {
            store.addAttempt(o)
            result
        } catch (t: Exception) {
            Log.e(TAG, "the results line could not be saved: ${t.javaClass.simpleName}")
            Result(result.title, result.ok, result.lines + "The numbers of this attempt could not be saved (${t.message}).", result.failedFace)
        }
        if (speakResult) voice.say(shown.title, checkInVoice, result = true)
        ui.value = Ui(shown.title, plan.size, plan.size, shown.ok, shown)
    }

    companion object {
        const val TAG = "Session"
        const val LOST_MAX = 5 // frames in a row (about half a second) without a face during the registration moves
    }
}

/**
 * The attendance title. A session failure title replaces the check's when a template exists (the trial). A check that
 * a step ended ([stopped]: a timeout or a failed step, not the photo-or-screen check) was never judged on liveness, so
 * the check's "Not a live face" becomes the trial's timeout words for that step (plan of 1 Dec, fix 3).
 */
internal fun checkTitle(title: String, failTitle: String?, template: Boolean, stopped: Boolean, step: Step): String = when {
    failTitle != null && template -> failTitle
    stopped && title == "Not a live face" -> "Could not finish: ${step.name.lowercase().replace('_', ' ')}" // the trial's words; "little left", never read out as "little_left"
    else -> title
}

/** The longest side at most [PHOTO_SIDE] px: the size of the photo kept for the server's re-check (addition 6). */
internal fun photoSize(width: Int, height: Int, side: Int = com.example.erp.app.SettingsInUse.now.photoMaxSidePx): Pair<Int, Int> =
    com.example.erp.core.PhotoCheck.fit(width, height, side)

/** The server's names of the live step's moves (`face.LIVE_ACTIONS`: blink, turn_left, turn_right), at most 3. */
internal fun liveActionsOf(plan: List<Step>): List<String> = plan.mapNotNull {
    when (it) {
        Step.BLINK, Step.BLINK_ONCE -> "blink"
        Step.LEFT, Step.LITTLE_LEFT -> "turn_left"
        Step.RIGHT, Step.LITTLE_RIGHT -> "turn_right"
        else -> null
    }
}.distinct().take(3)

/**
 * One straight-on frame for `face_enrol` (P155; API.md "The phone's alignment points"): the photo as sent and MediaPipe's
 * five points scaled into its pixels, in the server's order: the eye centre on the picture's left (33/133), the other
 * eye centre (362/263), the nose tip (1), the mouth corner on the left (61), the one on the right (291).
 */
internal fun enrolShot(bitmap: Bitmap, f: Frame): EnrolShot? {
    val uv = f.uv ?: return null
    val (w, _) = photoSize(bitmap.width, bitmap.height)
    val k = w.toDouble() / bitmap.width
    fun p(x: Float, y: Float) = x * k to y * k
    fun px(i: Int) = uv[2 * i]
    fun py(i: Int) = uv[2 * i + 1]
    return EnrolShot(photoUrl(bitmap), listOf(
        p((px(33) + px(133)) / 2, (py(33) + py(133)) / 2), p((px(362) + px(263)) / 2, (py(362) + py(263)) / 2),
        p(px(1), py(1)), p(px(61), py(61)), p(px(291), py(291)),
    ))
}

/** The analysed frame (upright, unmirrored) as `data:image/jpeg;base64,...`, quality 85. [bitmap] is not changed. */
internal fun photoUrl(bitmap: Bitmap): String {
    val (w, h) = photoSize(bitmap.width, bitmap.height)
    val sized = if (w == bitmap.width && h == bitmap.height) bitmap else bitmap.scale(w, h)
    val out = ByteArrayOutputStream()
    sized.compress(Bitmap.CompressFormat.JPEG, 85, out)
    if (sized !== bitmap) sized.recycle()
    return "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
}

private const val PHOTO_SIDE = 1280

fun dist(a: DoubleArray, b: DoubleArray) = sqrt(a.indices.sumOf { (a[it] - b[it]) * (a[it] - b[it]) })

fun median(v: List<Double>) = if (v.isEmpty()) 0.0 else v.sorted()[v.size / 2]

/** The ported maths must give back a known turn and size, and fit the plain ICT face with numbers near zero. */
fun selfCheck(m: FaceModel): String {
    val a = 0.3
    val c = kotlin.math.cos(a)
    val s = kotlin.math.sin(a)
    val known = Sim(1.7, doubleArrayOf(c, 0.0, s, 0.0, 1.0, 0.0, -s, 0.0, c), doubleArrayOf(1.0, 2.0, 3.0))
    val moved = known.apply(m.canon)
    val back = similarity(m.canon, moved, m.weight).apply(m.canon)
    val err = moved.indices.maxOf { abs(moved[it] - back[it]) }
    val (alpha, rms) = m.fit(m.neutral)
    val worst = alpha.maxOf { abs(it) }
    return if (err < 1e-6 && worst < 0.05 && rms < 0.01) "Self-check passed" else "Self-check FAILED: turn %.2e, numbers %.3f, fit %.3f".format(err, worst, rms)
}
