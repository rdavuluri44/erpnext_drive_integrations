package com.example.erp.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.example.erp.core.Attendance
import com.example.erp.core.Fence
import com.example.erp.core.LostNext
import com.example.erp.core.PlaceNext
import com.example.erp.core.PlaceRead
import com.example.erp.core.Recovery
import com.example.erp.core.RequestStatus
import com.example.erp.core.Spread
import com.example.erp.core.Why
import com.example.erp.core.SlowDown
import java.util.concurrent.CopyOnWriteArraySet
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

/**
 * The one recovery signal of the app (b42; core `Recovery`, its path table): while the app is open and unlocked, a
 * "pass" ([pulse] goes up) after a validated network returns (2 s plus 0 to 10 s at random, b56), at the start, the
 * unlock and every return to the front, and again after about 5 s, 15 s, 60 s and then about every 5 minutes (each
 * 0.7 to 1.3 times, at random) while something on screen still fails. Screens join with
 * [AutoRecover]; code outside the screens (the sign-in's start, later the outbox) with [listen]. Everything here runs
 * on the main thread. A locked app (no data key, [Session]) gets no pass: nothing is read or sent while it is locked.
 */
internal object Recover {
    /** b56 (core `Spread`, Recovery R14): the passes after a return and the waits are spread; a test starts exact. */
    private var rule = Recovery(Spread.SHARED)

    /** The phone's steady clock; a test holds it. */
    internal var clock: () -> Long = SystemClock::elapsedRealtime

    /** What fails on screen now, each by its own token (a screen's [AutoRecover], the sign-in's start). */
    private val failing = mutableSetOf<Any>()
    private val listeners = CopyOnWriteArraySet<() -> Unit>()

    /** Goes up by one at every pass. */
    var pulse by mutableIntStateOf(0)
        private set

    /** R9: the automatic tries slowed down, so the quiet "Try again" shows. */
    var slow by mutableStateOf(false)
        private set

    /** When a validated network last came back after a lost one, on [clock]; also one that came back while the app was not in front. */
    var returnedAt: Long? = null
        private set

    private fun seen(validated: Boolean) {
        if (validated && online == false) returnedAt = clock()
    }

    /** [any]: the phone has a network at all, validated or not ([anyNetwork]). */
    fun known(validated: Boolean, any: Boolean = validated) {
        anyNetwork = any
        seen(validated)
        rule.known(validated)
        online = rule.isOnline
    }

    /** b133: whether the phone has a validated network, as last told; null: not known yet. Compose state, so the gate's "No signal" line follows live. */
    var online by mutableStateOf<Boolean?>(null)
        private set

    /**
     * P406: whether the phone has a network at all, as last told; it may be one the phone does not call good. Only chat's
     * "No connection" asks it ([ChatLink.online]); the recovery's own rules do not. Compose state, as [online].
     */
    var anyNetwork by mutableStateOf(false)
        private set

    fun network(validated: Boolean, any: Boolean = validated) {
        anyNetwork = any
        seen(validated)
        rule.network(validated, clock())
        slow = rule.slow
        online = rule.isOnline
    }

    /** The app started, was unlocked or came back to the front. */
    fun arrived() {
        rule.arrived(clock())
        slow = rule.slow
    }

    fun mark(token: Any, fails: Boolean) {
        if (fails) failing += token else failing -= token
    }

    fun listen(listener: () -> Unit) { listeners += listener }

    fun unlisten(listener: () -> Unit) { listeners -= listener }

    /** Once a second while the app is in front: [open] is whether it is unlocked. */
    fun tick(open: Boolean) {
        val now = clock()
        rule.failing(failing.isNotEmpty(), now)
        // b58 (R15): the server asked to wait: one pass at the hold's end, so a held reading comes back on time.
        rule.held(APP_HOLDS.busyMs(), now)
        if (rule.pass(now, open)) {
            pulse++
            listeners.forEach { it() }
        }
        slow = rule.slow
    }

    /** A test starts from nothing, with exact times (no spread). */
    internal fun reset() {
        rule = Recovery()
        online = null
        anyNetwork = false
        returnedAt = null
        failing.clear()
        listeners.clear()
        slow = false
    }
}

