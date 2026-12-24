package com.example.erp.app

import androidx.compose.ui.test.junit4.ComposeContentTestRule
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.robolectric.RuntimeEnvironment

/**
 * A page's own signed send that the server answers `busy` first, as [Account] handles it: the outbox keeps the decision
 * during the wait, takes it out on the final answer, and only then the page gets that answer. The test's writer calls
 * [sending] on the send's own thread; [finish] lets it end once the page has drawn the hold.
 */
internal class BusyFirst(private val compose: ComposeContentTestRule) : AutoCloseable {
    private val drawn = CountDownLatch(1)
    private val answer = CountDownLatch(1)
    private val box: OutboxStore

    /** What went wrong on the send's own thread, where a failed assert might never reach the test: [finish] and [close] say it. */
    @Volatile
    private var trouble: String? = null

    init {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        box = OutboxStore.of(RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
    }

    fun sending(method: String, args: Map<String, String?>) {
        val id = args["request_id"]!!
        if (!box.keepDecision(method, args, id, "eyJ1Ijoi.MEUCIQ")) trouble = "the outbox did not keep the decision"
        // Longer than every wait of the test itself, so a slow computer never ends these first. [close] lets both go: no timeout.
        if (!drawn.await(LIMIT_S, TimeUnit.SECONDS)) trouble = "the test never let the outbox finish"
        box.remove(id)
        if (!answer.await(LIMIT_S, TimeUnit.SECONDS)) trouble = "the test never let the answer come"
    }

    private fun check() = assertNull(trouble, trouble)

    /** The outbox is done with it. [seen]: the page draws that before its answer comes; else both are there at the next frame. */
    fun finish(seen: Boolean = false) {
        compose.waitUntil(WAIT_MS) { box.waiting.isNotEmpty() }
        compose.waitForIdle()
        if (!seen) answer.countDown()
        drawn.countDown()
        // As on a phone, the answer follows within a millisecond, before the next frame: nothing is drawn here until both are there.
        if (!seen) {
            val end = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(WAIT_MS)
            while (box.waiting.isNotEmpty() && System.nanoTime() < end) Thread.sleep(5)
            assertTrue("the outbox never finished the decision", box.waiting.isEmpty())
            // The answer's way from the send's thread to the page, which nothing here can see. Slower than this, it comes
            // after the next frame: a page that is right shows the same, so a slow computer never turns a test red. Only the
            // proof is weaker then: a refresh drawn before the answer takes nothing away on the two pages that stay open
            // (attendance problems, corrected copy); the other two lead back to the list in either order.
            Thread.sleep(300)
        }
        compose.waitUntil(WAIT_MS) { box.waiting.isEmpty() }
        compose.waitForIdle()
        answer.countDown()
        check()
    }

    /** Later the outbox holds another decision on the same document, and finishes it. */
    fun laterHold(method: String, args: Map<String, String?>) {
        assertTrue(box.keepDecision(method, args + ("request_id" to LATER), LATER, "eyJ1Ijoi.MEUCIQ"))
        compose.waitForIdle()
        box.remove(LATER)
        compose.waitForIdle()
    }

    override fun close() {
        drawn.countDown()
        answer.countDown()
        box.forget()
        Session.lock()
        check()
    }

    private companion object {
        const val WAIT_MS = 30_000L
        const val LIMIT_S = 120L
        const val LATER = "req-later-0000001"
    }
}
