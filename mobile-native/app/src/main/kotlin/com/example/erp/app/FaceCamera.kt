package com.example.erp.app

import com.example.erp.face.LANDMARKER
import com.example.erp.face.LANDMARKER_SHA256
import com.example.erp.face.pinnedModel
import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Matrix
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Base64
import android.util.Size
import android.view.WindowManager
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.CameraState
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.DialogWindowProvider
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.core.graphics.scale
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.example.erp.core.Attendance
import com.example.erp.core.Cue
import com.example.erp.core.CueJudge
import com.example.erp.core.FaceBox
import com.example.erp.core.FrameFacts
import com.example.erp.core.PairShot
import com.example.erp.core.PhotoCheck
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.core.Delegate
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.facelandmarker.FaceLandmarker
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.hypot

/**
 * The in-app camera (face plan of 30 November 2026, piece F-1): the photo is taken by itself, with no button (MD,
 * cleanup 2.47), once the rule of `core` `PhotoCheck` says the frame is good (one face, its size, the middle, the
 * light, sharp, three frames in a row). The check is made on the frames just before the shot, so a scene that changes in that moment can still slip through;
 * the server checks again. In the dark the screen lights the face (selfie) or the torch goes on (worker).
 * The photo is taken in memory only (never a file, never the gallery), made at most [PHOTO_SIDE] px and handed on as
 * a data URL. [selfie]: the front camera. [onDone] gets the photo, or null when the person gave up.
 * [cue] (P172, O30): the check-in's step. Here, without the face files, the photo can be taken only while `core`
 * `CueJudge`'s pass holds: the step was seen, the same face has stayed in view without a break since (no frame
 * without it or with a second face, no jump, the same size and eye gap as before the step), and at most
 * `CueJudge.HOLD_MS` have passed; otherwise the step starts again. The photo is taken after the step, for that same
 * pass only (its `passedAt` token, review SF2), and the photo itself is read once more: exactly one face, where and as
 * big as in the last judged frame (SF1); otherwise "The step was not seen" and nothing is handed on. (With the face
 * files `FaceCheck` and the trial's session run instead: there the photo comes from the reading before the step, and
 * the last straight-on reading after it must be the same face.)
 * [pair] (the re-key, P172; default off, so the check-in is as before): two photos for [cue]. The first by itself,
 * only while one face looks straight on (`PairShot.straight`, read again on the photo itself); then the cue is said, a
 * fresh `CueJudge` judges the turn, and the second photo is taken by itself once for each pass, with every check of
 * [cue] above (SF1, SF2). [onPair] gets both, unmirrored as the camera took them; [onDone] gets null on Back only.
 */
@Composable
fun FaceCamera(selfie: Boolean, cue: Cue? = null, pair: Boolean = false, onPair: (String, String) -> Unit = { _, _ -> }, onDone: (String?) -> Unit) =
    CameraAllowed({ onDone(null) }) { Viewfinder(selfie, cue, pair, onPair, onDone) }

/** [content] once the camera is allowed for the app: asked for first; refused, the way to the app's settings and [onBack]. */
@Composable
internal fun CameraAllowed(onBack: () -> Unit, content: @Composable () -> Unit) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) }
    var refused by remember { mutableStateOf(false) }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        allowed = granted
        refused = !granted
    }
    LaunchedEffect(Unit) { if (!allowed) ask.launch(Manifest.permission.CAMERA) }
    // Back from the phone's settings: allowed there is allowed here at once.
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) allowed = true
    }
    Box(Modifier.fillMaxSize().background(Look.Ground).systemBarsPadding()) {
        when {
            allowed -> content()
            refused -> Column(Modifier.padding(Look.Gap).widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Notice(StatusKind.WARN, "The camera is not allowed for this app, so no photo can be taken. Allow the camera in the app's settings.")
                MainButton("Open the app's settings", {
                    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                })
                OutlineButton("Back", onBack)
            }
            else -> Status(StatusKind.WAIT, "Asking for the camera.", Modifier.padding(Look.Gap))
        }
    }
}

