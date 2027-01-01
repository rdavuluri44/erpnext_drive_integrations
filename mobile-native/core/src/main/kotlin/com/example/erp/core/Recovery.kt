package com.example.erp.core

/*
 * Automatic recovery (b42; the MD, 6 December 2026: "When the net comes back the app should automatically pick up ...
 * all these should work automatically in the background"). While the app is open and unlocked, one signal, a "pass",
 * tells every screen that could not read something to read it again, every page with a lost answer to ask
 * `request_status`, and the place to be looked for again. Nothing that decides, approves, pays or signs is ever done
 * by a pass: those stay the person's tap. The times are on the phone's steady clock (milliseconds since start), so a
 * change of the phone's time cannot start or stop a pass.
 *
 * Path table (one test per row in RecoveryTest, named by its number):
 *
 * | #   | What happens                                                  | What the app does                                      |
 * |-----|---------------------------------------------------------------|--------------------------------------------------------|
 * | R1  | a validated network returns (after none, or a lost one)       | one pass 2 s later; another return within the 2 s moves |
 * |     |                                                               | it, so a flapping network is one pass                  |
 * | R2  | the app starts, is unlocked, or comes back to the front       | one pass now                                           |
 * | R3  | the app is locked (no data key)                               | no pass; what was due waits for the unlock             |
 * | R4  | causes close together, or a pass just ran                     | at most one pass every 2 s: never a tight loop         |
 * | R5  | something on screen still fails after a pass                  | the next pass after 5 s, 15 s, 60 s, then every 5 min  |
 * | R6  | nothing on screen failed for a minute                         | the waits start again at 5 s                           |
 * | R7  | the network is known to be lost                               | timed passes wait for its return; arriving still fires |
 * | R8  | the network's state learnt at the start, or told again        | no pass: only a return is one                          |
 * | R9  | the fast tries (5 s, 15 s, 60 s) are used up                  | `slow`: the quiet "Try again" shows                    |
 * | R10 | a network return or an arrival                                | the waits start again at 5 s                           |
 * | R11 | a reading failed: no connection, or the server failed         | read again by a pass; signed out, not allowed, switched |
 * |     |                                                               | off, not there, unreadable: not (the person or the     |
 * |     | (b56: or it was asked to slow down, a 429; the hold of        | admin acts), and its "Try again" stays                 |
 * |     | `SlowDown` keeps the pass from sending it early)              |                                                        |
 * | R12 | something has failed for a minute on the steady clock (a      | `slow` too, whatever the step: the quiet "Try again"   |
 * |     | network the phone never marks validated, say)                 | always shows in the end; an arrival starts again       |
 * | R13 | a reading's own answer: no connection, or a server failure    | read again by a pass; any refusal code, signed out,    |
 * |     | without a refusal code                                        | not allowed, not there, a good answer: not             |
 * | R14 | the app's own recovery ([Spread.SHARED]; tests use none)      | R1's 2 s plus 0 to 10 s at random; R5's waits 0.7 to   |
 * |     |                                                               | 1.3 times (Spread S1 to S3); R2's arrival stays now    |
 * | R15 | the server asked to wait (b58: `SlowDown`'s busy hold)       | one pass at the hold's end, not before (a pass then    |
 * |     |                                                               | would only be answered "held"); locked or without a    |
 * |     |                                                               | network: as R3, R7. Said: "Didn't work. Trying..."     |
 * |     |                                                               | ([byItself])                                           |
 * | L1  | the place is still being read                                 | nothing more is asked                                  |
 * | L2  | a fix inside the site, or found where no fence is set         | done                                                   |
 * | L3  | a fix the phone marks as made up                              | done: the person reads it                              |
 * | L4  | a fix not exact enough, or outside the site, within the 20 s  | asked again in 3 s                                     |
 * | L5  | a fix not exact enough, or outside the site, after the 20 s   | asked again at the next pass                           |
 * | L6  | the phone's location is switched off                          | asked again every 3 s (a switch check, no satellites)  |
 * | L7  | no fix in the 20 s                                            | asked again at the next pass                           |
 * | L8  | not allowed, or the person chose to go on without a place     | done: the person acts                                  |
 * | L9  | an answer to an automatic ask                                 | a newer fix replaces what is shown, unless it is not    |
 * |     |                                                               | exact enough and the shown one is; no place never      |
 * |     |                                                               | replaces a fix                                         |
 * | A1  | a lost answer: `request_status` says `done`                   | it had arrived: settled, nothing is sent               |
 * | A2  | `in_progress`, or an answer that cannot be read               | asked again at the next pass; nothing is sent          |
 * | A3  | `not_received`                                                | the screen sends nothing by itself: the person's "Try  |
 * |     |                                                               | again". OUT-2: an own check-in or check-out kept in    |
 * |     |                                                               | the outbox (OB8) is sent again, unchanged, by the      |
 * |     |                                                               | outbox at the passes (MainActivity, OutboxStore I4)    |
 */
