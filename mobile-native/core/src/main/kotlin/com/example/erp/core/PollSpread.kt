package com.example.erp.core

/**
 * b57 (peak design, 8 Dec 2026): a screen that asks the server again and again for one status (the number check, a
 * sign-up's state) waits its gap with a spread of +-20 %, so phones that opened the screen at the same moment drift
 * apart instead of asking together for as long as the screen stays open.
 *
 * Path table (one test per row in PollSpreadTest):
 *
 * | #   | Way in                                   | What happens                                   |
 * |-----|------------------------------------------|------------------------------------------------|
 * | PS1 | the random number is 0                   | 0.8 x the gap                                  |
 * | PS2 | the random number is just under 1        | just under 1.2 x the gap                       |
 * | PS3 | the random number is 0.5                 | the gap itself                                 |
 * | PS4 | a random number outside 0 to 1, or NaN   | kept inside 0.8 to 1.2 x the gap (NaN: the gap) |
 * | PS5 | a gap so short the wait is under 1 s     | 1 s: never a tight loop                         |
 */
object PollSpread {
    /** The wait before the next ask: [gapMs] x 0.8 to 1.2, by [random] (0 to 1, as `Random.nextDouble()` gives). */
    fun of(gapMs: Long, random: Double): Long = (gapMs * (0.8 + 0.4 * (if (random.isNaN()) 0.5 else random.coerceIn(0.0, 1.0)))).toLong().coerceAtLeast(MIN_MS)

    /** The shortest wait ever given. */
    const val MIN_MS = 1_000L
}
