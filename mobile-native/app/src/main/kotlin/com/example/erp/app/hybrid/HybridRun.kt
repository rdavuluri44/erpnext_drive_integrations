package com.example.erp.app.hybrid

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.ParcelUuid
import android.os.SystemClock
import android.util.Log
import androidx.annotation.VisibleForTesting
import androidx.compose.runtime.Composable
import androidx.fragment.app.FragmentActivity
import com.example.erp.app.AppKey
import com.example.erp.app.AskFingerprint
import com.example.erp.app.BuildConfig
import com.example.erp.app.COMPUTER_LATER
import com.example.erp.app.KeyOutcome
import com.example.erp.app.PhoneLock
import com.example.erp.app.SignupDesk
import com.example.erp.core.Asserted
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.hybrid.Answer
import com.example.erp.core.hybrid.Ask
import com.example.erp.core.hybrid.End
import com.example.erp.core.hybrid.Gate
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import com.example.erp.core.hybrid.Out
import com.example.erp.core.hybrid.Session
import java.io.IOException
import java.net.Socket
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit

private const val TAG = "Hybrid"

/** Reads one QR code's text from the camera; null when the person gave up. */
typealias QrReader = @Composable (onRead: (String?) -> Unit) -> Unit

/**
 * The own QR route's one switch (P82; owner 26 Nov 2026: a separate, removable part, retired when no phone below
 * Android 14 is left). [ON] false: More has no "Sign in on a computer" and nothing of `hybrid` runs. To remove the
 * route entirely: this folder but for the reader, core's `hybrid` folder and their tests, the `Tool.COMPUTER` row in
 * AppFrame, and the three Bluetooth lines in the manifest. The reader stays (P364): QrReader.kt, its test and the words
 * it shows (`HybridWords.NOT_A_CODE` goes, `ComputerWords.APP_SETTINGS` and `BACK` move into it), because
 * "Confirm a change from the computer" scans with it too, whatever [ON] says.
 */
object HybridRoute {
    /**
     * A per-build setting (owner's K11 review, 17 Dec 2026): off in every build unless it is made with
     * `-PerpQrRoute=on` (a test build), until the owner decides for production. Only the tests switch it besides.
     */
    @Volatile
    var ON = BuildConfig.QR_ROUTE
        @VisibleForTesting internal set

    /** This build's sign-in host and key scope, for the frame. Only the tests, whose build has no host, put another here. */
    @Volatile
    var scope: () -> KeyScope? = { AppKey.scope() }
        @VisibleForTesting internal set

    /** The QR reader: ZXing core on the app's own CameraX (MD, 5 Dec 2026; [QrScanner]). */
    val reader: QrReader? = { onRead -> QrScanner(onRead) }

    /**
     * Why the route cannot run here, in the words the Cockpit's QR button shows, or null where it is offered (More,
     * "Sign in on a computer", and the Cockpit's QR button). Not in this build: no reader or no sign-in host
     * ([AppKey.scope]). A tablet (the smallest side 600 dp or more): a tablet's key may not sign in a computer (P82;
     * K15c, not answered by the owner: refused). A phone without Bluetooth LE advertising. Bluetooth switched off is not
     * a reason: the screen says how to switch it on.
     */
    fun why(context: Context, scope: KeyScope? = AppKey.scope()): String? = when {
        !ON || reader == null || scope == null -> COMPUTER_LATER
        context.resources.configuration.smallestScreenWidthDp >= 600 -> ComputerWords.TABLET
        HybridRun.bluetoothProblem(context) == HybridWords.NO_BLUETOOTH -> HybridWords.NO_BLUETOOTH
        else -> null
    }
}

/** Where one sign-in on a computer stands, for the screen. */
sealed interface RunState {
    data object Connecting : RunState
    data object Waiting : RunState
    data object Connected : RunState
    data object Fingerprint : RunState

    /** The answer went to the computer; the tunnel waits a few seconds for its shutdown. */
    data object Answered : RunState
    class Ended(val sentence: String, val done: Boolean) : RunState
}

/**
 * The CTAP status and the person's sentence for each way the key's use ended (H13, H19); the key's own sentence where
 * it has one. No key is made on this route (H11), so a sign-in's outcomes only.
 */
