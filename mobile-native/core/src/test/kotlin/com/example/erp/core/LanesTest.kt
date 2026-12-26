package com.example.erp.core

import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Lanes.kt. */
class LanesTest {
    private var now = 1_000_000L
    private val slowDown = SlowDown { now }
    private val lanes = Lanes(slowDown) { now }
    private val wall = 1_765_000_000_000L
    private val ok = Reply.Answer(200, fields = mapOf("value" to "1"))
    private val sent = AtomicInteger()

    private fun send(): Reply = ok.also { sent.incrementAndGet() }

    private fun read(name: String? = "a") = lanes.read(name, { Lanes.HELD }, ::send)

    private fun busy(seconds: Int, method: String = "app.get_result") = slowDown.note(method, 429, "$seconds", wall)

    @Test
    fun l1_attendanceIsNeverHeldByTheBusyHold() {
        busy(60)
        assertTrue(slowDown.busyMs() > 0)
        // The outbox asks only its own call's hold (OutboxStore, HttpTransport S10): another call's 429 never holds it.
        assertFalse(slowDown.held(Attendance.CHECK_IN))
        assertTrue(slowDown.held("app.get_result"))
    }

    @Test
    fun l2_aTapIsNeverHeldBehindBackgroundReads() {
        val gate = CountDownLatch(1)
        val onWay = AtomicInteger()
        val threads = List(3) { n ->
            Thread { lanes.read("r$n", { Lanes.HELD }) { onWay.incrementAndGet(); gate.await(10, TimeUnit.SECONDS); ok } }.apply { start() }
        }
        val until = System.currentTimeMillis() + 10_000
        while (onWay.get() < 2 && System.currentTimeMillis() < until) Thread.sleep(10)
        // Two background reads on their way and a third waiting for a place: the tap answers at once.
        val started = System.nanoTime()
        assertSame(ok, lanes.tap(::send))
        assertTrue((System.nanoTime() - started) / 1_000_000 < 1_000)
        assertEquals("the third still waits", 2, onWay.get())
        // During the busy hold too: a tap is one try at once (each call's own hold is HttpTransport's, b56 S10).
        busy(60)
        assertSame(ok, lanes.tap(::send))
        assertEquals(2, sent.get())
        gate.countDown()
        threads.forEach { it.join(10_000) }
    }

    @Test
    fun l3_atMostTwoBackgroundReadsAtOnce() {
        val onWay = AtomicInteger()
        val most = AtomicInteger()
        val threads = List(6) { n ->
            Thread {
                lanes.read("r$n", { Lanes.HELD }) {
                    most.accumulateAndGet(onWay.incrementAndGet(), ::maxOf)
                    Thread.sleep(50)
                    onWay.decrementAndGet()
                    ok
                }
            }.apply { start() }
        }
        threads.forEach { it.join(10_000) }
        assertEquals(Lanes.READS, most.get())
    }

    @Test
    fun l4_busyThenFree() {
        busy(10)
        assertSame("held: answered at once, not sent", Lanes.HELD, read())
        assertEquals(0, sent.get())
        now += 9_999
        assertSame(Lanes.HELD, read())
        now += 1
        assertSame(ok, read())
        assertEquals(1, sent.get())
    }