@Composable
private fun Viewfinder(selfie: Boolean, cue: Cue?, pair: Boolean, onPair: (String, String) -> Unit, onDone: (String?) -> Unit) {
    val context = LocalContext.current
    // The dialog's own window carries the screen light; the activity's only where there is no dialog.
    val window = (LocalView.current.parent as? DialogWindowProvider)?.window ?: LocalActivity.current?.window
    val owner = LocalLifecycleOwner.current
    var line by remember { mutableStateOf("Starting the camera.") }
    var ready by remember { mutableStateOf(false) }
    var lit by remember { mutableStateOf(false) }
    var taking by remember { mutableStateOf(false) }
    // O30: the photo was refused for the step; said until the step is seen again (not overwritten by the next frame).
    var missed by remember { mutableStateOf(false) }
    // A photo that failed (could not be taken or used, or not straight on): said above the frame's words until the
    // next photo is taken, as [missed] is.
    var failure by remember { mutableStateOf<String?>(null) }
    // False once the screen is left: every late frame and photo then changes nothing and answers nothing.
    val alive = remember { AtomicBoolean(true) }
    // The rear camera's torch, where the phone has one; the screen is always there for a selfie.
    var canLight by remember { mutableStateOf(selfie) }
    val main = remember { Handler(Looper.getMainLooper()) }
    // One thread for the face finder and the photo; it is closed with the camera.
    val worker = remember { Executors.newSingleThreadExecutor() }
    val finder = remember { FaceFinder(context) }
    // O30: judged on the face finder's thread; read on the main thread. In [pair] mode none until the straight photo.
    val judges = remember(cue) { AtomicReference(if (pair) null else cue?.let { CueJudge(it) }) }
    /**
     * The step not seen ([missed]: after a pass that failed). The words by the mode, never by text: the re-key has no
     * "check in", and while its judge has no straight start ([started] false) it first asks for one.
     */
    fun notSeen(missed: Boolean, started: Boolean): String = when {
        !pair -> if (missed) Attendance.STEP_NOT_SEEN + "\n" + cue!!.say else cue!!.say
        else -> PairShot.notSeen(cue!!.say, missed, started)
    }

    // The re-key's straight photo (memory only), and the automatic shots: one per pass of a step, else one each time
    // the frame turns good (cleanup 2.47: no button anywhere).
    var first by remember { mutableStateOf<String?>(null) }
    val shots = remember { PairShot() }
    var autoShot by remember { mutableIntStateOf(0) }
    val view = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER } }
    val shot = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
            .setResolutionSelector(ResolutionSelector.Builder().setResolutionStrategy(ResolutionStrategy(Size(PHOTO_SIDE, PHOTO_SIDE * 3 / 4), ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER)).build())
            .build()
    }
    var control by remember { mutableStateOf<androidx.camera.core.CameraControl?>(null) }

    // The light, once the room is dark (P7): the screen at full brightness for a selfie, the torch for a worker.
    fun light() {
        if (!lit) return
        if (selfie) window?.let { it.attributes = it.attributes.apply { screenBrightness = 1f } }
        else control?.enableTorch(true)
    }

    DisposableEffect(selfie) {
        val future = ProcessCameraProvider.getInstance(context)
        var steady = PhotoCheck.Steady()
        future.addListener({
            if (!alive.get()) return@addListener
            val provider = runCatching { future.get() }.getOrElse {
                line = "The camera could not be opened."
                return@addListener
            }
            val preview = Preview.Builder().build().also { it.setSurfaceProvider(view.surfaceProvider) }
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .build()
            analysis.setAnalyzer(worker) { proxy ->
                val judge = judges.get()
                if (!alive.get()) {
                    proxy.close()
                    return@setAnalyzer
                }
                val picture = runCatching { upright(proxy) }.getOrNull()
                proxy.close()
                val frame = picture?.let { runCatching { finder.look(it) }.onFailure { _ -> it.recycle() }.getOrNull() }
                if (frame == null) {
                    // O30: a frame that could not be read is a break after the step's pass (review nit).
                    judge?.frame(0, 0.0, 0.5, SystemClock.elapsedRealtime(), null)
                    // The face finder could not start on this phone: said once, never a silent wait.
                    if (finder.failed) main.post { if (alive.get()) line = "The face check could not start on this phone. Go back and mark by hand." }
                    return@setAnalyzer
                }
                val (facts, overall) = frame.facts to frame.overall
                // RK-S8: the re-key judges on the server's own measure; the check-in keeps its own.
                val stepSeen = judge?.frame(facts.faces, frame.blink, if (pair) frame.rekeyTurn else frame.turn, SystemClock.elapsedRealtime(), frame.box) ?: true
                val started = judge?.started ?: true
                val straightNow = PairShot.straight(facts.faces, frame.rekeyTurn)
                // No light to put on (a rear camera without a torch): the darker limit never applies.
                steady = steady.next(facts, overall, canLight)
                val problem = PhotoCheck.problem(facts, steady.lit)
                val now = steady
                main.post {
                    if (!alive.get()) return@post
                    // Pair mode: before the straight photo no step is judged; after it, a frame read before the turn's
                    // judge existed says nothing.
                    val straightPhase = pair && first == null
                    if (pair && !straightPhase && judge == null) return@post
                    ready = now.ready && stepSeen && (!straightPhase || straightNow)
                    if (stepSeen) missed = false
                    val words = when {
                        !stepSeen -> notSeen(missed, started)
                        problem != null -> problem
                        straightPhase && !straightNow -> LOOK_STRAIGHT
                        now.ready -> when {
                            pair && !straightPhase -> "Turn seen. Hold still."
                            cue != null && !straightPhase -> "Step seen. Hold still."
                            else -> "Good. Hold still."
                        }
                        else -> "Hold still."
                    }
                    line = failure?.let { it + "\n" + words } ?: words
                    if (now.lit && !lit) lit = true
                    // Taken by itself (core PairShot.auto, RK25): with a step once per pass; without one when the frame
                    // turns good, and not within the pause after a failed photo.
                    if (shots.auto(ready, taking, judge != null, judge?.passedAt, SystemClock.elapsedRealtime())) autoShot++
                }
            }
            try {
                provider.unbindAll()
                val camera = provider.bindToLifecycle(owner, if (selfie) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis, shot)
                control = camera.cameraControl
                canLight = selfie || camera.cameraInfo.hasFlashUnit()
                // The camera closes in the background and its torch with it: when it is open again, so is the light.
                camera.cameraInfo.cameraState.observe(owner) { state -> if (state.type == CameraState.Type.OPEN) light() }
                line = "Look at the camera."
            } catch (e: IllegalArgumentException) {
                line = if (selfie) "This phone has no front camera." else "This phone has no rear camera."
            } catch (e: IllegalStateException) {
                line = "The camera could not be opened."
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            alive.set(false)
            first = null // the re-key's straight photo goes with the camera
            if (future.isDone) runCatching { future.get().unbindAll() }
            worker.execute { finder.close() }
            worker.shutdown()
            window?.let { it.attributes = it.attributes.apply { screenBrightness = WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE } }
        }
    }
    LaunchedEffect(lit, control) { light() }

    /** A failed photo: its words stay, and the next is taken by itself only after the pause (RK25). */
    fun failed(words: String) {
        failure = words
        line = words
        shots.failed(SystemClock.elapsedRealtime())
    }

    fun take() {
        if (!ready || taking) return
        val judge = judges.get()
        val straightShot = pair && first == null
        // O30, SF2: the pass this photo belongs to; the photo is used only while that same pass still holds.
        val token = judge?.passedAt
        if (judge != null && (token == null || !judge.holds(SystemClock.elapsedRealtime(), token))) {
            missed = true
            line = notSeen(true, judge.started)
            return
        }
        taking = true
        failure = null
        line = "Taking the photo."
        shot.takePicture(worker, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                val picture = runCatching { upright(image) }.getOrNull()
                image.close()
                // SF1: the photo itself, read on the judge's own thread: exactly one face, the same as just before. A
                // copy at the analysis frames' width (boxes are fractions of the width), so a small phone has the room.
                val stillSeen = judge == null || picture != null && judge.still(
                    runCatching { picture.scale(STILL_SIDE, maxOf(1, STILL_SIDE * picture.height / picture.width)).let { if (it === picture) picture.copy(Bitmap.Config.ARGB_8888, false) else it } }
                        .getOrNull()?.let { small -> runCatching { finder.look(small).box }.onFailure { small.recycle() }.getOrNull() },
                )
                // The re-key's photos read once more on the photo itself: the straight one straight on, the turned one
                // turned to the side asked (a turn that came back straight is never sent and costs no daily try).
                val again = if (pair && picture != null) stillCopy(picture)?.let { small -> runCatching { finder.look(small) }.onFailure { small.recycle() }.getOrNull() } else null
                val straightSeen = !straightShot || again != null && PairShot.straight(again.facts.faces, again.rekeyTurn)
                val turnedSeen = !pair || straightShot || again != null && PairShot.turned(cue!!, again.facts.faces, again.rekeyTurn)
                val photo = picture?.let { runCatching { dataUrl(it) }.getOrNull() }
                main.post {
                    if (!alive.get()) return@post // left meanwhile: the photo goes nowhere
                    taking = false
                    when {
                        // O30: another face, a swap, or the pass ended or was replaced while the photo was taken.
                        judge != null && !judge.photoFits(stillSeen, token, SystemClock.elapsedRealtime()) -> {
                            missed = true
                            line = notSeen(true, judge.started)
                        }
                        photo == null -> failed("The photo could not be used. Look at the camera again.")
                        straightShot && !straightSeen -> failed(NOT_STRAIGHT)
                        // Not turned on the photo itself: the step starts again and waits for a new pass.
                        !turnedSeen -> {
                            missed = true
                            judges.set(PairShot.judge(cue!!))
                            line = notSeen(true, false)
                        }
                        straightShot -> {
                            first = photo
                            ready = false
                            judges.set(PairShot.judge(cue!!))
                            line = cue.say
                        }
                        pair -> first?.let { onPair(it, photo) }
                        else -> onDone(photo)
                    }
                }
            }

            override fun onError(exception: ImageCaptureException) {
                main.post {
                    if (!alive.get()) return@post
                    taking = false
                    failed("The photo could not be taken. Look at the camera again.")
                }
            }
        })
    }

    Column(Modifier.fillMaxSize().padding(Look.Gap), verticalArrangement = Arrangement.spacedBy(12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Text(if (selfie) "Your photo" else "The worker's photo", style = MaterialTheme.typography.headlineMedium, color = Look.Ink)
        // The screen light for a selfie in the dark: a white ring round the picture.
        val ring = if (lit && selfie) Modifier.border(24.dp, Look.ScreenLight, CircleShape) else Modifier
        Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
            Box(Modifier.fillMaxWidth().aspectRatio(0.75f).then(ring).semantics { contentDescription = "Camera" }) {
                AndroidView({ view }, Modifier.fillMaxSize())
            }
        }
        Status(if (ready) StatusKind.OK else StatusKind.WAIT, line)
        // No "Take the photo" button (MD, cleanup 2.47): the photo is taken by itself when the frame is good.
        OutlineButton("Back", { onDone(null) })
    }
    LaunchedEffect(autoShot) { if (autoShot > 0) take() }
}

