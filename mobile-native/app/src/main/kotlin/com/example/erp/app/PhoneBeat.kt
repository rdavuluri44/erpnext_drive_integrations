package com.example.erp.app

import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.Door
import com.example.erp.core.Heartbeat
import com.example.erp.core.Spread
import com.example.erp.core.Transport
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * The key phone's heartbeat for the network rule (rules in core `Heartbeat`, round 8): while `same_network_rule` is
 * on, this phone is the key phone (its sign-in key was taken: `SignupStore.enrolled`) and the app is signed in and
 * unlocked, `phone_heartbeat` goes now and then every `same_network_check_minutes` (or the server's `check_minutes`),
 * with no fields, through the signed-in connection. Nothing of it is shown, except the sessions screen's one line when
 * the server ended other sign-ins. `phone_only`, `network_needed` or `rule_on` false: none again until the next start
 * answer.
 *
 * ponytail: a coroutine loop while the app's process lives and the app is unlocked, plus one at every start (a new
 * start answer) and resume, at most one a minute; no WorkManager (not a dependency). A closed or locked app sends none: the person's second devices are then
 * refused with `network_mismatch`, never this phone. Add WorkManager if second devices must stay signed in while the
 * phone's app is closed.
 */
class PhoneBeat(
    private val transport: Transport,
    private val keyPhone: () -> Boolean,
    private val signedIn: () -> Boolean,
    private val settings: () -> AppSettings = { SettingsInUse.now },
    /** A steady clock in milliseconds (never the wall clock). */
    private val clock: () -> Long = { System.nanoTime() / 1_000_000 },
    /** One minute, in milliseconds (shorter in tests). */
    private val minuteMs: Long = 60_000L,
    /** b56 (core `Spread` S1): the wait to the next heartbeat, spread; a test may hold none. */
    private val spread: Spread = Spread.SHARED,
) {
    /** Other sign-ins the server ended since this person signed in (H7). */
    @Volatile
    var ended = 0
        private set

    @Volatile
    private var stopped = false
    private var loop: Job? = null
    private var seen: Door? = null
    private var person: String? = null

    /** When the last heartbeat that did not stop was sent, and when the next is due (the steady clock). */
    @Volatile
    private var lastSent: Long? = null

    @Volatile
    private var nextAt = 0L

    /** A heartbeat is on its way (the call blocks; cancelling a loop does not stop it): never a second beside it. */
    private val inFlight = AtomicBoolean(false)

    /** Changes at sign-out and at every new start answer: an answer to a heartbeat sent before it is dropped. */
    @Volatile
    private var generation = 0

    /**
     * One heartbeat when one is due: the minutes until the next; 0 when another is still on its way (look again once
     * it is answered); null: none until the next start answer or [run]. Not synchronized: [follow] runs on the main
     * thread and must never wait for a slow network.
     */
    fun beat(): Int? {
        // Read before the checks: a sign-out or a newer start answer landing between the check and the call drops the answer.
        val sentFor = generation
        val now = settings()
        if (stopped || !Heartbeat.sends(now.sameNetworkRule, keyPhone(), signedIn())) return null
        if (!inFlight.compareAndSet(false, true)) return 0
        // The answer is written before the mark is cleared: a loop that waited for it then sees this send, never the one before.
        try {
            val beat = Heartbeat.after(transport.call(Heartbeat.CALL, Heartbeat.ARGS, UUID.randomUUID().toString()), now.sameNetworkCheckMinutes)
            // The answer is written under the lock that follow() and run() use; never held during the call itself.
            synchronized(this) {
                // A newer start answer, a sign-out or another person meanwhile: this answer is older and changes nothing.
                if (sentFor != generation) return null
                ended += beat.ended
                if (beat.stop) {
                    stopped = true
                    return null
                }
                // H8: no connection or a 5xx does not count for the spacing: a resume may send at once.
                if (beat.reached) {
                    val at = clock()
                    lastSent = at
                    nextAt = at + beat.minutes * minuteMs
                }
                return beat.minutes
            }
        } finally {
            inFlight.set(false)
        }
    }

    /**
     * Now, then every few minutes while one is due; an earlier loop ends. A heartbeat sent less than a minute ago is
     * not sent again (a resume after a permission question, the browser, a turn of the phone): the loop waits for the
     * next one that is due.
     */
    @Synchronized
    fun run() {
        loop?.cancel()
        loop = PROCESS.launch {
            while (true) {
                while (inFlight.get()) delay(IN_FLIGHT_LOOK_MS)
                val last = lastSent
                val wait = if (last != null && !stopped && clock() - last < SPACING_MS) nextAt - clock() else spread.wait((beat() ?: break) * minuteMs)
                delay(wait.coerceAtLeast(0))
            }
        }
    }

    /**
     * The door moved. A new start answer always wins: it lifts a stop, drops the answer of any heartbeat sent before it
     * (also the same person's, so an older stop never lands after it) and sends; another person also forgets the count
     * and the last send. Door.Out (signed out) stops everything and forgets the count. Busy, Stuck and Update change
     * nothing here (the loop sends only while signed in).
     */
    @Synchronized
    fun follow(door: Door) {
        if (door is Door.Out) {
            loop?.cancel()
            generation++
            seen = null
            person = null
            stopped = false
            lastSent = null
            ended = 0
        } else if (door is Door.In && door !== seen) {
            generation++
            if (door.person.user != person) {
                ended = 0
                lastSent = null
            }
            person = door.person.user
            seen = door
            stopped = false
            run()
        }
    }

    companion object {
        private val PROCESS = CoroutineScope(SupervisorJob() + Dispatchers.IO)

        /** At most one heartbeat a minute from [run] (H2). */
        const val SPACING_MS = 60_000L

        /** How often a loop looks whether a heartbeat on its way was answered. */
        private const val IN_FLIGHT_LOOK_MS = 250L

        @Volatile
        private var one: PhoneBeat? = null

        /** Signed in and unlocked: the only time the heartbeat goes (the safe holds the sign-in only while open). */
        fun signedIn(open: Boolean, door: Door): Boolean = open && door is Door.In

        /** The app's one heartbeat, for the account's connection. */
        fun of(context: Context): PhoneBeat = one ?: synchronized(this) {
            one ?: context.applicationContext.let { app ->
                val account = Account.of(app)
                PhoneBeat(account.transport, keyPhone = { SignupStore(app).enrolled }, signedIn = { signedIn(Session.isOpen, account.door) })
            }.also { one = it }
        }

        /** The sessions screen's quiet line (H7), or null. */
        val endedLine: String? get() = one?.ended?.let(Heartbeat::endedLine)
    }
}
