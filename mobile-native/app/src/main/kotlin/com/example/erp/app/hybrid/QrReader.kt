package com.example.erp.app.hybrid

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.UseCase
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.app.Look
import com.example.erp.app.MainButton
import com.example.erp.app.Notice
import com.example.erp.app.OutlineButton
import com.example.erp.app.Status
import com.example.erp.app.StatusKind
import com.example.erp.app.keyField
import com.example.erp.core.hybrid.HybridWords
import com.google.zxing.BinaryBitmap
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.Reader
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.multi.MultipleBarcodeReader
import com.google.zxing.multi.qrcode.QRCodeMultiReader
import com.google.zxing.qrcode.QRCodeReader
import java.util.concurrent.ExecutionException
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

private const val TAG = "QrReader"

/** The reader's fixed words. */
internal object QrWords {
    const val POINT = "Point the camera at the code on the computer."
    const val CAMERA_REFUSED = "The camera is not allowed for this app, so the code cannot be scanned. Allow the camera in the app's settings."
    const val ASKING = "Asking for the camera."
    const val NOT_OPENED = "The camera could not be opened."
    const val NO_REAR = "This phone has no rear camera."

    // S6 (approved 8 Dec): two different sign-in codes in one frame.
    const val ONE_CODE = "Keep only one QR code in front of the camera."
}

/** [readQr]'s answer for two different codes of the kind meant (sign-in codes) in one frame: not a code, never handed on (no `FIDO:/` start). */
internal const val TWO_SIGN_IN_CODES = "two sign-in codes"

/**
 * The text of a QR code in one camera frame's brightness plane ([luminance], [rowStride] bytes a row), or null when
 * the frame holds none, or a damaged one. ZXing core's QR reader only ([reader]: the tests hand in their own): no other
 * kind of code is read. A fault inside the reader on a crafted code (a runtime exception) gives null too and is logged
 * by its class name only: the analysis thread must never take the app down.
 *
 * For about one code in a hundred the reader's finder takes a wrong three of the corner marks (a look-alike in the
 * code's own pattern, at any size: the same code fails in every frame), so every frame is read once more by ZXing's
 * multi-code QR reader, which tries every three it found ([QrReaderTest]: such codes, read back). Of all the codes
 * read, a sign-in code is handed on only when it is the one sign-in code in the frame: two different ones give
 * [TWO_SIGN_IN_CODES] (the screen says [QrWords.ONE_CODE]), never a guess between them; a sign-in code beside another
 * code still counts. Without a sign-in code, the other code is handed on (so the screen can say it is not one). A
 * fault inside either reader ([multi]: the tests hand in their own) gives null, as for [reader].
 * [takes] (P364): the kind of code meant, in place of a sign-in code; the same rules for it.
 */
internal fun readQr(
    luminance: ByteArray,
    rowStride: Int,
    width: Int,
    height: Int,
    reader: Reader = QRCodeReader(),
    multi: MultipleBarcodeReader = QRCodeMultiReader(),
    takes: (String) -> Boolean = ::isSignInCode,
): String? = try {
    val frame = BinaryBitmap(HybridBinarizer(PlanarYUVLuminanceSource(luminance, rowStride, height, 0, 0, width, height, false)))
    val first = try {
        reader.decode(frame).text
    } catch (e: ReaderException) {
        null
    }
    // ponytail: two passes on every frame; one pass of the multi reader alone if the phone runs hot.
    val more = try {
        multi.decodeMultiple(frame).map { it.text }
    } catch (e: ReaderException) {
        emptyList()
    }
    val read = (listOfNotNull(first) + more).distinct()
    val meant = read.filter(takes)
    when (meant.size) {
        0 -> read.firstOrNull()
        1 -> meant.single()
        else -> TWO_SIGN_IN_CODES
    }
} catch (e: ReaderException) {
    null // no code in this frame, or one that does not decode: the next frame is read
} catch (e: RuntimeException) {
    Log.w(TAG, "the QR reader failed on a frame: ${e.javaClass.simpleName}")
    null
}

/** Only a computer's hybrid sign-in code (`FIDO:/`, as core `Hybrid.parseQr` takes it) leaves the reader. */
internal fun isSignInCode(text: String): Boolean = text.startsWith("FIDO:/", ignoreCase = true)

private fun cameraAllowed(context: Context) = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

