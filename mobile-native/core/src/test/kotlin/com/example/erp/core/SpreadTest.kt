package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import kotlin.random.Random

/** One test per row of the path table in Spread.kt. */
class SpreadTest {
    private val waits = Recovery.WAITS_MS.toList() + listOf(5_000L, 20_000L, 15 * 60_000L)

    @Test
    fun s1_anAutomaticWaitStaysInsideItsBounds() {
        val spread = Spread(Random(1)::nextDouble)
        for (base in waits) repeat(500) {
            val got = spread.wait(base)
            assertTrue("$base -> $got", got >= (base * Spread.LOW).toLong() && got <= (base * Spread.HIGH).toLong())
        }
        assertEquals(3_500L, Spread { 0.0 }.wait(5_000))
        assertEquals(6_500L, Spread { 1.0 }.wait(5_000))
        assertEquals("a broken source is held inside the bounds", 6_500L, Spread { 7.0 }.wait(5_000))
    }

    @Test
    fun s2_neverShorterThanOneSecond() {
        assertEquals(1_000L, Spread { 0.0 }.wait(1_200))
        assertEquals("already under 1 s: left as it is", 500L, Spread { 0.0 }.wait(500))
        assertEquals(0L, Spread { 0.0 }.wait(0))
        val spread = Spread(Random(2)::nextDouble)
        repeat(1_000) { assertTrue(spread.wait(1_001 + it.toLong()) >= Spread.MIN_MS) }
    }

    @Test
    fun s3_signalBackWaitsZeroToTenSecondsMore() {
        val spread = Spread(Random(3)::nextDouble)
        val firsts = List(1_000) { spread.first() }
        assertTrue(firsts.all { it in 0..Spread.FIRST_MS })
        assertTrue("spread over the 10 s", firsts.max() - firsts.min() > 8_000)
        assertEquals(0L, Spread { 0.0 }.first())
    }

    @Test
    fun s3b_signalBackSendsUnsentWorkZeroToSixtySecondsLater() {
        val spread = Spread(Random(4)::nextDouble)
        val firsts = List(1_000) { spread.firstSend() }
        assertTrue(firsts.all { it in 0..Spread.FIRST_SEND_MS })
        assertTrue("spread over the minute", firsts.max() - firsts.min() > 50_000)
        // 50 phones on one tower: at most a few in any one second.
        val starts = List(50) { Spread(Random(100 + it)::nextDouble).firstSend() }
        assertTrue(starts.groupBy { it / 1_000 }.values.maxOf { it.size } <= 5)
        assertEquals(60_000L, Spread.FIRST_SEND_MS)
    }

    @Test
    fun s4_twoPhonesGetDifferentTimes() {
        val one = Spread(Random(11)::nextDouble)
        val two = Spread(Random(12)::nextDouble)
        assertNotEquals(List(10) { one.wait(60_000) }, List(10) { two.wait(60_000) })
        assertNotEquals(List(10) { one.first() }, List(10) { two.first() })
        // 200 phones at one site: their first tries are spread, not in one second.
        val starts = List(200) { Spread(Random(it)::nextDouble).first() }
        assertTrue(starts.groupBy { it / 1_000 }.values.maxOf { it.size } < 50)
    }

    @Test
    fun s5_noSpreadIsExact() {
        for (base in waits) assertEquals(base, Spread.NONE.wait(base))
        assertEquals(0L, Spread.NONE.first())
        assertEquals(0L, Spread.NONE.firstSend())
    }

    private var now = 1_000L
    private val hold = SlowDown { now }
    private val wall = Instant.parse("2026-12-08T10:00:00Z").toEpochMilli()

    @Test
    fun s6_retryAfterSecondsHoldsThatCall() {
        hold.note("m", 429, "120", wall)
        assertEquals(120_000L, hold.leftMs("m"))
        now += 119_000
        assertTrue(hold.held("m"))
        hold.note("n", 503, " 5 ", wall)
        assertEquals(5_000L, hold.leftMs("n"))
    }

    @Test
    fun s7_retryAfterDateHoldsUntilThen() {
        val date = DateTimeFormatter.RFC_1123_DATE_TIME.format(Instant.ofEpochMilli(wall + 90_000).atOffset(ZoneOffset.UTC))
        assertEquals(90_000L, SlowDown.retryAfterMs(date, wall))
        assertEquals(90_000L, SlowDown.retryAfterMs("Tue, 08 Dec 2026 10:01:30 GMT", wall))
        hold.note("m", 503, date, wall)
        assertEquals(90_000L, hold.leftMs("m"))
    }

