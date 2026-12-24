package com.example.erp.core

/*
 * The open app asks for the start answer by itself (the owner and the MD, 24 December 2026). The offline hours (B46)
 * count from the last start answer, and an app that stayed open asked for none until the next unlock, so Chat, Mail and
 * the kept copies stayed hidden after the signal was back. All times are on the phone's steady clock. Only the open,
 * unlocked and signed-in app asks, and not while the network is known to be lost (Recovery R7); what an answer does is
 * the same as at an unlock, but it is no use of the app (S34).
 *
 * Path table (one test per row in StartAgainTest):
 *
 * | #   | What happens                                              | What the app does                                      |
 * |-----|-----------------------------------------------------------|--------------------------------------------------------|
 * | SA1 | a validated network is back since the last answer and     | the question goes with Recovery's pass (R1: 2 to 12 s   |
 * |     | the last question                                         | after the return), once                                |
 * | SA2 | half of the offline hours passed since the last answer    | the question goes                                      |
 * |     | the phone's clock is behind the server's after a restart  | the answer's time and the end of the hours are later   |
 * |     | (or the phone names no start): the answer seems to come   | by the same: the question still goes half of the hours |
 * |     | later than now                                            | before they end                                        |
 * | SA3 | the last answer, or the last question the app asked by    | the question waits until then, so a network that comes |
 * |     | itself, is less than 5 minutes old (a question of an      | and goes gives one question of its own in 5 minutes    |
 * |     | unlock is not counted here; its answer is)                |                                                        |
 * | SA4 | the offline hours passed (Chat, Mail and copies hidden)   | the question goes at a pass (R5: after about 5, 15 and |
 * |     |                                                           | 60 s, then every 5 minutes); never sooner after the    |
 * |     |                                                           | last failed one than those waits, however many passes  |
 * |     | an answer's time that cannot be (the clock was set back)  | the same waits: past the hours no answer is newer      |
 * | SA5 | an answer came, whoever asked                             | the count starts again                                 |
 */
class StartAgain {
    private var asked: Long? = null

    /** Questions past the offline hours since the last answer; those before the hours never slow the ones after them. */
    private var tries = 0

    /** A question goes at [now]; [hidden]: the offline hours have passed. */
    fun asked(now: Long, hidden: Boolean) {
        asked = now
        if (hidden) tries++
    }

    /**
     * How long until the question goes; 0: now. [answered]: when the last start answer came; null: not known. [limitMs]:
     * the offline hours; [hidden]: they have passed. [returned]: when a validated network last came back. [pass]: a
     * recovery pass runs now.
     */
    fun waitMs(now: Long, answered: Long?, limitMs: Long, hidden: Boolean, returned: Long?, pass: Boolean): Long {
        val answer = (answered ?: (now - limitMs)).coerceAtMost(if (hidden) now - limitMs else now)
        val before = asked
        if (before != null && answer >= before) tries = 0
        if (pass && hidden && (before == null || tries == 0 || now - before >= SOONEST_MS[minOf(tries, SOONEST_MS.size) - 1])) return 0
        val last = maxOf(answer, before ?: answer)
        val due = returned?.takeIf { it > last } ?: (answer + limitMs / 2)
        return (maxOf(due, last + REST_MS) - now).coerceAtLeast(0)
    }

    companion object {
        /** SA3: Recovery's own longest wait. */
        val REST_MS = Recovery.WAITS_MS.last()

        /** SA4: Recovery's waits at their shortest ([Spread.LOW]), so none of its own passes is ever too early. */
        private val SOONEST_MS = Recovery.WAITS_MS.map { (it * Spread.LOW).toLong() }
    }
}