/**
 * b42: one run at a time on [work]'s thread; a call while one runs does nothing (false). [must]: it is not lost then, it
 * runs once as soon as the running one has ended (the last such call, once).
 */
internal class OneAtATime(private val work: (() -> Unit) -> Unit) {
    private var busy = false
    private var next: (() -> Unit)? = null

    operator fun invoke(must: Boolean = false, block: () -> Unit): Boolean {
        synchronized(this) {
            if (busy) {
                if (must) next = block
                return false
            }
            busy = true
        }
        work {
            var run: (() -> Unit)? = block
            try {
                while (run != null) {
                    run()
                    run = synchronized(this) { next.also { next = null; busy = it != null } }
                }
            } finally {
                if (run != null) synchronized(this) { busy = false } // it threw
            }
        }
        return true
    }
}

/**
 * The phone's own network callback (platform API, no library): the default network's "validated" (it reaches the
 * internet) goes to [Recover], and [Recover.tick] runs once a second, from [start] (the activity in front) to [stop].
 */
internal class ConnectionWatch(context: Context, private val open: () -> Boolean) {
    private val manager = context.getSystemService(ConnectivityManager::class.java)
    private val main = Handler(Looper.getMainLooper())
    private var watching = false
    private val tick = object : Runnable {
        override fun run() {
            Recover.tick(open())
            main.postDelayed(this, TICK_MS)
        }
    }
    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) {
            val validated = capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
            main.post { Recover.network(validated, any = true) }
        }

        override fun onLost(network: Network) {
            main.post { Recover.network(false) }
        }
    }

    fun start() {
        if (watching) return
        watching = true
        val now = manager?.let { it.getNetworkCapabilities(it.activeNetwork) }

        Recover.known(now?.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) == true, any = now != null)
        manager?.registerDefaultNetworkCallback(callback)
        main.post(tick)
    }

    fun stop() {
        if (!watching) return
        watching = false
        manager?.unregisterNetworkCallback(callback)
        main.removeCallbacks(tick)
    }

    private companion object { const val TICK_MS = 1_000L }
}

/**
 * A screen joins the recovery: while [failing] (it shows something it could not read, and no reading is on its way),
 * a pass calls [again], which must start a new reading (so [failing] turns false until its answer).
 */
@Composable
internal fun AutoRecover(failing: Boolean, again: () -> Unit) {
    val token = remember { Any() }
    val latest by rememberUpdatedState(again)
    DisposableEffect(failing) {
        Recover.mark(token, failing)
        onDispose { Recover.mark(token, false) }
    }
    val seen = remember { Recover.pulse }
    val pulse = Recover.pulse
    LaunchedEffect(pulse) { if (pulse != seen && failing) latest() }
}

/** The quiet "Try again", only once the automatic tries slowed down (R9), beside them. */
@Composable
internal fun QuietRetry(onClick: () -> Unit) {
    if (Recover.slow) SmallAction("Try again", onClick)
}

/** [Recovery.byItself] now: without a network no pass goes (R7), so nothing is tried, whatever [why] was; a page that keeps no [Why] leaves it out. */
internal fun byItselfNow(why: Why = Why.SERVER_FAILED): String = Recovery.byItself(if (Recover.online == false) Why.NO_CONNECTION else why, Recover.slow)

/**
 * A part that could not be read, in place of a "Try again" card: read again by itself where that can help (R11), with
 * the quiet "Try again" once the automatic tries slowed down; otherwise (a refusal the person or the admin must act
 * on) the card with its "Try again" as before. [sent]: the answer to something sent stands beside it ([Recovery.AFTER_SEND]).
 */
@Composable
internal fun MissingRead(why: Why, again: () -> Unit, text: String = why.sentence, auto: Boolean = Recovery.auto(why), sent: Boolean = false, tap: () -> Unit = again) {
    if (!auto) return ActionMessage(StatusKind.BAD, text, "Try again", tap)
    AutoRecover(true, again)
    WaitingRead(why, text, sent, tap)
}

