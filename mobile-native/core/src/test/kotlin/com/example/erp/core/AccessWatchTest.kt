package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of `AccessWatch`'s path table, and what is finished first. */
class AccessWatchTest {
    private val minute = 60_000L
    private val watch = AccessWatch()

    /** A start answer with [number], asked for just now. */
    private fun start(number: String?, now: Long = 0) = watch.started(number, watch.begin(), now)

    @Test
    fun aw1WithoutANumberNothingIsAskedOrCompared() {
        watch.front()
        assertFalse(watch.asks(0))
        assertFalse(watch.heard("7", 0))
        for (none in listOf(null, "", "-1", "1.5", "x", "9".repeat(19))) {
            assertFalse("$none", start(none))
            watch.front()
            assertFalse("$none", watch.asks(10 * minute))
        }
    }

    @Test
    fun aw2TheFrontAsksWithTheNextCall() {
        start("7")
        assertFalse(watch.asks(1))
        watch.front()
        assertTrue(watch.asks(2))
        assertFalse("one call, not each of several", watch.asks(3))
        watch.heard("7", 4)
        assertFalse(watch.asks(5 * minute))
    }

    @Test
    fun aw3EveryFewMinutesOneCallAsks() {
        start("7")
        assertFalse(watch.asks(5 * minute - 1))
        assertTrue(watch.asks(5 * minute))
        assertFalse(watch.asks(5 * minute + 1))
    }

    @Test
    fun aw4AQuestionWithoutAnAnswerIsAskedAgain() {
        start("7")
        watch.front()
        assertTrue(watch.asks(0))
        assertFalse(watch.heard(null, 1))
        assertFalse(watch.asks(29_999))
        assertTrue(watch.asks(30_000))
    }

    @Test
    fun aw5TheSameNumberIsNothing() {
        start("7")
        assertTrue(watch.asks(5 * minute))
        assertFalse(watch.heard("7", 5 * minute))
        assertFalse(watch.owed)
        assertFalse("the minutes begin again", watch.asks(9 * minute))
        assertTrue(watch.asks(10 * minute))
    }

    @Test
    fun aw6AnotherNumberOwesTheStartAnswerAndGivesNothing() {
        start("7")
        assertTrue(watch.heard("8", 1))
        assertTrue(watch.owed)
        assertTrue("until one came", watch.owed)
        assertTrue("told with that answer", start("8", 2))
        assertFalse(watch.owed)
    }

    @Test
    fun aw7TheAlertOwesTheStartAnswer() {
        start("7")
        watch.alert()
        assertTrue(watch.owed)
        assertFalse("nothing the app did not know: nothing is said", start("7"))
        assertFalse(watch.owed)
    }

    @Test
    fun aw8AndAw9AChangedNumberIsSaidOnce() {
        assertFalse("the first start answer", start("7"))
        assertTrue(start("8"))
        assertFalse(start("8"))
    }

    @Test
    fun aw10AnAlertDuringAStartAnswerStaysOwed() {
        start("7")
        val begun = watch.begin()
        watch.alert()
        assertFalse("asked before the change", watch.started("7", begun, 1))
        assertTrue(watch.owed)
        assertTrue(start("8"))
        assertFalse(watch.owed)
    }

    @Test
    fun aw11AStartAnswerKeptOnThePhone() {
        watch.kept("7")
        assertTrue("changed since the last time the app was open", start("8"))
        watch.kept("7")
        assertFalse("the server's own answer stays", watch.heard("8", 1))
    }

    @Test
    fun aw12SignedOutForgetsEverything() {
        start("7")
        watch.alert()
        watch.forget()
        assertFalse(watch.owed)
        assertFalse(watch.asks(10 * minute))
        assertFalse("the next person's first answer", start("8"))
    }

    @Test
    fun whatIsOpenIsFinishedFirst() {
        var now = 0L
        val work = OpenWork { now }
        assertFalse(work.busy)
        work.begin()
        work.begin()
        work.end()
        now = 60_000
        assertTrue("one is still open", work.busy)
        work.end()
        assertTrue("and what follows it", work.busy)
        now += OpenWork.SETTLE_MS - 1
        assertTrue(work.busy)
        now++
        assertFalse(work.busy)
        now = 0
        assertFalse("a clock that began anew holds nothing back", work.busy)
        work.end()
        work.begin()
        assertTrue("an end too many never hides an open one", work.busy)
    }

    /** The sentences as the owner agreed them (25 December 2026). */
    @Test
    fun theAgreedSentences() {
        assertEquals("Your access has changed. The app is up to date.", AccessWatch.UP_TO_DATE)
        assertEquals("Your access in the app has changed.", Alerts.ACCESS_WORDS)
    }
}