internal fun answerOf(outcome: KeyOutcome<Asserted>): Answer = when (outcome) {
    is KeyOutcome.Done -> Answer.Signed(outcome.value)
    KeyOutcome.Cancelled -> Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, HybridWords.CANCELLED)
    KeyOutcome.Gone -> Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NO_KEY)
    // The computer named other keys, not this phone's: no key for it here; this phone's key is kept (PK19).
    KeyOutcome.NotNamed -> Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, SignupDesk.NOT_NAMED)
    // Outcomes of making a key only; never reached here.
    KeyOutcome.AlreadyRegistered, KeyOutcome.NotSupported -> Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, HybridWords.FAULT)
    // Another relying party, or no sign-in host in this build: there is no key for it here.
    is KeyOutcome.Trouble -> if (outcome.sentence == AppKey.WRONG_SERVICE) Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NOT_OUR_SITE)
    else Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, outcome.sentence)
}

/** The request type of the app's key for one [Ask]; null only when `fromHybrid` refuses it (then "the request could not be read"). */
internal fun requestOf(scope: KeyScope, ask: Ask): GetRequest? = when (ask) {
    is Ask.Sign -> GetRequest.fromHybrid(scope, ask.rpId, ask.clientDataHash, ask.allowed)
}

/** What a sign-in needs from the phone: the real ones by [HybridRun.start], pretend ones in the tests. */
internal class RunParts(
    /** The app's own key: one fingerprint question per sign-in. */
    val sign: (GetRequest, (KeyOutcome<Asserted>) -> Unit) -> Unit,
    /** Connects [raw] and opens the tunnel at the path; [raw] is closed from outside to stop it at any moment. */
    val relay: (raw: Socket, path: String) -> RelaySocket,
    /** Starts the Bluetooth advert; gives back how to stop it. */
    val announce: (data: ByteArray, failed: (String) -> Unit) -> (() -> Unit),
    /** Closes a fingerprint question still open when the sign-in ends (its answer could no longer be sent). */
    val closePrompt: () -> Unit = {},
    val now: () -> Long = SystemClock::elapsedRealtime,
    /** Starts the connect thread ([HybridRun.begin]); the tests make it fail to check that the gate opens again. */
    val startThread: (Runnable, String) -> Unit = { work, name -> Thread(work, name).apply { isDaemon = true }.start() },
) {
    /**
     * The app's own key on this route: one fingerprint question each, the sign-in signed for a computer, so with an
     * even counter (the owner's P173, AppKey PK34, [AppKey.Route.COMPUTER]).
     */
    constructor(
        key: AppKey, ask: AskFingerprint, relay: (Socket, String) -> RelaySocket, announce: (ByteArray, (String) -> Unit) -> (() -> Unit),
        closePrompt: () -> Unit = {}, now: () -> Long = SystemClock::elapsedRealtime,
    ) : this(
        sign = { request, done -> key.getAssertion(request, ask, AppKey.SIGN_ON_COMPUTER, AppKey.Route.COMPUTER, done) },
        relay = relay, announce = announce, closePrompt = closePrompt, now = now,
    )
}

/**
 * One sign-in on a computer on this phone: moves the [Session]'s bytes between the relay ([RelaySocket]) and the
 * Bluetooth advert, and asks the fingerprint through [AppKey]. The session runs on one thread ([worker]); the relay is opened and read on their own threads; Bluetooth and the fingerprint question
 * on the main thread. The log gets the session's notes only (types and numbers; never a key, a site or a name) and
 * exception class names.
 *
 * Time and Back never wait behind the network: the relay's socket ([raw]) is closed from outside when the sign-in
 * ends, when Back is not taken up within a second, and at the sign-in's hard end, which unblocks a connect, a TLS
 * handshake, a header read or a stalled write at once.
 *
 * No key is ever made on this route (H11): the computer's makeCredential is refused by the [Session] before any
 * fingerprint is asked.
 */
