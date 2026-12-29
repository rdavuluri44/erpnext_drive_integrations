package com.example.erp.core

import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Semaphore

/*
 * The four lanes and the busy hold (b58; peak design of 8 Dec, sections 2, 2-new and 2a): one app with attendance,
 * screens, background reads and big files on one connection. Attendance goes first, the person's tap at once, background
 * reads two at a time, and big files one at a time behind attendance. The busy hold is the one shared "come back after"
 * time of the server's last 429 or 503 with Retry-After (b56 `SlowDown`, its parsing and its steady clock).
 *
 * Path table (one test per row in LanesTest, named by its number):
 *
 * | #   | What happens                                                | What the app does                                      |
 * |-----|-------------------------------------------------------------|--------------------------------------------------------|
 * | L1  | lane 1: a check-in, a team mark, the outbox                 | never passes here: never held by lanes 2 to 4 or the   |
 * |     |                                                             | busy hold; only its own call's hold (b56 S10), and its |
 * |     |                                                             | turn among the app's 4 ordinary calls at once (P333)   |
 * | L2  | lane 2: the person's tap (a screen opened, Try again there, | no wait here, one try ([tap]); no cap of a lane, no    |
 * |     | a save that was saved)                                      | busy hold, only its turn as L1's (a signed decision:   |
 * |     |                                                             | the app's 2 kept threads); the answers kept for L5 go  |
 * | L3  | lane 3: a background read (Cockpit, the bar's numbers)      | at most [READS] on their way; the next waits for one   |
 * | L4  | a background read during the busy hold                      | not sent: answered at once (a kept copy, else "Please  |
 * |     |                                                             | try again later." or, on a page, "Didn't work.         |
 * |     |                                                             | Trying..."); read again by itself at the hold's        |
 * |     |                                                             | end (core `Recovery` R15)                              |
 * | L5  | the same background read again within [REPEAT_MS], no tap   | the answer just read, not sent again; a tap in between |
 * |     | in between                                                  | (lane 2) forgets it, so a change is read anew          |
 * | L6  | lane 4: a big transfer (the face files; Drive, mail later)  | one at a time                                          |
 * | L7  | a big transfer not started yet, while waiting marks are     | waits before it starts (checked each [STEP_MS]), at    |
 * |     | being sent or the busy hold is on                           | most [PAUSE_MAX_MS]; one on its way is not stopped     |
 * | L8  | a 429 or 503 with Retry-After on any call                   | the busy hold until then; the latest time wins         |
 * | L9  | sign-out, another person, the sign-in ended, key erase      | the busy hold and the answers kept for L5 go; a read   |
 * |     |                                                             | on its way then is never kept                          |
 * | L10 | the phone's clock is changed during the hold                | the hold keeps its length (the steady clock)           |
 * | L11 | a background read of several calls with its own answer      | the same cap and hold as L3 and L4 ([slot]); never     |
 * |     | (Mail's repeat every minute, b80)                           | handed out again (no L5)                               |
 * | L12 | the app's own update (P384): a transfer that can go on      | waits for lane 4 only as long as it is wanted, and is  |
 * |     | where it stopped                                            | told when another file waits, to give the place up     |
 */
class Lanes(private val slowDown: SlowDown, private val clock: () -> Long = { System.nanoTime() / 1_000_000 }) {
    private val reads = Semaphore(READS, true)
    private val big = Semaphore(1, true)

    /** L5: background answers just read, by name (the user's copy name and the sign-in), with their steady time. */
    private val last = ConcurrentHashMap<String, Pair<Long, Reply>>()

    /** L5: how many taps (and locks: the app's lock taps) so far; an answer read across one is never kept. */
    private var taps = 0L

    /** L2, L5: the person tapped, or the app locked: a background answer read before it is never handed out again. */
    fun tap() = synchronized(last) {
        taps++
        last.clear()
    }

