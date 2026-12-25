package com.example.erp.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.location.LocationRequest
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.core.content.ContextCompat
import androidx.core.location.LocationCompat
import androidx.core.location.LocationManagerCompat
import com.example.erp.core.Cue
import com.example.erp.core.NoPlace
import com.example.erp.face.FaceCheck
import com.example.erp.face.FaceKit
import com.example.erp.core.PlaceRead
import java.time.LocalDateTime

/**
 * Where the phone is and a fresh photo, as the attendance screens ask for them; [settings] opens the phone's location
 * settings. [Camera] must be drawn over the screen that asked: it is the in-app camera while a photo is asked for.
 */
class PhoneSenses(val place: PlaceReader, val photo: PhotoTaker, val settings: () -> Unit, private val asking: MutableState<Ask?>) {
    /** A photo asked for: which camera, whose face (none: a photo only), and who gets the answer. */
    class Ask(
        val selfie: Boolean, val who: FaceWho? = null, val candidates: List<FaceWho> = emptyList(), val face: Boolean = false, val run: CaptureRun? = null,
        /** P172 (O30): the check-in's step, judged by the camera; the shot names it only when it was seen. */
        val cue: Cue? = null,
        /** b136 (O45-O48): the online check-in's step, asked by the camera once it holds a steady face. */
        val step: StepAsk? = null,
        /** P318 (owner and MD 20 Dec): the self check-in's camera: calm hints and its own voice rule; false elsewhere. */
        val calm: Boolean = false,
        val done: (FaceShot?) -> Unit,
    )

    /**
     * The camera as a full-screen dialog of its own: nothing below can be tapped or reached by Back or the screen
     * reader while it is open. One answer per ask: a photo that arrives after Back, or Back after a photo, changes
     * nothing (review, 30 Nov: a check-in could be sent after Back).
     */
    @Composable
    fun Camera() {
        val ask = asking.value ?: return
        val context = LocalContext.current
        // P349: a person without face work whose face files came only for the own-face hint keeps the plain camera; the
        // model then reads the photo for the hint alone, after the photo is given (the check-in is not changed).
        // Read off the main thread (a small file and the app's asset list); nothing is drawn until it is known.
        val hintOnly = androidx.compose.runtime.produceState<Boolean?>(null, ask) {
            value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { com.example.erp.face.OwnFaceKeep.plainCamera(context) }
        }.value ?: return
        val answer = { shot: FaceShot? ->
            if (hintOnly && ask.selfie && shot != null) ask.who?.let { com.example.erp.face.OwnFaceKeep.hintFromPhoto(context, it.employee, shot.photo) }
            answerOnce(asking, ask, shot)
        }
        // SecureOn: a worker's live face never shows in a screenshot or in the phone's list of recent apps (MD, 30 Nov).
        AppDialog(onDismissRequest = { answer(null) }, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false, securePolicy = SecureFlagPolicy.SecureOn)) {
            // With the face models (the face add-on): the face trial's capture, live, with no button (MD, 1 Dec).
            // Without them the F-1 camera, which also takes the photo by itself with no button (cleanup 2.47).
            if (remember { FaceKit.available(context) } && !hintOnly) FaceCheck(ask.selfie, ask.who, ask.candidates, ask.face, ask.run, answer, ask.cue, ask.step, ask.calm)
            // With a step, FaceCamera gives a photo only after it saw the step done (O30); b136: with [Ask.step] the
            // camera asks the step itself and names the step the photo was taken after.
            else if (ask.step != null) FaceCamera(ask.selfie, step = ask.step, calm = ask.calm, onStepped = { photo, held -> answer(photo?.let { FaceShot(it, cue = held?.step?.cue, step = held) }) }) { answer(null) }
            else FaceCamera(ask.selfie, ask.cue, calm = ask.calm) { photo -> answer(photo?.let { FaceShot(it, cue = ask.cue) }) }
        }
    }
}

/** The answer to one photo ask goes on once, and only while that ask is the open one. */
internal fun answerOnce(asking: MutableState<PhoneSenses.Ask?>, ask: PhoneSenses.Ask, shot: FaceShot?) {
    if (asking.value !== ask) return
    asking.value = null
    ask.done(shot)
}

