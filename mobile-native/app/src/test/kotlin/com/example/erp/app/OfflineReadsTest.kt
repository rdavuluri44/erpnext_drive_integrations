package com.example.erp.app

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** b55: a screen's read always ends within [OfflineReads.limitMs], also when the server never answers. */
class OfflineReadsTest {
    private val never = CountDownLatch(1)

    @Before
    fun short() {
        OfflineReads.limitMs = 300
    }

    @After
    fun back() {
        never.countDown()
        OfflineReads.limitMs = OfflineReads.LIMIT_MS
    }

    /** A call that would wait for ever unless its read is past its time (then it answers at once, as [KeptCopies.around]). */
    private fun call(): String = if (OfflineReads.current()?.late == true) "late" else "slow".also { never.await(30, TimeUnit.SECONDS) }

    @Test
    fun aReadThatNeverAnswersEndsAsLateAndKeepsNothing() = runBlocking {
        var kept = false
        val started = System.nanoTime()
        val got = OfflineReads.read({ _: String -> true }) { OfflineReads.current()!!.stage { kept = true }; call() }
        assertEquals("late", got.value)
        assertTrue((System.nanoTime() - started) / 1_000_000 < 5_000)
        assertFalse(kept)
    }

    /** Opus: the first read answers after "late" was returned, with a keepable answer: it is never kept. */
    @Test
    fun aLateAnswerIsNeverKept() = runBlocking {
        val release = CountDownLatch(1)
        val finished = CountDownLatch(1)
        val kept = java.util.concurrent.atomic.AtomicBoolean(false)
        val got = OfflineReads.read({ _: String -> true }) {
            if (OfflineReads.current()?.late == true) "late"
            else {
                OfflineReads.current()!!.stage { kept.set(true) }
                release.await(30, TimeUnit.SECONDS)
                "keepable".also { finished.countDown() }
            }
        }
        assertEquals("late", got.value)
        assertTrue(got.late)
        release.countDown()
        assertTrue(finished.await(5, TimeUnit.SECONDS))
        // The commit would follow the first read's return at once: given time, it never comes.
        Thread.sleep(500)
        assertFalse(kept.get())
    }

    /** Opus (6d2d454f): the read's commit claims first and is still writing when the time runs out: its own answer. */
    @Test
    fun aCommitThatWonTheClaimIsItsOwnAnswerAndKept() = runBlocking {
        // Long enough that even a slow machine claims before the time runs out; the write outlasts it.
        OfflineReads.limitMs = 2_000
        val writing = CountDownLatch(1)
        val kept = java.util.concurrent.atomic.AtomicBoolean(false)
        val got = OfflineReads.read({ _: String -> true }) {
            // The write waits until the time has run out (2 s), so the timeout meets a claim already taken.
            OfflineReads.current()!!.stage { writing.await(30, TimeUnit.SECONDS); kept.set(true) }
            Thread { Thread.sleep(3_000); writing.countDown() }.start()
            "mine"
        }
        assertEquals("mine", got.value)
        assertFalse(got.late)
        assertTrue(kept.get())
    }

    @Test
    fun aReadInTimeIsItsOwnAnswerAndKept() = runBlocking {
        var kept = false
        val got = OfflineReads.read({ _: String -> true }) { OfflineReads.current()!!.stage { kept = true }; "now" }
        assertEquals("now", got.value)
        assertFalse(got.late)
        assertTrue(kept)
    }

    @Test
    fun withinGivesTheLateAnswerWhenTheReadNeverEnds() = runBlocking {
        assertEquals("late", OfflineReads.within({ "late" }) { call() })
        assertEquals(null, OfflineReads.within({ "late" }) { null })
    }
}