    /** L2: the person's own call: [send] with no wait here, one try, in no lane and no hold (its turn on the connection: L2); what L5 kept goes first. */
    fun <T> tap(send: () -> T): T {
        tap()
        return send()
    }

    /**
     * L3 to L5: a background read named [name] (null: never handed out again): [send] sends it, [held] answers it
     * during the busy hold. Blocks while [READS] others are on their way: call off the main thread.
     */
    fun read(name: String?, held: () -> Reply, send: () -> Reply): Reply {
        val now = clock()
        last.values.removeIf { now - it.first !in 0 until REPEAT_MS }
        name?.let { last[it] }?.let { return it.second }
        // A tap or the lock came while it waited or was on its way: it is answered, never kept for L5.
        val seen = synchronized(last) { taps }
        return slot(held) {
            send().also {
                if (name != null && it is Reply.Answer && it.status in 200..299) synchronized(last) { if (taps == seen) last[name] = clock() to it }
            }
        }
    }

    /**
     * L3, L4, L11: [send] in one of the [READS] places of lane 3, or [held] during the busy hold. Blocks while [READS]
     * others are on their way: call off the main thread.
     */
    fun <T> slot(held: () -> T, send: () -> T): T {
        if (slowDown.busyMs() > 0) return held()
        reads.acquireUninterruptibly()
        try {
            // The hold may have begun while this read waited for its place.
            if (slowDown.busyMs() > 0) return held()
            return send()
        } finally {
            reads.release()
        }
    }

    /**
     * L6, L7: a big transfer: one at a time, and before it starts, paused while [marks] says waiting attendance is being sent (the app passes
     * the outbox's run) or the busy hold is on.
     * ponytail: the pause ends after [PAUSE_MAX_MS] whatever [marks] says, so a stuck run never stops the face files for
     * good.
     */
    fun <T> big(marks: () -> Boolean, pause: (Long) -> Unit = { Thread.sleep(it) }, send: () -> T): T {
        big.acquireUninterruptibly()
        try {
            rest(marks, pause)
            return send()
        } finally {
            big.release()
        }
    }

    private inline fun rest(marks: () -> Boolean, pause: (Long) -> Unit, go: () -> Boolean = { true }) {
        val from = clock()
        while (go() && (marks() || slowDown.busyMs() > 0) && clock() - from < PAUSE_MAX_MS) pause(STEP_MS)
    }

    /** L12: a big transfer has the place now; another one waits for it. */
    val bigTaken: Boolean get() = big.availablePermits() == 0
    val bigWanted: Boolean get() = big.hasQueuedThreads()

    /** L12: as [big], but waiting only while [go]; null: it was not wanted any more. [send] ends early on [bigWanted]. */
    fun <T : Any> bigWhile(go: () -> Boolean, marks: () -> Boolean, pause: (Long) -> Unit = { Thread.sleep(it) }, send: () -> T): T? {
        while (!big.tryAcquire(STEP_MS, java.util.concurrent.TimeUnit.MILLISECONDS)) if (!go()) return null
        try {
            rest(marks, pause, go)
            return if (go()) send() else null
        } finally {
            big.release()
        }
    }

    /** L9: a background read on its way during the wipe is answered, never kept (it counts as a tap). */
    fun clear() {
        slowDown.clearBusy()
        tap()
    }

    companion object {
        /** L3. */
        const val READS = 2

        /** L5: "a repeat within a few seconds of one app open". */
        const val REPEAT_MS = 5_000L

        /** L7. */
        const val STEP_MS = 1_000L
        const val PAUSE_MAX_MS = SlowDown.CAP_MS

        /** L4: what a held background read answers without a kept copy, as `HttpTransport` answers a held call (b56 S10). */
        val HELD = Reply.Answer(429)

        /**
         * L2: told after every save that was saved (core `Saver`): the app points it at its lanes (app `APP_LANES`, on the
         * app's one slow-down record `APP_HOLDS`). Its lanes exist before anything is read, so no read is missed.
         */
        @Volatile
        var onSaved: () -> Unit = {}
    }
}