/**
 * The re-key's camera (P172): [FaceCamera]'s pair mode for [cue], the front camera, as a full-screen dialog of its own
 * that no screenshot or recent-apps picture shows (as every camera of the app). [onPair] gets both photos; Back,
 * or a tap beside it, [onBack].
 */
@Composable
fun PairCamera(cue: Cue, onPair: (String, String) -> Unit, onBack: () -> Unit) {
    androidx.compose.ui.window.Dialog(
        onDismissRequest = onBack,
        properties = androidx.compose.ui.window.DialogProperties(
            usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = androidx.compose.ui.window.SecureFlagPolicy.SecureOn,
        ),
    ) {
        FaceCamera(selfie = true, cue = cue, pair = true, onPair = onPair) { if (it == null) onBack() }
    }
}

private const val LOOK_STRAIGHT = "Look straight at the camera."

private const val NOT_STRAIGHT = "The first photo was not straight on. Look straight at the camera."

/** A copy of [picture] at the analysis frames' width, to read the photo itself again; null when it cannot be made. */
private fun stillCopy(picture: Bitmap): Bitmap? =
    runCatching { picture.scale(STILL_SIDE, maxOf(1, STILL_SIDE * picture.height / picture.width)).let { if (it === picture) picture.copy(Bitmap.Config.ARGB_8888, false) else it } }.getOrNull()