    @Test
    fun l5_aRepeatWithinSecondsIsSkippedUntilATap() {
        read()
        now += Lanes.REPEAT_MS - 1
        assertSame(ok, read())
        assertEquals("the repeat is not sent", 1, sent.get())
        read("b")
        assertEquals("another read is", 2, sent.get())
        lanes.tap()
        read()
        assertEquals("after a tap it is read anew", 3, sent.get())
        now += Lanes.REPEAT_MS
        read()
        assertEquals("after the few seconds too", 4, sent.get())
        read(null)
        read(null)
        assertEquals("a read without a name is never skipped", 6, sent.get())
        // A save that was saved (a decision, a task done) is a tap too: the app's own lanes forget what they just read.
        lanes.tap()
        Lanes.onSaved = lanes::tap
        lanes.read("saved", { Lanes.HELD }, ::send)
        lanes.read("saved", { Lanes.HELD }, ::send)
        assertEquals("the repeat is not sent", 7, sent.get())
        assertEquals(Outcome.SAVED, Saver(Tracer()) { _, _, _ -> Reply.Answer(200, fields = mapOf("ok" to "true")) }.save("req-0000000000000058", "Approve", "app.decide", emptyMap()).outcome)
        lanes.read("saved", { Lanes.HELD }, ::send)
        assertEquals("after the save it is read anew", 8, sent.get())
        Lanes.onSaved = {}
        // A tap or the lock (the app's lock taps) while a read is on its way: answered, never kept for L5.
        lanes.read("late", { Lanes.HELD }) { sent.incrementAndGet(); lanes.tap(); ok }
        assertSame(ok, lanes.read("late", { Lanes.HELD }, ::send))
        assertEquals("read anew after the lock", 10, sent.get())
        // A refusal or no connection is never handed out again.
        lanes.read("c", { Lanes.HELD }) { sent.incrementAndGet(); Reply.NoConnection("x") }
        lanes.read("c", { Lanes.HELD }) { sent.incrementAndGet(); Reply.NoConnection("x") }
        assertEquals(12, sent.get())
    }

    @Test
    fun l6_bigTransfersOneAtATime() {
        val onWay = AtomicInteger()
        val most = AtomicInteger()
        val threads = List(3) {
            Thread { lanes.big({ false }) { most.accumulateAndGet(onWay.incrementAndGet(), ::maxOf); Thread.sleep(50); onWay.decrementAndGet() } }.apply { start() }
        }
        threads.forEach { it.join(10_000) }
        assertEquals(1, most.get())
    }

    @Test
    fun l7_aBigTransferIsPausedWhileMarksWaitOrTheHoldIsOn() {
        var marks = 3
        val pauses = mutableListOf<Long>()
        val got = lanes.big({ marks-- > 0 }, { pauses += it; now += it }) { "file" }
        assertEquals("file", got)
        assertEquals(listOf(Lanes.STEP_MS, Lanes.STEP_MS, Lanes.STEP_MS), pauses)
        // The busy hold pauses it as well, until the hold is over.
        busy(5)
        pauses.clear()
        lanes.big({ false }, { pauses += it; now += it }) { "file" }
        assertEquals(5, pauses.size)
        // A mark that never goes pauses it at most PAUSE_MAX_MS.
        pauses.clear()
        assertEquals("file", lanes.big({ true }, { pauses += it; now += it }) { "file" })
        assertEquals(Lanes.PAUSE_MAX_MS / Lanes.STEP_MS, pauses.size.toLong())
    }

    @Test
    fun l8_oneSharedHoldTheLatestWins() {
        busy(10, "app.one")
        busy(30, "app.two")
        busy(20, "app.three")
        assertEquals(30_000L, slowDown.busyMs())
        // b56 S8: nothing to read is no hold.
        slowDown.note("app.four", 429, null, wall)
        slowDown.note("app.five", 500, "99", wall)
        assertEquals(30_000L, slowDown.busyMs())
        slowDown.note("app.six", 503, "40", wall)
        assertEquals(40_000L, slowDown.busyMs())
    }

    @Test
    fun l9_signOutDuringTheHoldClearsIt() {
        busy(60)
        read("x").let { assertSame(Lanes.HELD, it) }
        lanes.clear()
        assertEquals(0L, slowDown.busyMs())
        assertSame(ok, read())
        assertEquals(1, sent.get())
        // The answers kept for L5 went too.
        lanes.clear()
        read()
        assertEquals(2, sent.get())
        // Each call's own hold (b56) is not the busy hold: it stays.
        busy(60, "app.own")
        lanes.clear()
        assertTrue(slowDown.held("app.own"))
        // A read on its way during the sign-out is answered, never kept for the next person.
        lanes.read("wipe", { Lanes.HELD }) { sent.incrementAndGet(); lanes.clear(); ok }
        lanes.read("wipe", { Lanes.HELD }, ::send)
        assertEquals("read anew after the sign-out", 4, sent.get())
    }

