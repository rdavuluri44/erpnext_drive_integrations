package com.example.erp.face

import androidx.core.graphics.get
import androidx.core.graphics.scale
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.hardware.camera2.CameraCharacteristics
import android.os.SystemClock
import android.view.Window
import android.view.WindowManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.OptIn
import androidx.camera.camera2.interop.Camera2CameraInfo
import androidx.camera.camera2.interop.ExperimentalCamera2Interop
import androidx.camera.core.AspectRatio
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.app.Look
import com.example.erp.app.TopBar
import com.example.erp.app.buzzNo
import com.example.erp.app.color
import com.example.erp.core.CameraLook
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/*
 * The face trial's screens, copied from its `MainActivity` (MD, 1 Dec 2026: "exactly like the face trial"). Changed
 * only where an activity's own parts were used: the window, the lifecycle and the preferences come from the screen
 * that shows them; the camera, its provider and the light belong to one capture ([CameraHold]).
 */

/** The camera is not allowed: said, with the way to the phone's settings and the way back. */
@Composable
private fun NoCamera(onClose: () -> Unit) {
    val context = LocalContext.current
    BackHandler { onClose() }
    Column(Modifier.fillMaxSize().background(Look.Ground).padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Text("The camera is not allowed", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Look.Ink)
        Text("The face check needs the camera. Allow the camera for this app in the phone's settings, then come back.", fontSize = 17.sp, color = Look.Ink)
        Button(onClick = {
            context.startActivity(
                android.content.Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.fromParts("package", context.packageName, null))
                    .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        }, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Open the app's settings", fontSize = 18.sp) }
        OutlinedButton(onClick = onClose, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Back", fontSize = 18.sp) }
    }
}

/** True when the camera may be used; asked at the first start, read again on every return (the trial's audit T-M8). */
@Composable
internal fun rememberCameraAllowed(): Boolean {
    val context = LocalContext.current
    fun now() = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
    var allowed by remember { mutableStateOf(now()) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = it }
    LaunchedEffect(Unit) { if (!allowed) ask.launch(Manifest.permission.CAMERA) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { allowed = now() }
    return allowed
}

/** The camera, its provider and the light of one capture (the trial's activity fields). */
class CameraHold {
    @Volatile
    var camera: Camera? = null
    var provider: ProcessCameraProvider? = null

    /** True once the picture was dark for a moment: the phone then adds light until the check ends. */
    val light = MutableStateFlow(false)
}

/**
 * The capture screen of the trial, as it is: the guide ring over the round camera window, the bottom panel with the
 * sentence, the step and Cancel, the result card with Again and Done. [failed] draws what follows a live check that
 * was not recognised (the trial's "Whose check was this?").
 */
@Composable
fun FaceCapture(
    s: Session, front: Boolean, onClose: () -> Unit, onAgain: () -> Unit, failed: @Composable (FloatArray) -> Unit,
    // The result card's content, for the screens that decide what a result means (check-in, team marking; plan of
    // 1 Dec). Null: the trial's own card.
    card: (@Composable (Result) -> Unit)? = null,
    // With [card]: what the caller decided (accepted, refused, or not yet), shown by the ring, the vibration and the
    // panel instead of the session's own title, which may name a label the caller's rules overrule (second review,
    // 1 Dec: another person's ID and a green tick showed before "Not accepted").
    outcome: Boolean? = null,
    outcomeText: String? = null,
    // b136: drawn under the step line in the panel's ink (the check-in's slim time line and the sound-off line).
    below: (@Composable (Color) -> Unit)? = null,
) {
    val context = LocalContext.current
    // The camera asked for here, so every capture asks (second review, 1 Dec: check-in and team marking never did).
    if (!rememberCameraAllowed()) {
        NoCamera(onClose)
        return
    }
    com.example.erp.app.CaptureOpen()
    val owner = LocalLifecycleOwner.current
    val view = LocalView.current
    // A dialog's own window carries the light and the screen-on flag; the activity's only where there is no dialog.
    val window: Window? = (view.parent as? DialogWindowProvider)?.window ?: LocalActivity.current?.window
    val hold = remember(s) { CameraHold() }
    val ui by s.ui.collectAsState()
    val lit by hold.light.collectAsState()
    val glow = lit && front // the screen itself is the light for the front camera
    BackHandler { onClose() }
    DisposableEffect(s) {
        window?.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        onDispose {
            window?.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            window?.let { it.attributes = it.attributes.apply { screenBrightness = WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE } }
            s.cancel()
            hold.camera?.cameraControl?.enableTorch(false)
            hold.camera?.cameraControl?.setExposureCompensationIndex(0)
            hold.light.value = false
            hold.provider?.unbindAll()
        }
    }
    LaunchedEffect(glow) {
        window?.let {
            it.attributes = it.attributes.apply { screenBrightness = if (glow) 1f else WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE }
        }
    }
    val guide by s.guide.collectAsState()
    val reduced = remember { android.provider.Settings.Global.getFloat(context.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
    val dark = !front && !glow // the rear camera: a dark, calm ground; the front: a light one, which also lights the face
    var showCard by remember { mutableStateOf(false) }
    LaunchedEffect(guide.done.size) {
        if (guide.done.isNotEmpty()) view.performHapticFeedback(android.view.HapticFeedbackConstants.CLOCK_TICK)
    }
    val ok = if (card != null) outcome else ui.result?.ok
    LaunchedEffect(ui.result, ok) {
        if (ui.result == null) return@LaunchedEffect
        if (ok == true) view.performHapticFeedback(if (android.os.Build.VERSION.SDK_INT >= 30) android.view.HapticFeedbackConstants.CONFIRM else android.view.HapticFeedbackConstants.LONG_PRESS)
        // A failed face check buzzes like every other refusal (MD, 1 Dec: "2 b"); the ring and the voice stay as in the trial.
        if (ok == false) buzzNo(view)
        kotlinx.coroutines.delay(if (ok == true && !reduced) 1300 else 300) // the tick draws itself first
        showCard = true
    }
    // The capture's own pairs follow the camera, not the look (core CameraLook, held to 10:1 in LookTest).
    Box(Modifier.fillMaxSize().background(if (glow) Look.ScreenLight else if (dark) CameraLook.DARK_GROUND.color else CameraLook.LIGHT_GROUND.color)) {
        Box(Modifier.fillMaxSize().padding(bottom = 190.dp)) {
            FaceGuide(guide, front, if (ui.result == null) null else ok, dark, reduced) {
                AndroidView(
                    factory = { ctx ->
                        PreviewView(ctx).also {
                            it.implementationMode = PreviewView.ImplementationMode.COMPATIBLE // so the round window can clip it
                            startCamera(ctx, owner, it, front, s, hold)
                        }
                    },
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
        val ink = if (dark) CameraLook.INK_ON_DARK.color else CameraLook.INK_ON_LIGHT.color
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(if (dark) CameraLook.DARK_GROUND.color.copy(alpha = 0.9f) else CameraLook.LIGHT_PANEL.color).padding(20.dp)) {
            Text(if (card != null && ui.result != null) outcomeText ?: "Checking" else ui.text, color = ink, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            Text(
                stepLine(ui.step, ui.steps, if (s.register) "Registration of ${s.label}" else "Attendance check · ${s.tag}") +
                    if (lit) lightNote(s.light) else "",
                color = if (dark) CameraLook.MUTED_ON_DARK.color else CameraLook.MUTED_ON_LIGHT.color, fontSize = 16.sp,
            )
            below?.invoke(ink)
            Spacer(Modifier.height(12.dp))
            // Its edge in the panel's ink: the look's line (black in Outdoor) vanished on the dark panel.
            OutlinedButton(onClick = onClose, modifier = Modifier.fillMaxWidth().height(56.dp), border = androidx.compose.foundation.BorderStroke(Look.LineWidth, ink)) {
                Text("Cancel", color = ink, fontSize = 18.sp)
            }
        }
        ui.result?.takeIf { showCard }?.let { r ->
            Column(
                Modifier.fillMaxSize().background(Look.Ground).verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (card != null) card(r) else {
                    Text(if (r.ok) "✓" else "✗", fontSize = 64.sp, color = if (r.ok) Look.Ok else Look.Bad)
                    Text(r.title, fontSize = 28.sp, fontWeight = FontWeight.Bold, color = if (r.ok) Look.Ok else Look.Bad)
                    for (line in r.lines) Text(line, fontSize = 17.sp, color = Look.Ink)
                    r.failedFace?.let { face -> failed(face) }
                    Button(onClick = onAgain, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Again", fontSize = 18.sp) }
                    OutlinedButton(onClick = onClose, modifier = Modifier.fillMaxWidth().height(56.dp)) { Text("Done", fontSize = 18.sp) }
                }
            }
        }
    }
}

private fun startCamera(context: Context, owner: LifecycleOwner, view: PreviewView, front: Boolean, s: Session, hold: CameraHold) {
    val future = ProcessCameraProvider.getInstance(context)
    future.addListener({
        if (s.done) return@addListener // cancelled before the camera was ready: never open it (audit T-M6)
        val p = try { future.get() } catch (t: Throwable) { s.crash(t); return@addListener }
        hold.provider = p
        val preview = Preview.Builder().setTargetAspectRatio(AspectRatio.RATIO_4_3).build()
        preview.setSurfaceProvider(view.surfaceProvider)
        val analysis = ImageAnalysis.Builder()
            .setTargetAspectRatio(AspectRatio.RATIO_4_3)
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
            .build()
        var darkFrames = 0
        analysis.setAnalyzer(FaceKit.worker) { proxy ->
            val e = FaceKit.engine
            if (e == null || s.done) {
                proxy.close()
                return@setAnalyzer
            }
            // Any error in a frame ends this session with the error on its card (audit T-H7).
            var raw: Bitmap? = null
            var bmp: Bitmap? = null
            var open = true
            try {
                val rot = proxy.imageInfo.rotationDegrees
                val w = proxy.width
                val h = proxy.height
                raw = proxy.toBitmap()
                proxy.close()
                open = false
                bmp = if (rot == 0) raw else Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, Matrix().apply { postRotate(rot.toFloat()) }, true)
                if (s.intrinsics == null) s.intrinsics = intrinsics(hold, w, h, rot)
                val level = brightness(bmp)
                if (!hold.light.value) {
                    darkFrames = if (level < 70) darkFrames + 1 else 0
                    if (darkFrames >= 5) addLight(hold, front, s)
                }
                val now = SystemClock.uptimeMillis()
                s.onFrame(e.analyse(bmp, now, level < DIM), bmp, now)
            } catch (t: Throwable) {
                s.crash(t)
            } finally {
                if (open) proxy.close()
                if (bmp != null && bmp !== raw) bmp.recycle()
                raw?.recycle()
            }
        }
        try {
            p.unbindAll()
            hold.camera = p.bindToLifecycle(owner, if (front) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
        } catch (t: Throwable) {
            s.crash(t)
        }
    }, ContextCompat.getMainExecutor(context))
}

/** The picture's average brightness (0 to 255) from a small copy: is the room too dark for the camera? */
private fun brightness(bmp: Bitmap): Double {
    val small = bmp.scale(32, 24) // filtered, as before (the KTX form lint asks for)
    var sum = 0.0
    for (y in 0 until small.height) for (x in 0 until small.width) {
        val c = small[x, y]
        sum += 0.299 * android.graphics.Color.red(c) + 0.587 * android.graphics.Color.green(c) + 0.114 * android.graphics.Color.blue(c)
    }
    val n = small.width * small.height
    if (small !== bmp) small.recycle()
    return sum / n
}

/** Dark: the screen lights the face (front camera, and the camera opens up fully) or the torch does (back camera,
 *  exposure left normal: with both, faces came out over-lit and were taken for fakes in round 2). */
private fun addLight(hold: CameraHold, front: Boolean, s: Session) {
    hold.light.value = true // asked once per check
    val c = hold.camera ?: return
    if (front) {
        s.light = "screen"
        val ex = c.cameraInfo.exposureState
        if (ex.isExposureCompensationSupported) c.cameraControl.setExposureCompensationIndex(ex.exposureCompensationRange.upper)
    } else if (c.cameraInfo.hasFlashUnit()) {
        c.cameraControl.enableTorch(true)
        s.light = "torch" // recorded only when there is a torch to turn on (audit T-M10)
    }
}

/** The lens data of the camera in use (fx, fy, cx, cy) for the upright analysis frame: kept for the 3D maths. */
@OptIn(ExperimentalCamera2Interop::class)
private fun intrinsics(hold: CameraHold, w: Int, h: Int, rot: Int): DoubleArray? {
    val c = hold.camera ?: return null
    val info = Camera2CameraInfo.from(c.cameraInfo)
    val k = info.getCameraCharacteristic(CameraCharacteristics.LENS_INTRINSIC_CALIBRATION) ?: return null
    val area = info.getCameraCharacteristic(CameraCharacteristics.SENSOR_INFO_PRE_CORRECTION_ACTIVE_ARRAY_SIZE) ?: return null
    val sc = w.toDouble() / area.width()
    val fx = k[0] * sc
    val fy = k[1] * sc
    val cx = (k[2] - area.left) * sc
    val cy = (k[3] - area.top) * sc
    return when (rot) {
        90 -> doubleArrayOf(fy, fx, h - 1 - cy, cx)
        180 -> doubleArrayOf(fx, fy, w - 1 - cx, h - 1 - cy)
        270 -> doubleArrayOf(fy, fx, cy, w - 1 - cx)
        else -> doubleArrayOf(fx, fy, cx, cy)
    }
}

/** " · failed checks n of 3": the grouped attempts the rule counts (Rules.attempts), not the single tries
 *  (plan of 1 Dec, fix 1). Empty when none failed in the last 7 days. */
internal fun failedNote(label: String, failures: List<Failure>, now: Long): String =
    Rules.attempts(Rules.recentFailures(label, failures, now)).size.let { n -> if (n > 0) " · failed checks $n of $FAILS_NEEDED" else "" }

/**
 * The panel's second line. A step count only where there is more than one step: an attendance check has one, and its
 * "Hold still (1 of 4)" already counts the frames, so "Step 1 of 1" beside it read as a second, contradicting count
 * (MD hand test, 1 Dec).
 */
internal fun stepLine(step: Int, steps: Int, what: String): String = (if (steps > 1) "Step $step of $steps · " else "") + what

/** The panel's light note from the light the session really added, so a phone without a torch never says
 *  "torch on" (plan of 1 Dec, fix 2). */
internal fun lightNote(light: String): String = when (light) {
    "torch" -> " · torch on"
    "screen" -> " · screen light on"
    else -> ""
}

/** A result title shown green: a success, which includes a registration sent to the PM (the result card's `ok`;
 *  plan of 1 Dec, fix 4). */
internal fun resultGood(title: String): Boolean =
    title.startsWith("Recognised") || title.startsWith("Registration complete") ||
        ((title.startsWith("Registration of ") || title.startsWith("Re-registration of ")) && title.endsWith(" sent to the PM for approval."))

// The app's date and time formats (S2: `date_format`, `time_format`).
private fun clock(t: Long): String = com.example.erp.core.Format.dayTime(java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(t), java.time.ZoneId.systemDefault()))