/**
 * [HybridRoute.reader]: the computer's code read on the app's own CameraX (the rear camera, a preview and the analysis
 * of each frame's brightness, never a photo: nothing is saved). The camera is asked for as the in-app camera asks it
 * (`FaceCamera`). Only a `FIDO:/` code is handed on ([onRead], once); any other code shows [HybridWords.NOT_A_CODE],
 * two sign-in codes at once [QrWords.ONE_CODE], and reading goes on. Back, or leaving the screen, stops the camera and
 * hands on null.
 *
 * P364: the admin's change from the computer is read here too, with its own [takes] and [notTaken]; the sign-in's codes
 * are then the ones refused, and nothing of the sign-in runs.
 */
@Composable
internal fun QrScanner(onRead: (String?) -> Unit, takes: (String) -> Boolean = ::isSignInCode, notTaken: String = HybridWords.NOT_A_CODE) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(cameraAllowed(context)) }
    var refused by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        allowed = granted
        refused = !granted
    }
    LaunchedEffect(Unit) { if (!allowed) ask.launch(Manifest.permission.CAMERA) }
    // Back from the phone's settings: allowed there is allowed here at once.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { if (cameraAllowed(context)) allowed = true }
    BackHandler { onRead(null) }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            when {
                allowed -> Finder(onRead, takes, notTaken)
                refused -> {
                    Notice(StatusKind.WARN, QrWords.CAMERA_REFUSED)
                    MainButton(ComputerWords.APP_SETTINGS, {
                        context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    })
                }
                else -> Status(StatusKind.WAIT, QrWords.ASKING)
            }
            OutlineButton(ComputerWords.BACK, { onRead(null) })
        }
    }
}

@Composable
private fun Finder(onRead: (String?) -> Unit, takes: (String) -> Boolean, notTaken: String) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    var line by remember { mutableStateOf(QrWords.POINT) }
    // Why the last code read was not taken (another code, or two sign-in codes); null until one was refused.
    var refused by remember { mutableStateOf<String?>(null) }
    // False once a code was handed on or the screen is left: every late frame then changes nothing.
    val alive = remember { AtomicBoolean(true) }
    val main = remember { Handler(Looper.getMainLooper()) }
    val worker = remember { Executors.newSingleThreadExecutor() }
    val view = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER } }
    DisposableEffect(Unit) {
        val future = ProcessCameraProvider.getInstance(context)
        var bound = emptyArray<UseCase>()
        future.addListener({
            if (!alive.get()) return@addListener
            val provider = try {
                future.get()
            } catch (e: ExecutionException) {
                Log.w(TAG, "the camera did not start: ${e.javaClass.simpleName}")
                line = QrWords.NOT_OPENED
                return@addListener
            }
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            // The default format (YUV 420): its first plane is the brightness, one byte a pixel.
            val analysis = ImageAnalysis.Builder().setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
            analysis.setAnalyzer(worker) { proxy ->
                val text = proxy.use {
                    if (!alive.get()) return@use null
                    val plane = it.planes[0]
                    val bytes = ByteArray(plane.rowStride * it.height)
                    plane.buffer.let { b -> b.get(bytes, 0, minOf(b.remaining(), bytes.size)) }
                    readQr(bytes, plane.rowStride, it.width, it.height, takes = takes)
                } ?: return@setAnalyzer
                main.post {
                    when {
                        !takes(text) -> if (alive.get()) refused = if (text == TWO_SIGN_IN_CODES) QrWords.ONE_CODE else notTaken
                        alive.compareAndSet(true, false) -> onRead(text)
                    }
                }
            }
            try {
                provider.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                bound = arrayOf(preview, analysis)
            } catch (e: IllegalArgumentException) {
                line = QrWords.NO_REAR
            } catch (e: IllegalStateException) {
                Log.w(TAG, "the camera did not open: ${e.javaClass.simpleName}")
                line = QrWords.NOT_OPENED
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            alive.set(false)
            if (future.isDone && bound.isNotEmpty()) {
                try {
                    future.get().unbind(*bound) // only the reader's own: never another screen's camera
                } catch (e: ExecutionException) {
                    Log.i(TAG, "no camera to stop: ${e.javaClass.simpleName}")
                }
            }
            worker.shutdown()
        }
    }
    AndroidView({ view }, Modifier.fillMaxWidth().aspectRatio(1f).keyField())
    Status(StatusKind.WAIT, line)
    refused?.let { Notice(StatusKind.WARN, it) }
}