    @Test
    fun l10_aClockChangeDuringTheHoldKeepsItsLength() {
        // Retry-After as a date: read once against the phone's clock then, then counted on the steady clock.
        val date = DateTimeFormatter.RFC_1123_DATE_TIME.format(Instant.ofEpochMilli(wall + 60_000).atZone(ZoneOffset.UTC))
        slowDown.note("app.x", 503, date, wall)
        assertEquals(60_000L, slowDown.busyMs())
        // The person sets the phone's clock a day ahead or back: the steady clock does not move, the hold stays.
        now += 30_000
        assertEquals(30_000L, slowDown.busyMs())
        assertSame(Lanes.HELD, read())
        now += 30_000
        assertSame(ok, read())
    }

    @Test
    fun l11_aSlotSharesTheCapAndTheHoldAndIsNeverKept() {
        // Two background reads hold both places: the slot waits for one.
        val gate = CountDownLatch(1)
        val onWay = AtomicInteger()
        val threads = List(2) { n -> Thread { lanes.read("r$n", { Lanes.HELD }) { onWay.incrementAndGet(); gate.await(10, TimeUnit.SECONDS); ok } }.apply { start() } }
        val until = System.currentTimeMillis() + 10_000
        while (onWay.get() < 2 && System.currentTimeMillis() < until) Thread.sleep(10)
        val slotDone = AtomicInteger()
        val slot = Thread { lanes.slot({ "held" }) { slotDone.incrementAndGet(); "read" } }.apply { start() }
        Thread.sleep(200)
        assertEquals("waits for a place", 0, slotDone.get())
        gate.countDown()
        threads.forEach { it.join(10_000) }
        slot.join(10_000)
        assertEquals(1, slotDone.get())
        // Read each time (its answer is its own, never handed out again), and held during the busy hold.
        assertEquals("read", lanes.slot({ "held" }) { "read" })
        assertEquals("read", lanes.slot({ "held" }) { "read" })
        busy(10)
        assertEquals("held", lanes.slot({ "held" }) { "read" })
    }

    @Test
    fun l12_theUpdateIsToldThatAnotherFileWaitsAndWaitsOnlyWhileWanted() {
        val until = System.currentTimeMillis() + 10_000
        fun wait(what: () -> Boolean) { while (!what() && System.currentTimeMillis() < until) Thread.sleep(10); assertEquals(true, what()) }
        assertEquals(false, lanes.bigTaken || lanes.bigWanted)
        // The update has the place; a face file asks for it: seen, and served as soon as the update ends.
        val done = AtomicInteger()
        var other: Thread? = null
        assertEquals("part", lanes.bigWhile({ true }, { false }) {
            other = Thread { lanes.big({ false }) { done.incrementAndGet() } }.apply { start() }
            wait { lanes.bigWanted }
            "part"
        })
        other!!.join(10_000)
        assertEquals(1, done.get())
        // The other way round: the update waits, and "Stop" ends the wait although the place is still taken.
        val gate = CountDownLatch(1)
        val face = Thread { lanes.big({ false }) { gate.await(10, TimeUnit.SECONDS) } }.apply { start() }
        wait { lanes.bigTaken }
        var asked = 0
        assertEquals(null, lanes.bigWhile<String>({ asked++ == 0 }, { false }) { error("sent although stopped") })
        gate.countDown()
        face.join(10_000)
        // Stopped while unsent marks pause it: not sent either.
        assertEquals(null, lanes.bigWhile<String>({ false }, { true }, { error("paused although stopped") }) { error("sent although stopped") })
        assertEquals(false, lanes.bigTaken)
    }
}
