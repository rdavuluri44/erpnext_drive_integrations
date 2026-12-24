package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Test

/** One test per row of `StartAgain`'s path table. */
class StartAgainTest {
    private val hour = 3_600_000L
    private val minute = 60_000L
    private val again = StartAgain()

    /** The hours are 12, the last answer came at 0. */
    private fun wait(now: Long, answered: Long? = 0, returned: Long? = null, pass: Boolean = false, hidden: Boolean = now > 12 * hour) =
        again.waitMs(now, answered, 12 * hour, hidden, returned, pass)

    private fun ask(now: Long) = again.asked(now, hidden = now > 12 * hour)

    @Test
    fun sa1AReturnedNetworkAsksOnce() {
        assertEquals("nothing yet: half the hours away", 5 * hour, wait(hour))
        assertEquals(0, wait(hour, returned = hour - 1, pass = true))
        ask(hour)
        assertEquals("asked, no answer: not again for the same return", 5 * hour, wait(hour, returned = hour - 1, pass = true))
        assertEquals("a return before the last answer asks nothing", 6 * hour, wait(2 * hour, answered = 2 * hour, returned = 2 * hour - 1, pass = true))
    }

    @Test
    fun sa2HalfOfTheHoursAsk() {
        assertEquals(1, wait(6 * hour - 1))
        assertEquals(0, wait(6 * hour))
        assertEquals("1 hour set, the fewest", 0, again.waitMs(30 * minute, 0, hour, hidden = false, returned = null, pass = false))
        assertEquals("no answer known", 0, wait(7 * hour, answered = null))
    }

    /** Answered at 0 with the phone's clock 8 hours behind the server's: the answer seems to come at 8, and the hours end at 20. */
    @Test
    fun sa2AClockBehindStillAsksHalfOfTheHoursBeforeTheyEnd() {
        fun wait(now: Long, returned: Long? = null) = again.waitMs(now, 8 * hour, 12 * hour, hidden = now > 20 * hour, returned = returned, pass = false)
        // The app looks again when it said it would.
        var now = 0L
        var looks = 0
        while (wait(now) > 0) { now += wait(now); looks++ }
        assertEquals(14 * hour, now)
        assertEquals("not again and again", 3, looks)
        assertEquals("a network back after that time asks as ever", 0, wait(9 * hour, returned = 9 * hour - 1))
    }

    @Test
    fun sa3NeverTwiceInFiveMinutes() {
        assertEquals("the last answer a minute ago", 4 * minute, wait(minute, returned = minute - 1, pass = true))
        assertEquals(0, wait(5 * minute, returned = minute - 1))
        ask(5 * minute)
        assertEquals("the network came back a second time", 3 * minute, wait(7 * minute, returned = 6 * minute, pass = true))
        assertEquals(0, wait(10 * minute, returned = 6 * minute))
        // A network that comes and goes every 10 seconds for an hour, no answer: a question in 5 minutes.
        val start = hour
        val questions = (0 until 360).count { i -> (start + i * 10_000L).let { now -> (wait(now, returned = now - 2_000, pass = true) == 0L).also { if (it) ask(now) } } }
        assertEquals(12, questions)
        // Past half of the hours without an answer: also every 5 minutes.
        ask(6 * hour)
        assertEquals(5 * minute, wait(6 * hour))
    }

    @Test
    fun sa4PastTheHoursThePassesAskAtRecoverysOwnWaits() {
        // Questions without an answer before the hours never slow the passes after them.
        repeat(6) { ask(11 * hour + it * 5 * minute) }
        var now = 12 * hour + 1
        assertEquals("the hours exactly: not passed", false, now - 1 > 12 * hour)
        assertEquals(0, wait(now, pass = true))
        for (ms in longArrayOf(3_500, 10_500, 42_000, 210_000, 210_000)) {
            ask(now)
            assertEquals("a pass too early", true, wait(now + ms - 1, returned = now + 1, pass = true) > 0)
            now += ms
            assertEquals("after $ms ms", 0, wait(now, pass = true))
        }
        ask(now)
        assertEquals("without a pass: the rest", StartAgain.REST_MS, wait(now))
    }

    @Test
    fun sa4AnAnswersTimeInTheFutureKeepsTheWaits() {
        val now = 20 * hour
        for (answered in listOf(now, now + 1, now + 48 * hour)) {
            val rule = StartAgain()
            fun wait(at: Long, pass: Boolean) = rule.waitMs(at, answered + (at - now), 12 * hour, hidden = true, returned = null, pass = pass)
            assertEquals(0, wait(now, pass = true))
            rule.asked(now, hidden = true)
            assertEquals("a pass too early", true, wait(now + 3_499, pass = true) > 0)
            assertEquals(0, wait(now + 3_500, pass = true))
            assertEquals("without a pass: the rest, not half of the hours", StartAgain.REST_MS, wait(now, pass = false))
        }
    }

    @Test
    fun sa5AnAnswerStartsTheCountAgain() {
        repeat(4) { ask(12 * hour + 1 + it) }
        val now = 13 * hour
        assertEquals(6 * hour, wait(now, answered = now, hidden = false, pass = true))
        assertEquals("hidden again later: the first pass asks", 0, wait(26 * hour, answered = now, pass = true))
        ask(26 * hour)
        assertEquals(0, wait(26 * hour + 3_500, answered = now, pass = true))
    }
}