/**
 * The phone's own location service and the in-app camera:
 * - the place: precise location while the app is in use, asked for when first needed; one fresh fix from the phone's
 *   fused provider, or the first of satellites and network (b101), within [FIX_MS]; a stored fix only when seconds
 *   old; the phone's own "made up" mark; the time of the fix itself;
 * - the photo: [FaceCamera], taken in memory only when the frame is good (`core` `PhotoCheck`).
 */
@Composable
fun rememberPhoneSenses(): PhoneSenses {
    val context = LocalContext.current.applicationContext
    // Everyone who asked while the permission question is open: a page that asked, went to the background and asks again on
    // its return gets the answer too.
    val placeWaits = remember { mutableListOf<(PlaceRead) -> Unit>() }
    val asking = remember { mutableStateOf<PhoneSenses.Ask?>(null) }
    val askPlace = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { granted ->
        val all = placeWaits.toList()
        placeWaits.clear()
        val done = { place: PlaceRead -> all.forEach { it(place) } }
        if (granted[Manifest.permission.ACCESS_FINE_LOCATION] == true) readPlace(context, done) else done(PlaceRead.Missing(NoPlace.PERMISSION_REFUSED))
    }
    return remember {
        PhoneSenses(
            place = PlaceReader { done ->
                if (ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
                    readPlace(context, done)
                } else {
                    placeWaits += done
                    if (placeWaits.size == 1) askPlace.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
                }
            },
            // A second ask while the camera is open is the same tap twice: the camera already answers the first.
            photo = object : PhotoTaker {
                override fun take(selfie: Boolean, done: (photo: String?) -> Unit) {
                    if (asking.value == null) asking.value = PhoneSenses.Ask(selfie) { done(it?.photo) }
                }

                override fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun?, done: (FaceShot?) -> Unit) {
                    if (asking.value == null) asking.value = PhoneSenses.Ask(selfie, who, candidates, face = true, run = run, done = done)
                }

                override fun cued(cue: Cue, who: FaceWho?, done: (FaceShot?) -> Unit) {
                    if (asking.value == null) asking.value = PhoneSenses.Ask(true, who, face = who != null, cue = cue, calm = true, done = done)
                }

                override fun ownFace(who: FaceWho, done: (FaceShot?) -> Unit) {
                    if (asking.value == null) asking.value = PhoneSenses.Ask(true, who, face = true, calm = true, done = done)
                }

                override fun stepped(ask: StepAsk, who: FaceWho?, done: (FaceShot?) -> Unit) {
                    if (asking.value == null) asking.value = PhoneSenses.Ask(true, who, face = who != null, step = ask, calm = true, done = done)
                }
            },
            // Not allowed: the app's own page, where precise location is switched on; otherwise the phone's location switch.
            settings = {
                val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
                val page = if (allowed) Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
                else Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))
                context.startActivity(page.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            },
            asking = asking,
        )
    }
}

/** A fix must come within this time, or the place is "none in time" (a technical limit, not a setting). */
private const val FIX_MS = 20_000L



