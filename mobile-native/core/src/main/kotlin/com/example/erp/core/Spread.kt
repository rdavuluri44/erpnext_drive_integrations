package com.example.erp.core

import java.security.SecureRandom
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.concurrent.ConcurrentHashMap

/*
 * Spread and slow-down of the automatic tries (b56): when signal returns at a site, about 200 phones must not all ask
 * the server in the same second, and a server that says "slow down" (429 or 503 with Retry-After) is followed. Only
 * waits the app starts by itself pass through here; the person's tap (Try again, Send) never waits for a spread.
 *
 * Path table (one test per row in SpreadTest, named by its number):
 *
 * | #   | What happens                                                    | What the app does                                     |
 * |-----|-----------------------------------------------------------------|-------------------------------------------------------|
 * | S1  | an automatic wait (recovery 5 s, 15 s, 60 s, 5 min; the outbox's | the wait times a random factor from 0.7 to 1.3        |
 * |     | `in_progress` 5 s; the heartbeat's minutes)                      | (polls of one status: b57's `PollSpread`, +-20 %)     |
 * | S2  | the factor would make a wait shorter than 1 s                   | 1 s; a wait already under 1 s is left as it is        |
 * | S3  | signal came back                                                | 0 to 10 s more, at random, before the first pass      |
 * | S3b | signal came back and unsent work waits (the outbox)             | 0 to 60 s more, at random, before the first send (a   |
 * |     |                                                                 | site of 50 phones on one tower); a tap sends now      |
 * | S4  | two phones (two random sources)                                 | two different times                                   |
 * | S5  | no spread (tests, and what the person taps)                     | the wait exactly; no extra first delay                |
 * | S6  | a 429 or 503 with Retry-After in seconds                        | that call is not sent again for that long             |
 * | S7  | Retry-After as an HTTP date                                     | not sent again until then (the phone's clock)         |
 * | S8  | Retry-After missing, empty, 0, negative, not a number or date,  | ignored: nothing is held                              |
 * |     | a date already past; or another status                          |                                                       |
 * | S9  | Retry-After over 30 minutes                                     | 30 minutes                                            |
 * | S10 | the same call while it is held (by itself or a tap)             | not sent: answered at once (`HttpTransport`); a save  |
 * |     |                                                                 | says [SLOW_DOWN], unsent work waits                   |
 * | S11 | the hold is over; or another call                               | sent as normal                                        |
 */

/** S1 to S5: spreads the app's own waits. [random] gives numbers in [0, 1); null: no spread (S5). */
class Spread(private val random: (() -> Double)? = SecureRandom()::nextDouble) {
    /** S1, S2, S5: an automatic wait of [ms], spread between [low] and [high] times (b133's gate: 0.8 to 1.2). */
    fun wait(ms: Long, low: Double = LOW, high: Double = HIGH): Long {
        val next = random ?: return ms
        if (ms <= MIN_MS) return ms
        return maxOf(MIN_MS, (ms * (low + (high - low) * next().coerceIn(0.0, 1.0))).toLong())
    }

    /** S3, S5: the extra wait after signal came back, before the first automatic try. */
    fun first(): Long = random?.let { (FIRST_MS * it().coerceIn(0.0, 1.0)).toLong() } ?: 0L

    /** S3b, S5: the extra wait after signal came back, before the outbox's first send. */
    fun firstSend(): Long = random?.let { (FIRST_SEND_MS * it().coerceIn(0.0, 1.0)).toLong() } ?: 0L

    companion object {
        const val LOW = 0.7
        const val HIGH = 1.3
        const val MIN_MS = 1_000L
        const val FIRST_MS = 10_000L
        const val FIRST_SEND_MS = 60_000L

        /** S5. */
        val NONE = Spread(null)

        /** The app's one spread (SecureRandom is safe on every thread). */
        val SHARED = Spread()
    }
}

/**
 * S6 to S11: what the server asked to wait for, per call (method name), on a steady clock in milliseconds that counts
 * deep sleep (the app passes `SystemClock.elapsedRealtime`; the app's one record is `APP_HOLDS` in HttpTransport.kt).
 */
class SlowDown(private val clock: () -> Long) {
    private val until = ConcurrentHashMap<String, Long>()

    /** S6 to S9: an answer of [status] to [method] with the header [retryAfter], read at [wallNow] (the phone's clock). */
    fun note(method: String, status: Int, retryAfter: String?, wallNow: Long) {
        if (status != 429 && status != 503) return
        val ms = retryAfterMs(retryAfter, wallNow) ?: return
        val end = clock() + ms
        until.merge(method, end, ::maxOf)
        // b58 (core `Lanes` L8): the one shared "come back after" time of the busy hold, the latest wins.
        until.merge(BUSY, end, ::maxOf)
    }

    /** b58 (`Lanes` L8, L10): how long the busy hold still lasts, on the steady clock; 0: none. */
    fun busyMs(): Long = leftMs(BUSY)

    /** b58 (`Lanes` L9): the busy hold ends (a sign-out, another person, the sign-in ended); each call's own hold stays. */
    fun clearBusy() {
        until.remove(BUSY)
    }

    /** S10, S11: how long [method] is still held; 0: it may go. */
    fun leftMs(method: String): Long {
        val end = until[method] ?: return 0
        val left = end - clock()
        if (left > 0) return left
        until.remove(method, end)
        return 0
    }

    fun held(method: String): Boolean = leftMs(method) > 0

    /** Outbox OB12: an own check-in or check-out at the end of its minutes goes whatever the hold said. */
    fun release(method: String) {
        until.remove(method)
    }

    companion object {
        /** The busy hold's entry: never a method name (those are letters, digits, `_` and dots). */
        private const val BUSY = "*"

        /** S9. */
        const val CAP_MS = 30 * 60_000L

        /** S10: said for a save while it is held (no "server": API words stay out of sight). */
        const val SLOW_DOWN = "Please try again later."

        /** S6 to S9: the wait Retry-After asks for, capped; null when it asks for none or cannot be read. */
        fun retryAfterMs(value: String?, wallNow: Long): Long? {
            val text = value?.trim()?.takeIf { it.isNotEmpty() && it.length <= 64 } ?: return null
            val ms = if (text.all { it in '0'..'9' }) {
                if (text.length > 9) CAP_MS else text.toLong() * 1_000
            } else {
                runCatching { ZonedDateTime.parse(text, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() - wallNow }.getOrNull() ?: return null
            }
            return if (ms <= 0) null else minOf(ms, CAP_MS)
        }
    }
}