class Recovery(private val spread: Spread = Spread.NONE) {
    private enum class Kind { NOW, NETWORK, RETRY }

    private var due: Long? = null
    private var kind = Kind.NOW
    private var lastPass: Long? = null
    private var step = 0
    private var online: Boolean? = null
    private var failing = false
    private var lastFail: Long? = null
    private var since: Long? = null
    private var long = false

    /** R9, R12: the fast tries are used up, or something failed for a minute: a quiet "Try again" beside the automatic ones. */
    val slow: Boolean get() = step >= WAITS_MS.size || long

    /** b133: the network's state as last told ([known], [network]); null: not told yet. */
    val isOnline: Boolean? get() = online

    /** R8: the network's state as the phone knows it at the start; never a pass by itself. */
    fun known(validated: Boolean) {
        online = validated
    }

    /** R1, R7, R8, R10: the network's state changed (or was told again). Only a return to validated is a pass. */
    fun network(validated: Boolean, now: Long) {
        val back = validated && online != true
        online = validated
        if (!back) return
        restart()
        if (due == null || kind != Kind.NOW) {
            // b56 S3: 0 to 10 s more at random, so the phones of one site do not all ask in the same second.
            due = now + SETTLE_MS + spread.first()
            kind = Kind.NETWORK
        }
    }

    /** R2, R10: the app started, was unlocked, or came back to the front. */
    fun arrived(now: Long) {
        restart()
        due = now
        kind = Kind.NOW
    }

    /**
     * R5, R6: whether anything on screen fails now, told at every tick. A new failure (the first, or the first after a
     * pass) sets the next wait; the waits start again when nothing failed, and no pass ran, for [CALM_MS].
     */
    fun failing(yes: Boolean, now: Long) {
        if (!yes) {
            if (failing && kind == Kind.RETRY) due = null
            failing = false
            return
        }
        val calm = listOfNotNull(lastFail, lastPass).all { now - it >= CALM_MS }
        lastFail = now
        // R12: failing since when (a calm minute starts it again), on the steady clock.
        val first = since?.takeIf { !calm } ?: now
        since = first
        long = now - first >= SLOW_MS
        if (failing) return
        failing = true
        if (calm) step = 0
        if (due == null) {
            // b56 S1: each wait spread (0.7 to 1.3 times, never under 1 s).
            due = now + spread.wait(WAITS_MS[minOf(step, WAITS_MS.size - 1)])
            kind = Kind.RETRY
            step++
        }
    }

    /**
     * R15: the busy hold has [leftMs] to go at [now] (told at every tick; 0: none): the next pass is at its end, not
     * before. Told again with the same end, nothing changes; after the pass, a hold that is over sets nothing.
     */
    fun held(leftMs: Long, now: Long) {
        if (leftMs <= 0) return
        val end = now + leftMs
        val at = due
        if (at == null || at < end) {
            due = end
            kind = Kind.NETWORK
        }
    }

    /** R10: the waits, and R12's minute, start again. */
    private fun restart() {
        step = 0
        since = null
        long = false
    }

    /** R3, R4, R7: whether a pass goes now. [open]: the app is unlocked (the data key exists). */
    fun pass(now: Long, open: Boolean): Boolean {
        val at = due ?: return false
        if (!open || now < at) return false
        if (kind != Kind.NOW && online == false) return false
        val last = lastPass
        if (last != null && now - last < GAP_MS) return false
        due = null
        lastPass = now
        // A failure seen after this pass is a new one (R5): it sets the next wait.
        failing = false
        return true
    }