@SuppressLint("MissingPermission") // asked for just before; a refused permission never reaches here
internal fun readPlace(context: Context, done: (PlaceRead) -> Unit) {
    val manager = context.getSystemService(LocationManager::class.java)
    if (manager == null || !LocationManagerCompat.isLocationEnabled(manager)) return done(PlaceRead.Missing(NoPlace.LOCATION_OFF))
    // b101 (Samsung, 12 Dec 2026): indoors the satellites stay silent, so asking them alone gave no place at all. The
    // phone's fused provider (Android 12+, high accuracy) mixes satellites, Wi-Fi and cell towers; without it both are
    // asked at once and the first fix wins. A fix too inexact for the site is read again by itself (Recovery L4 to L9).
    val fused = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && manager.isProviderEnabled(LocationManager.FUSED_PROVIDER)
    val providers = if (fused) {
        listOf(LocationManager.FUSED_PROVIDER)
    } else {
        listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER).filter { manager.isProviderEnabled(it) }
    }
    if (providers.isEmpty()) return done(PlaceRead.Missing(NoPlace.LOCATION_OFF))
    // A fix the phone already has is taken only when it is a few seconds old (its own clock since start), says how
    // exact it is, and is not the one handed on last: a read again after "not exact enough" asks the phone afresh.
    // The server still judges the place and its time.
    val nowNs = SystemClock.elapsedRealtimeNanos()
    providers.mapNotNull { manager.getLastKnownLocation(it) }
        .filter { it.hasAccuracy() && nowNs - it.elapsedRealtimeNanos in 0..RECENT_FIX_NS }
        .minByOrNull { it.accuracy }
        ?.takeIf { it.elapsedRealtimeNanos > lastHandedNs }
        ?.let { return done(handOn(it)) }
    val main = Handler(Looper.getMainLooper())
    // One signal per request: a CancellationSignal keeps one listener, so a shared one stopped only the last request.
    val asks = providers.associateWith { CancellationSignal() }
    var answered = false
    var silent = providers.size
    fun answer(read: PlaceRead) {
        if (answered) return
        answered = true
        done(read)
    }
    main.postDelayed({ asks.values.forEach { it.cancel() }; answer(PlaceRead.Missing(NoPlace.NO_FIX)) }, FIX_MS)
    for ((provider, signal) in asks) {
        val got = got@{ location: Location? ->
            // b103: the phone may answer a new ask with the fix it gave before (its own short cache): that is no
            // answer; the other request or the time limit decides.
            if (location != null && location.elapsedRealtimeNanos <= lastHandedNs) return@got
            // A fix timed in the future is no answer either (as for a stored one): handed on, it would block every later fix.
            if (location != null && location.elapsedRealtimeNanos > SystemClock.elapsedRealtimeNanos()) return@got
            // A satellite or fused fix ends every request; a rougher network fix first leaves the satellites looking
            // until [FIX_MS], so the next read again finds their better fix stored (the minimum accuracy above).
            // Satellites with nothing stop only themselves: the network may still answer.
            if (location != null && provider != LocationManager.NETWORK_PROVIDER) asks.values.forEach { it.cancel() }
            // A late fix is only stored by the phone, never marked as handed on.
            if (location != null) {
                if (!answered) answer(handOn(location))
            } else if (--silent == 0) {
                asks.values.forEach { it.cancel() }
                answer(PlaceRead.Missing(NoPlace.NO_FIX))
            }
        }
        val executor = ContextCompat.getMainExecutor(context)
        if (provider == LocationManager.FUSED_PROVIDER && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            // Updates, not one answer: when the first is the fix handed on before (ignored above), the fused provider
            // keeps looking until a newer one or [FIX_MS]; the listener goes at the answer, the limit or a cancel.
            val request = LocationRequest.Builder(FUSED_EVERY_MS).setQuality(LocationRequest.QUALITY_HIGH_ACCURACY).setDurationMillis(FIX_MS).build()
            val listener = object : LocationListener {
                override fun onLocationChanged(location: Location) = got(location)
                override fun onProviderDisabled(provider: String) = got(null)
            }
            signal.setOnCancelListener { manager.removeUpdates(listener) }
            manager.requestLocationUpdates(provider, request, executor, listener)
        } else {
            LocationManagerCompat.getCurrentLocation(manager, provider, signal, executor) { got(it) }
        }
    }
}

/** The phone's own time of the last fix handed on (main thread only): a read again never gets it back from storage. */
internal var lastHandedNs = Long.MIN_VALUE

private fun handOn(location: Location): PlaceRead.Fix {
    lastHandedNs = maxOf(lastHandedNs, location.elapsedRealtimeNanos)
    return placeOf(location)
}

/** How often the fused provider is asked for a newer fix while a read waits (b103). */
private const val FUSED_EVERY_MS = 1_000L

/** How old a fix the phone already has may be (b101). */
private const val RECENT_FIX_NS = 30_000_000_000L

private fun placeOf(location: Location): PlaceRead.Fix = PlaceRead.Fix(
    // A fix without an accuracy is never taken as exact: the rules then read it as too inexact.
    // The time of the fix itself, not of the answer: the phone may hand on a fix a few seconds old.
    location.latitude, location.longitude, if (location.hasAccuracy()) location.accuracy.toDouble() else UNKNOWN_ACCURACY_M,
    LocalDateTime.now().minusNanos(maxOf(0L, SystemClock.elapsedRealtimeNanos() - location.elapsedRealtimeNanos)), LocationCompat.isMock(location),
)

private const val UNKNOWN_ACCURACY_M = 100_000.0