    @Test
    fun s8_badValuesAndOtherStatusesAreIgnored() {
        for (bad in listOf(null, "", "  ", "0", "-5", "1.5", "soon", "Tue, 08 Dec 2026 09:59:00 GMT", "Tue, 99 Dec 2026 10:00:00 GMT", "1".repeat(80))) {
            assertNull("'$bad'", SlowDown.retryAfterMs(bad, wall))
            hold.note("m", 429, bad, wall)
        }
        hold.note("m", 500, "60", wall)
        hold.note("m", 200, "60", wall)
        hold.note("m", 404, "60", wall)
        assertFalse(hold.held("m"))
    }

    @Test
    fun s9_capThirtyMinutes() {
        assertEquals(SlowDown.CAP_MS, SlowDown.retryAfterMs("3600", wall))
        assertEquals(SlowDown.CAP_MS, SlowDown.retryAfterMs("99999999999999999999", wall))
        assertEquals(SlowDown.CAP_MS, SlowDown.retryAfterMs("Wed, 09 Dec 2026 10:00:00 GMT", wall))
        assertEquals(1_800_000L, SlowDown.CAP_MS)
    }

    @Test
    fun s10_aHeldCallIsHeldForTapsTooAndTheLongerHoldWins() {
        hold.note("m", 429, "60", wall)
        hold.note("m", 429, "10", wall)
        assertEquals(60_000L, hold.leftMs("m"))
        assertEquals("Please try again later.", SlowDown.SLOW_DOWN)
        // Reads have words of their own, and a pass reads them again (the hold keeps it from sending early).
        assertEquals(Why.SLOW_DOWN, HrRead.why(Reply.Answer(429)))
        assertEquals("a reading; a save keeps its own words", "Didn't work.", Why.SLOW_DOWN.sentence)
        assertTrue(Recovery.retries(Reply.Answer(429)))
        // A task step: as a lost answer (review S3, S4): it keeps its request ID and is kept as a late save.
        val step = Saver(Tracer()) { _, _, _ -> Reply.Answer(429) }.save("req_0123456789abcdef", "Start", Tasks.ACT, emptyMap())
        assertEquals(TaskResult.Lost(SlowDown.SLOW_DOWN), Tasks.written(step, null, null) { "Saved." })
        // A save answered "slow down" without a code is not a refusal for good: the outbox keeps it and stops the run.
        val saved = Saver(Tracer()) { _, _, _ -> Reply.Answer(429) }.save("req_0123456789abcdef", "Check-in", "m", emptyMap())
        assertTrue(saved.slowDown)
        assertEquals(SlowDown.SLOW_DOWN, saved.sentence)
        val item = Pending("req_0123456789abcdef", "m", emptyMap(), "Check-in", "doc", "key", "me", 0)
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item, saved, null))
        // With a code it is still that code's refusal (a limit the server names).
        val limit = Saver(Tracer()) { _, _, _ -> Reply.Answer(429, fields = mapOf("code" to "limit_reached")) }.save("req_0123456789abcdef", "x", "m", emptyMap())
        assertEquals(Outcome.REFUSED, limit.outcome)
        assertTrue("still kept by the outbox", limit.slowDown)
        assertEquals(Settled.Keep(stop = true), Outbox.settle(item, limit, "limit_reached"))
        // A 503 is a server failure: kept too. Another 4xx is a refusal, not "slow down" (kept or cleared by Outbox OB3, OB10).
        val busy = Saver(Tracer()) { _, _, _ -> Reply.Answer(503) }.save("req_0123456789abcdef", "x", "m", emptyMap())
        assertTrue(Outbox.settle(item, busy, null) is Settled.Keep)
        val bad = Saver(Tracer()) { _, _, _ -> Reply.Answer(417) }.save("req_0123456789abcdef", "x", "m", emptyMap())
        assertFalse(bad.slowDown)
        assertEquals(Settled.Keep(stop = false, soon = false), Outbox.settle(item, bad, null))
    }

    @Test
    fun s11_theHoldEndsAndOtherCallsGo() {
        hold.note("m", 429, "60", wall)
        assertFalse("another call", hold.held("other"))
        now += 60_000
        assertFalse(hold.held("m"))
        assertEquals(0L, hold.leftMs("m"))
    }
}