/** The longest side of a photo that is sent: the setting `photo_max_side_px` (S2; 1280 by default, 640 to 1920). */
internal val PHOTO_SIDE: Int get() = SettingsInUse.now.photoMaxSidePx

/** The width the photo is judged at for the step (SF1): the analysis frames' 640. */
private const val STILL_SIDE = 640

/** A camera picture turned upright. */
internal fun upright(image: ImageProxy): Bitmap {
    val raw = image.toBitmap()
    val turn = image.imageInfo.rotationDegrees
    if (turn == 0) return raw
    return Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, Matrix().apply { postRotate(turn.toFloat()) }, true).also { if (it !== raw) raw.recycle() }
}

/** The photo at most [PHOTO_SIDE] px as `data:image/jpeg;base64,...`. */
internal fun dataUrl(photo: Bitmap): String {
    val (w, h) = com.example.erp.core.PhotoCheck.fit(photo.width, photo.height, PHOTO_SIDE)
    val sized = if (w < photo.width) photo.scale(w, h) else photo
    val out = ByteArrayOutputStream()
    sized.compress(Bitmap.CompressFormat.JPEG, 85, out)
    if (sized !== photo) sized.recycle()
    photo.recycle()
    return "data:image/jpeg;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
}

/**
 * MediaPipe's face finder (Face Landmarker, its model in the app's assets): how many faces, where, and how far apart
 * the eyes are; the face area's brightness and sharpness from its grey values. The graphics chip where it works,
 * else the main processor. Used on one thread only.
 */