class HybridRun internal constructor(private val session: Session, private val scope: KeyScope, private val parts: RunParts, private val onState: (RunState) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    // Daemon threads: a sign-in never keeps the process alive.
    private val worker = Executors.newSingleThreadScheduledExecutor { Thread(it, "hybrid").apply { isDaemon = true } }
    private val raw = Socket()

    // On the worker only.
    private var relay: RelaySocket? = null

    @Volatile
    private var ended = false // written on the worker, and by abandon() on the caller's thread

    /** Why the socket was cut from outside (Back, the hard end): the words of a write that the cut ended. */
    @Volatile
    private var cutFor: String? = null

    // On the main thread only.
    private var stopAdvert: (() -> Unit)? = null
    private var asking = false // a fingerprint question is open

    private fun now() = parts.now()

    private fun fault() = End(HybridWords.FAULT, done = false)

    /** Runs [step] on the worker; a fault in it ends the sign-in. [rejected] runs here when the sign-in already ended. */
    private fun later(rejected: () -> Unit = {}, step: () -> Unit) {
        try {
            worker.execute { guarded(step) }
        } catch (e: RejectedExecutionException) {
            Log.i(TAG, "a step after the end, dropped")
            rejected()
        }
    }

    private fun guarded(step: () -> Unit) {
        try {
            step()
        } catch (e: Exception) {
            Log.e(TAG, "a fault in the sign-in: ${e.javaClass.simpleName}")
            // After the answer the session's own words (signed) and done; an ended session keeps its end.
            if (!ended) finish(session.failed(HybridWords.FAULT, "a fault in the sign-in").end ?: session.ending ?: fault())
        }
    }

    /** Closes the relay's socket from any thread: whatever waits on it ends with an [IOException] at once. */
    private fun cut(why: String? = null) {
        if (why != null) cutFor = why
        try {
            raw.close()
        } catch (e: IOException) {
            Log.w(TAG, "the relay socket did not close: ${e.javaClass.simpleName}")
        }
    }

    /**
     * Only when [begin] itself failed: cancels the run's scheduled checks and cuts its socket, so that nothing of this
     * run ends later and opens the gate of a newer sign-in. `shutdownNow` does not stop a check that is already
     * running (it only interrupts it); such a check finishes its current step.
     */
    internal fun abandon() {
        ended = true
        worker.shutdownNow()
        cut()
    }

    internal fun begin() {
        worker.scheduleWithFixedDelay({ guarded { apply(session.check(now())) } }, 1, 1, TimeUnit.SECONDS)
        // The hard end: whatever the worker is doing then (a stalled write), the socket goes.
        main.postDelayed({ if (!ended) cut(HybridWords.TOO_SLOW) }, Hybrid.SESSION_MS + Hybrid.AFTER_ANSWER_MS)
        parts.startThread(Runnable(::connect), "hybrid-connect")
    }

    /**
     * On its own thread: TCP, TLS and the upgrade; [Hybrid.CONNECT_MS] in total, because the session's check cuts [raw].
     * A fault on this thread ends the sign-in instead of crashing the app.
     */
    private fun connect() {
        val opened = try {
            parts.relay(raw, session.tunnelPath)
        } catch (e: IOException) {
            Log.w(TAG, "the relay did not open a tunnel: ${e.javaClass.simpleName}")
            return later { apply(session.closed()) }
        } catch (e: RuntimeException) {
            Log.e(TAG, "a fault while connecting: ${e.javaClass.simpleName}")
            return later { apply(session.failed(HybridWords.FAULT, "a fault while connecting")) }
        }
        later(rejected = { closeQuietly(opened) }) {
            if (ended) return@later closeQuietly(opened)
            relay = opened
            apply(session.opened(Hybrid.routingId(opened.headers["x-cable-routing-id"]), now()))
            if (!ended) Thread({ read(opened) }, "hybrid-relay").apply { isDaemon = true }.start()
        }
    }

    /** On its own thread until the relay closes or the socket is cut; a fault here ends the sign-in, never the app. */
    private fun read(opened: RelaySocket) {
        try {
            while (true) {
                val message = opened.receive() ?: break
                later { apply(session.received(message, now())) }
            }
        } catch (e: IOException) {
            Log.i(TAG, "the relay connection ended: ${e.javaClass.simpleName}")
        } catch (e: RuntimeException) {
            Log.e(TAG, "a fault while reading: ${e.javaClass.simpleName}")
            return later { apply(session.failed(HybridWords.FAULT, "a fault while reading")) }
        }
        later { apply(session.closed()) }
    }

    /** The close frame is a courtesy: after [cut] it cannot go, and that is no warning. */
    private fun closeQuietly(opened: RelaySocket) {
        try {
            opened.close()
        } catch (e: IOException) {
            Log.i(TAG, "the close frame did not go: ${e.javaClass.simpleName}")
        }
    }

    /** On [worker] only. */
    private fun apply(out: Out) {
        if (ended) return
        out.note?.let { Log.i(TAG, it) }
        for (message in out.send) {
            try {
                relay?.send(message)
            } catch (e: IOException) {
                Log.i(TAG, "the relay connection ended while sending: ${e.javaClass.simpleName}")
                // A refusal that could not be written still ends with its own words (the session already ended). A
                // write cut by Back or by the hard end ends with their words (cancelled, too slow). Otherwise an
                // answer that could not be written was never given: the session is still asking and ends as "the
                // computer ended it".
                val cutEnd = cutFor?.let { session.failed(it, "a write cut from outside").end }
                return finish(out.end ?: cutEnd ?: session.closed().end ?: session.ending ?: fault())
            }
        }
        if (out.answer) return apply(session.sent(now())) // the answer left the phone (H13, H18)
        out.end?.let { return finish(it) }
        out.advert?.let { data -> main.post { announce(data) } }
        out.ask?.let { ask -> main.post { askKey(ask) } }
        val state = when (session.phase) {
            Session.Phase.CONNECTING -> RunState.Connecting
            Session.Phase.ANNOUNCING -> RunState.Waiting
            Session.Phase.CONNECTED -> RunState.Connected
            Session.Phase.ASKING -> RunState.Fingerprint
            Session.Phase.ANSWERED -> RunState.Answered
            Session.Phase.ENDED -> return finish(session.ending ?: fault()) // the safety net: an ended session never leaves the gate shut
        }
        if (session.phase != Session.Phase.ANNOUNCING) main.post { stopAdvert() } // the computer found the phone
        main.post { onState(state) }
    }

    private fun announce(data: ByteArray) {
        if (ended) return
        stopAdvert = parts.announce(data) { sentence -> later { apply(session.failed(sentence, "Bluetooth advert failed")) } }
    }

    /** On the main thread. */
    private fun stopAdvert() {
        stopAdvert?.invoke()
        stopAdvert = null
    }

    /** On the main thread: the fingerprint question; its outcome is handed to the worker. */
    private fun askKey(ask: Ask) {
        if (ended) return // the sign-in ended before the question could open
        val request = requestOf(scope, ask)
            ?: return later { apply(session.answered(Answer.Refused(Hybrid.STATUS_INVALID_CBOR, HybridWords.BAD_REQUEST), now())) }
        asking = true
        parts.sign(request) { outcome ->
            asking = false
            later { apply(session.answered(answerOf(outcome), now())) }
        }
    }

    /**
     * On [worker] only. Whatever the relay does, the gate opens, the advert stops, an open fingerprint question closes
     * and the screen is told. The socket is cut first (a connect, a read or a stalled write ends at once); the close
     * frame after it is only a courtesy.
     */
    private fun finish(end: End) {
        ended = true
        try {
            Log.i(TAG, if (end.done) "ended: answered" else "ended: not answered")
            cut()
            relay?.let(::closeQuietly)
        } finally {
            // Whatever failed above, the gate never stays shut and the screen is told.
            Gate.leave()
            worker.shutdown()
            main.post {
                stopAdvert()
                if (asking) {
                    asking = false
                    parts.closePrompt()
                }
                onState(RunState.Ended(end.sentence, end.done))
            }
        }
    }

    /** The person left the screen: the sign-in ends, nothing more is sent; a worker held up by the network is cut free. */
    fun stop() {
        later { apply(session.stop()) }
        main.postDelayed({ if (!ended) cut(HybridWords.CANCELLED) }, 1_000)
    }

    companion object {
        /**
         * H1-H3: starts one sign-in from the QR code's [text], or says at once why not ([onState] gets [RunState.Ended]
         * and null comes back). Bluetooth and its permission are the screen's to check first.
         */
        fun start(activity: FragmentActivity, scope: KeyScope, text: String, onState: (RunState) -> Unit): HybridRun? {
            // The route's own switch is checked here too, not only by the screen (owner's agent, review of P322).
            if (!HybridRoute.ON) {
                onState(RunState.Ended(COMPUTER_LATER, done = false))
                return null
            }
            val key = AppKey(activity)
            // AppKey's own strong-fingerprint question, with its canceller kept (main thread only); L5: its second line
            // says to answer only for the code just scanned on the computer in front of the person.
            var open: (() -> Unit)? = null
            val ask: AskFingerprint = { title, signature, done, onMatch ->
                open = PhoneLock(activity.applicationContext).sign(activity, title, signature, done, onMatch, what = AppKey.SIGN_ON_COMPUTER_WHAT)
            }
            val parts = RunParts(
                key, ask,
                relay = { raw, path -> RelaySocket.open(RelaySocket.tls(raw, Hybrid.CONNECT_MS.toInt()), Hybrid.RELAY_HOST, path) },
                announce = { data, failed -> Announcer(activity).let { it.start(data, failed); it::stop } },
                closePrompt = { open?.invoke(); open = null },
            )
            return start(scope, text, parts, onState)
        }

        internal fun start(scope: KeyScope, text: String, parts: RunParts, onState: (RunState) -> Unit): HybridRun? {
            val qr = try {
                Hybrid.parseQr(text)
            } catch (e: IllegalArgumentException) {
                Log.i(TAG, "not a sign-in code")
                onState(RunState.Ended(HybridWords.NOT_A_CODE, done = false))
                return null
            }
            return start(scope, qr, parts, onState)
        }

        /** [start] for a code already read; the tests use it to see the code's secret wiped. */
        internal fun start(scope: KeyScope, qr: Hybrid.Qr, parts: RunParts, onState: (RunState) -> Unit): HybridRun? {
            // H24: a code asking to make a key ends here, before the gate, the relay or the advert.
            qr.refusal?.let { sentence ->
                Log.i(TAG, "a code of another kind, refused")
                qr.wipe()
                onState(RunState.Ended(sentence, done = false))
                return null
            }
            Gate.enter(qr)?.let { sentence ->
                onState(RunState.Ended(sentence, done = false))
                return null
            }
            // Owner's K11 review: a fault while starting must not leave the gate shut until the app restarts.
            var run: HybridRun? = null
            try {
                onState(RunState.Connecting)
                run = HybridRun(Session(qr, scope, parts.now()), scope, parts, onState)
                run.begin()
                return run
            } catch (e: Throwable) {
                // Throwable: Thread.start() without resources throws OutOfMemoryError; the gate opens then too. The wipe
                // and the gate come before the log line, so a throwing abandon() or a second OutOfMemoryError while
                // logging can never skip them.
                try {
                    run?.abandon()
                } finally {
                    qr.wipe()
                    Gate.leave()
                }
                Log.e(TAG, "a fault while starting: ${e.javaClass.simpleName}")
                if (e is VirtualMachineError) throw e
                onState(RunState.Ended(HybridWords.FAULT, done = false))
                return null
            }
        }

        /** Why this phone cannot announce itself now, or null when it can (the screen asks the permission itself). */
        fun bluetoothProblem(context: Context): String? {
            val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter ?: return HybridWords.NO_BLUETOOTH
            if (!context.packageManager.hasSystemFeature(PackageManager.FEATURE_BLUETOOTH_LE)) return HybridWords.NO_BLUETOOTH
            if (!adapter.isEnabled) return HybridWords.BLUETOOTH_OFF
            // On, but this phone cannot send adverts (no Bluetooth LE advertising): switching it on again does not help.
            if (adapter.bluetoothLeAdvertiser == null) return HybridWords.NO_BLUETOOTH
            return null
        }

        /** Android 12 and newer ask for "Nearby devices" (advertising); older phones have it from the install. */
        fun needsPermission(context: Context): Boolean =
            Build.VERSION.SDK_INT >= 31 && context.checkSelfPermission(Manifest.permission.BLUETOOTH_ADVERTISE) != PackageManager.PERMISSION_GRANTED
    }
}