/** What [MissingRead] shows of a reading that is read again by itself, for a page that joins the recovery on its own. */
@Composable
internal fun WaitingRead(why: Why, text: String, sent: Boolean = false, tap: () -> Unit) {
    Panel {
        val after = sent && why != Why.NO_CONNECTION
        // Without a network nothing is read by itself: "shortly" would be untrue.
        val line = if (after && Recover.online != false) Recovery.AFTER_SEND else byItselfNow(why)
        val own = text == why.sentence
        val busy = why == Why.SLOW_DOWN && own
        // A 429's own sentence is that line already, and a server that failed says only the line (P412). Reported under the
        // reason's sentence, which stays the same while the line changes: one fault is one report.
        if (own && !after && (busy || why == Why.SERVER_FAILED)) Status(StatusKind.BAD, line, Modifier.reportError(StatusKind.BAD, text))
        else {
            if (busy) Status(StatusKind.BAD, SlowDown.SLOW_DOWN, report = true)
            else Status(if (why == Why.NO_CONNECTION) StatusKind.NONE else StatusKind.BAD, text, report = true)
            Text(line, style = MaterialTheme.typography.bodyMedium, color = Look.Muted)
        }
        QuietRetry(tap)
    }
}

/**
 * A request whose answer was lost (A rows): `request_status` of its key ([id]) is asked when the page shows and at
 * every pass while the server's answer is not known, never while [sending] (the person's own "Try again"). Nothing is
 * ever sent from here. [status] is a blocking call (null: not wired, a stand-in). Answers what the last ask said.
 */
@Composable
internal fun resolveLost(id: String, sending: Boolean, status: ((String) -> RequestStatus?)?, onArrived: () -> Unit): LostNext? {
    if (status == null) return null
    var next by remember(id) { mutableStateOf<LostNext?>(null) }
    var asking by remember(id) { mutableStateOf(false) }
    var round by remember(id) { mutableIntStateOf(0) }
    val arrived by rememberUpdatedState(onArrived)
    val busy by rememberUpdatedState(sending)
    LaunchedEffect(id, round, sending) {
        // Opus S2: while the person's own send runs, nothing earlier is shown; asked again once it ended.
        if (busy) {
            next = null
            return@LaunchedEffect
        }
        asking = true
        val got = Recovery.lost(withContext(Dispatchers.IO) { status(id) })
        asking = false
        next = got
        if (got == LostNext.ARRIVED && !busy) arrived()
    }
    AutoRecover(next == LostNext.ASK_AGAIN && !asking && !sending) { round++ }
    return next
}

/**
 * The place kept fresh by itself while [active] (L rows): asked again 3 s after a fix not exact enough or outside the
 * site, for the phone's 20 s, then at the passes; every 3 s while location is switched off; at the passes after no fix.
 * An automatic answer goes to [onFound] as `Recovery.better` keeps it (L9: the newer fix, unless it is not exact enough
 * for the site and the shown one is); a read the person asked for ([place] null) starts the 20 s again. Answers what
 * comes next, for the place line (`PlacePart`), on the same clock.
 */
@Composable
internal fun keepFindingPlace(place: PlaceRead?, fence: Fence?, siteLabel: String, reader: PlaceReader, active: Boolean, onFound: (PlaceRead) -> Unit): PlaceNext {
    var since by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    var asking by remember { mutableStateOf(false) }
    var answers by remember { mutableIntStateOf(0) }
    val found by rememberUpdatedState(onFound)
    val shown by rememberUpdatedState(place)
    val alive = remember { booleanArrayOf(true) }
    DisposableEffect(Unit) { onDispose { alive[0] = false } }
    LaunchedEffect(place == null) { if (place == null) since = SystemClock.elapsedRealtime() }
    val kind = place?.let { Attendance.placeLine(fence, siteLabel, it).kind }
    val next = if (active) Recovery.placeNext(place, kind, SystemClock.elapsedRealtime() - since) else PlaceNext.DONE
    val ask = {
        if (!asking) {
            asking = true
            reader.read { got ->
                asking = false
                if (alive[0]) {
                    answers++
                    // L9: the newer fix, unless it is not exact enough for the site and the shown one is.
                    found(Recovery.better(shown, got) { Attendance.placeLine(fence, siteLabel, it).kind == com.example.erp.core.PlaceKind.INEXACT })
                }
            }
        }
    }
    LaunchedEffect(place, kind, answers, next) {
        if (next == PlaceNext.SOON) {
            delay(Recovery.PLACE_SOON_MS)
            ask()
        }
    }
    AutoRecover(next == PlaceNext.ON_PASS && !asking, ask)
    return next
}
