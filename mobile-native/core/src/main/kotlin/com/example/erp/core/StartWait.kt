package com.example.erp.core

/*
 * The gate after a long time closed (b133, MD 18 December 2026: "it is stopping important approvals"). Past the
 * offline hours nothing kept is shown until the server answers again (rule 7, B46): the app asks the server at once,
 * and until the answer comes this decides what the waiting person reads and when the next try goes by itself. The
 * person never has to tap (MD, 9 Dec: automatic, no human retry); "Try again" stays as an extra. The count of seconds
 * is the time since the gate was entered, on the phone's steady clock. Nothing here reads a sentence: what happened
 * comes from the door's fields.
 *
 * Path table (one test per row in StartWaitTest):
 *
 * | #    | What happens                                             | What the app does                                            |
 * |------|----------------------------------------------------------|--------------------------------------------------------------|
 * | SW1  | the first 5 s of the first try                           | no line: "Checking who you are…" alone                       |
 * | SW2  | 5 s or more without an answer, no try failed yet         | "The company system is slow. Still trying… 7 s"              |
 * | SW3  | a try ended with no answer at all (`Stuck.noAnswer`)     | "No answer from the company system yet. Trying again by      |
 * |      |                                                          | itself… 23 s", whatever the time; nothing kept is shown      |
 * | SW3b | a try ended with an answer that lets the app go no       | "Trying again by itself… 23 s" (neutral: the server did      |
 * |      | further yet (try later, unreadable, unsafe, offline too  | answer; its own sentence is shown beside it)                 |
 * |      | long after a server failure)                             |                                                              |
 * | SW4  | the phone knows it has no network                        | "No signal. It tries again by itself as soon as the phone is |
 * |      |                                                          | connected." (a return of the network is a pass: Recovery R1) |
 * | SW5  | a try failed: the wait before the next one               | 2 s, 4 s, 8 s, 15 s, 30 s, then every 30 s while the screen  |
 * |      |                                                          | is open; each 0.8 to 1.2 times at random ([Spread])          |
 * | SW6  | an answer at any try: In, Out, Update, or Stuck without  | the gate is over: no wait, the count starts again at the     |
 * |      | retry (the person or the admin acts)                     | next gate                                                    |
 * | SW7  | a try is running (Busy)                                  | no wait is set (the try's own time limit ends it: CallLimits)|
 * | SW8  | Stuck with retry and `quick` (no answer or a 5xx, also   | plans the next try (SW5); nothing else plans one             |
 * |      | past the offline hours)                                  |                                                              |
 * | SW9  | Stuck with retry, not `quick` (unreadable start, a       | counts the try, plans none: Recovery's passes keep their     |
 * |      | gateway's 403, a refused safe connection, a paused app)  | pace (5 s, 15 s, 60 s, then every 5 minutes)                 |
 * | SW10 | the screen: one try counted per door change; planned only| [StartTimer]                                                 |
 * |      | while in front; leaving the front or any answer cancels; |                                                              |
 * |      | a due try runs only while the app is unlocked            |                                                              |
 */
class StartWait(private val spread: Spread = Spread.NONE) {
    /** How many tries failed since the gate was entered. */
    var failed = 0
        private set

    /** SW5 to SW8: the wait before the next automatic try after the door moved to [door], or null when none is due. */
    fun next(door: Door): Long? = when {
        door is Door.Stuck && door.retry -> {
            val tried = failed++
            if (door.quick) spread.wait(WAITS_MS[minOf(tried, WAITS_MS.size - 1)], LOW, HIGH) else null
        }
        door is Door.Busy -> null
        else -> { failed = 0; null }
    }

    /** SW1 to SW4: the line under the title after [elapsedMs] at the gate; null: none yet. [online] null: not known. */
    fun line(elapsedMs: Long, online: Boolean?, noAnswer: Boolean): String? = line(elapsedMs, failed, online, noAnswer)

    companion object {
        /** SW1 to SW4 for a screen that knows only the count of [failed] tries and whether the last one got [noAnswer]. */
        fun line(elapsedMs: Long, failed: Int, online: Boolean?, noAnswer: Boolean): String? = when {
            online == false -> NO_SIGNAL
            failed > 0 && noAnswer -> "No answer from the company system yet. Trying again by itself… ${elapsedMs / 1000} s"
            failed > 0 -> "Trying again by itself… ${elapsedMs / 1000} s"
            elapsedMs >= SLOW_AFTER_MS -> "The company system is slow. Still trying… ${elapsedMs / 1000} s"
            else -> null
        }

        const val SLOW_AFTER_MS = 5_000L
        val WAITS_MS = longArrayOf(2_000L, 4_000L, 8_000L, 15_000L, 30_000L)
        const val LOW = 0.8
        const val HIGH = 1.2
        const val NO_SIGNAL = "No signal. It tries again by itself as soon as the phone is connected."
    }
}

/**
 * SW10 (P308): the screen's one planned try, kept apart from Android so it is tested here. [post] adds a try after a
 * wait and does not replace a planned one, so every [post] here follows a [cancel]; [cancel] drops any planned try;
 * [open] says whether the app is unlocked.
 */
class StartTimer(private val wait: StartWait, private val post: (Long) -> Unit, private val cancel: () -> Unit, private val open: () -> Boolean) {
    private var last: Door? = null
    private var inFront = false

    /** The door that caused a change; the same door told twice counts one try. */
    fun moved(door: Door) {
        if (door === last) return
        last = door
        cancel()
        val ms = wait.next(door) ?: return
        if (inFront) post(ms)
    }

    /** The screen came to the front: a quick stuck start left from before is tried at once. */
    fun front() {
        inFront = true
        if ((last as? Door.Stuck)?.let { it.retry && it.quick } == true) {
            cancel()
            post(0)
        }
    }

    /** The screen left the front: nothing stays planned. */
    fun stop() {
        inFront = false
        cancel()
    }

    /** A planned try is due: it runs on [door] only while the app is unlocked and the start is still stuck. */
    fun due(door: Door): Boolean = open() && (door as? Door.Stuck)?.retry == true
}