    companion object {
        /** R1: how long a returned network must stay before the pass. */
        const val SETTLE_MS = 2_000L

        /** R4: the shortest time between two passes. */
        const val GAP_MS = 2_000L

        /** R5: the waits after a pass that did not help; the last one repeats. */
        val WAITS_MS = longArrayOf(5_000L, 15_000L, 60_000L, 300_000L)

        /** R6: this long without a failure, and the waits start again at the first. */
        const val CALM_MS = 60_000L

        /** R12: this long failing, and the quiet "Try again" shows whatever the step. */
        const val SLOW_MS = 60_000L

        /** R11: whether a reading that failed for [why] is read again by a pass. */
        fun auto(why: Why): Boolean = why == Why.NO_CONNECTION || why == Why.SERVER_FAILED || why == Why.SLOW_DOWN

        /** R13: whether a reading that got [reply] is read again by a pass: never a refusal (any `code`) or a good answer. */
        fun retries(reply: Reply): Boolean =
            (reply !is Reply.Answer || reply.fields["code"] == null) && HrRead.why(reply)?.let(::auto) == true

        /**
         * R13, R15: why a page that keeps a server failure's "Try again" (the admin's lists, Files) still reads again by
         * itself after [reply]: no connection, or asked to wait. null: anything else, a server failure too.
         */
        fun waits(reply: Reply): Why? = HrRead.why(reply)?.takeIf { (it == Why.NO_CONNECTION || it == Why.SLOW_DOWN) && retries(reply) }

        /**
         * Whether a list read before still helps after [reply]: nothing was refused, the company system was not reached,
         * asked to wait or failed (a 5xx without a code). A refusal, by its status or any code, and an unsafe connection: no.
         */
        fun keeps(reply: Reply): Boolean = waits(reply) != null || (reply is Reply.Answer && reply.status >= 500 && reply.fields["code"] == null)

        /** Said under a reading that found no connection; a pass reads it again (R11). */
        const val BY_ITSELF = "Check your connection."

        /** Said under a reading that failed for another reason, only while the app reads it again by itself. */
        const val BY_ITSELF_SOON = "Didn't work. Trying..."

        /** Said of a reading once the app's own tries did not help, beside "Try again"; never of something sent or signed. */
        const val NOT_HELPED = "Didn't work."

        /** Beside the answer to something sent or signed "Didn't work." could be taken for that answer: these words stay there. */
        const val AFTER_SEND = "It is read again by itself shortly."

        /** R11, R12, R15: what is said under a reading that failed for [why] and is read again by itself; [slow]: its tries slowed down. */
        fun byItself(why: Why, slow: Boolean = false): String = when {
            why == Why.NO_CONNECTION -> BY_ITSELF
            slow -> NOT_HELPED
            else -> BY_ITSELF_SOON
        }

        // ---- The place (L rows).

        /** L4, L6: the wait before the place is asked again. */
        const val PLACE_SOON_MS = 3_000L

        /** L4, L5, L7: the phone's own wait for a fix (PhoneSenses' limit), and the window of quick asks. */
        const val PLACE_WINDOW_MS = 20_000L

        /** L1 to L8: what comes after [place] (null: still being read), read as [kind], [searchingMs] after the search began. */
        fun placeNext(place: PlaceRead?, kind: PlaceKind?, searchingMs: Long): PlaceNext = when {
            place == null -> PlaceNext.WAIT
            place is PlaceRead.Missing -> when (place.why) {
                NoPlace.LOCATION_OFF -> PlaceNext.SOON
                NoPlace.NO_FIX -> PlaceNext.ON_PASS
                NoPlace.PERMISSION_REFUSED, NoPlace.CHOSEN -> PlaceNext.DONE
            }
            kind == PlaceKind.INEXACT || kind == PlaceKind.OUTSIDE -> if (searchingMs < PLACE_WINDOW_MS) PlaceNext.SOON else PlaceNext.ON_PASS
            else -> PlaceNext.DONE
        }

        /** L9: what is shown after an automatic ask answered [new] while [old] was shown; [inexact]: the site's "not exact enough". */
        fun better(old: PlaceRead?, new: PlaceRead, inexact: (PlaceRead.Fix) -> Boolean): PlaceRead = when {
            old !is PlaceRead.Fix -> new
            new !is PlaceRead.Fix -> old
            inexact(new) && !inexact(old) -> old
            else -> new
        }

        /** What the place line adds while the app looks again by itself (L4 to L7); null when nothing is looked for. */
        fun placeWaiting(next: PlaceNext, place: PlaceRead?): String? = when {
            next == PlaceNext.SOON && place is PlaceRead.Missing -> "It is read by itself once location is switched on."
            place is PlaceRead.Fix && (next == PlaceNext.SOON || next == PlaceNext.ON_PASS) -> STILL_FINDING
            next == PlaceNext.ON_PASS -> "The app keeps looking by itself."
            else -> null
        }

        /** The place while it is read (L1). */
        const val FINDING = "Finding your location…"
        const val STILL_FINDING = "Still finding your location…"

        // ---- A lost answer (A rows).

        /** A1 to A3: what a lost answer's `request_status` leads to; [status] null: it could not be read. */
        fun lost(status: RequestStatus?): LostNext = when (status?.state) {
            RequestProgress.DONE -> LostNext.ARRIVED
            RequestProgress.NOT_RECEIVED -> LostNext.PERSON
            RequestProgress.IN_PROGRESS, null -> LostNext.ASK_AGAIN
        }

        /** A1: said once the server had it. [where] is the page that shows it. */
        fun arrived(where: String): String = "It arrived and is saved once. See $where."

        /** A3: said when the server never got it. */
        const val NOT_RECEIVED = "It did not arrive, so nothing is saved yet. Try again sends it now, once."

        /** A2: said while the app asks by itself. */
        const val ASKING = "Checking by itself whether it arrived."
    }
}

/** What comes after a place (L rows). */
enum class PlaceNext {
    /** L1: an ask is on its way. */
    WAIT,

    /** L2, L3, L8: nothing more is asked by itself. */
    DONE,

    /** L4, L6: asked again in [Recovery.PLACE_SOON_MS]. */
    SOON,

    /** L5, L7: asked again at the next pass. */
    ON_PASS,
}

/** What comes after a lost answer's `request_status` (A rows). */
enum class LostNext { ARRIVED, ASK_AGAIN, PERSON }