private class FaceFinder(context: Context) {
    private val app = context.applicationContext
    private var marker: FaceLandmarker? = null
    private var last = 0L
    private var shut = false

    /** True when neither the graphics chip nor the main processor could start the face finder. */
    @Volatile
    var failed = false
        private set

    private fun make(delegate: Delegate): FaceLandmarker = FaceLandmarker.createFromOptions(
        app,
        FaceLandmarker.FaceLandmarkerOptions.builder()
            .setBaseOptions(BaseOptions.builder().setModelAssetBuffer(pinnedModel(app, LANDMARKER, LANDMARKER_SHA256)).setDelegate(delegate).build())
            .setRunningMode(RunningMode.VIDEO)
            .setNumFaces(2)
            .setOutputFaceBlendshapes(true) // the blink of the check-in's step (O30)
            .build(),
    )

    /** One frame: its facts, its overall brightness, and for the step (O30) the blink score and the head's turn. */
    class Seen(val facts: FrameFacts, val overall: Double, val blink: Double = 0.0, val turn: Double = 0.5, val box: FaceBox? = null, val rekeyTurn: Double = Double.NaN)

    /** The frame's facts and its overall brightness (for the light). The frame is recycled. */
    fun look(frame: Bitmap): Seen {
        check(!shut && !failed) { "the face finder is closed or could not start" }
        val found = marker ?: (runCatching { make(Delegate.GPU) }.getOrNull() ?: runCatching { make(Delegate.CPU) }.getOrElse { failed = true; throw it }).also { marker = it }
        val stamp = maxOf(SystemClock.uptimeMillis(), last + 1).also { last = it }
        val result = found.detectForVideo(BitmapImageBuilder(frame).build(), stamp)
        val overall = PhotoCheck.brightness(grey(frame.scale(32, 24)))
        val faces = result.faceLandmarks()
        if (faces.size != 1) return Seen(FrameFacts(faces.size).also { frame.recycle() }, overall)
        val points = faces[0]
        val w = frame.width
        val h = frame.height
        val xs = points.map { it.x() * w }
        val ys = points.map { it.y() * h }
        val left = xs.min().toInt().coerceIn(0, w - 2)
        val top = ys.min().toInt().coerceIn(0, h - 2)
        val right = xs.max().toInt().coerceIn(left + 1, w)
        val bottom = ys.max().toInt().coerceIn(top + 1, h)
        val face = Bitmap.createBitmap(frame, left, top, right - left, bottom - top)
        val small = face.scale(160, maxOf(1, 160 * face.height / face.width))
        if (face !== small && face !== frame) face.recycle()
        val smallWidth = small.width
        val smallHeight = small.height
        val values = grey(small)
        val facts = FrameFacts(
            faces = 1,
            // MediaPipe's points 33 and 263: the outer corners of the two eyes.
            eyeGap = hypot((xs[33] - xs[263]).toDouble(), (ys[33] - ys[263]).toDouble()) / w,
            centreX = (left + right) / 2.0 / w,
            centreY = (top + bottom) / 2.0 / h,
            brightness = PhotoCheck.brightness(values),
            sharpness = PhotoCheck.sharpness(values, smallWidth, smallHeight),
        )
        frame.recycle()
        // As the face trial measures them: the larger eye's blink score, and the nose tip (1) between the face's
        // sides (234, 454), 0.5 straight on.
        val shapes = result.faceBlendshapes().orElse(null)?.getOrNull(0)?.associate { it.categoryName() to it.score() }.orEmpty()
        val blink = maxOf(shapes["eyeBlinkLeft"] ?: 0f, shapes["eyeBlinkRight"] ?: 0f).toDouble()
        val sides = (xs[454] - xs[234]).toDouble()
        val turn = if (kotlin.math.abs(sides) > 1) (xs[1] - xs[234]) / sides else 0.5
        // O30: the face's box and eye gap, all in fractions of the frame's width, so a jump is measured alike both ways.
        val box = FaceBox((left + right) / 2.0 / w, (top + bottom) / 2.0 / w, (right - left).toDouble() / w, facts.eyeGap)
        // RK-S8: the server's measure for the re-key: the eyes' centres (corners 33 and 133, 263 and 362) and the nose tip (1).
        val rekeyTurn = PairShot.measure((xs[33] + xs[133]) / 2.0, (ys[33] + ys[133]) / 2.0, (xs[263] + xs[362]) / 2.0, (ys[263] + ys[362]) / 2.0, xs[1].toDouble(), ys[1].toDouble())
        return Seen(facts, overall, blink, turn, box, rekeyTurn)
    }

    fun close() {
        shut = true
        marker?.close()
        marker = null
    }

    /** The grey values of a picture, which is recycled. */
    private fun grey(picture: Bitmap): IntArray {
        val pixels = IntArray(picture.width * picture.height)
        picture.getPixels(pixels, 0, picture.width, 0, 0, picture.width, picture.height)
        picture.recycle()
        return IntArray(pixels.size) { i ->
            val c = pixels[i]
            ((c shr 16 and 0xff) * 299 + (c shr 8 and 0xff) * 587 + (c and 0xff) * 114) / 1000
        }
    }
}