/**
 * The Bluetooth advert (CTAP 2.2 section 11.5.1): the 20 bytes as service data of the FIDO service, not connectable,
 * no device name, for at most the handshake's time limit. The permission is checked right before ([HybridRun.needsPermission]).
 */
private class Announcer(private val context: Context) {
    private var callback: AdvertiseCallback? = null

    private fun advertiser() = context.getSystemService(BluetoothManager::class.java)?.adapter?.takeIf { it.isEnabled }?.bluetoothLeAdvertiser

    @SuppressLint("MissingPermission") // checked just before, and a refusal (SecurityException) is caught
    fun start(data: ByteArray, failed: (String) -> Unit) {
        if (HybridRun.needsPermission(context)) return failed(HybridWords.BLUETOOTH_REFUSED)
        val advertiser = advertiser() ?: return failed(HybridWords.BLUETOOTH_OFF)
        val uuid = ParcelUuid.fromString(Hybrid.SERVICE_UUID)
        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_HIGH)
            .setConnectable(false)
            .setTimeout(Hybrid.HANDSHAKE_MS.toInt())
            .build()
        val advert = AdvertiseData.Builder().addServiceUuid(uuid).addServiceData(uuid, data).setIncludeDeviceName(false).build()
        val made = object : AdvertiseCallback() {
            override fun onStartFailure(errorCode: Int) {
                Log.w(TAG, "Bluetooth advert refused (code $errorCode)")
                failed(HybridWords.ADVERT_FAILED)
            }
        }
        callback = made
        try {
            advertiser.startAdvertising(settings, advert, made)
        } catch (e: SecurityException) {
            callback = null
            failed(HybridWords.BLUETOOTH_REFUSED)
        }
    }

    @SuppressLint("MissingPermission") // as in start
    fun stop() {
        val made = callback ?: return
        callback = null
        try {
            advertiser()?.stopAdvertising(made)
        } catch (e: SecurityException) {
            Log.w(TAG, "the Bluetooth advert could not be stopped: the permission was taken back; it ends at its time limit")
        }
    }
}
