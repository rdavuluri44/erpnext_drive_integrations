package com.example.erp.app

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Attendance
import com.example.erp.core.ClockMark
import com.example.erp.core.Outbox
import com.example.erp.core.PassEnd
import com.example.erp.core.Pending
import com.example.erp.core.Requests
import com.example.erp.core.SendToken
import com.example.erp.core.Spread
import com.example.erp.core.Transport
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URI
import java.time.Duration
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowSystemClock

/**
 * BG-1, J8, through the real connection to a server that counts: a check-in left the phone and its answer was lost, and at the
 * job's next run the question "did you get this?" meets a busy server, a gateway or a page. The check-in still waits, so the job
 * asks the system to run it again, and it is done once.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class JobAsksAgainTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "worker-one@example.com"
    private val id = "req-0000000000000001"
    private val steady = ClockMark(System.currentTimeMillis(), 50_000, 3)
    private val chipBefore = SendSafe.chip
    private val clockBefore = SendJob.clock
    private val lockKeyBefore = SendJob.lockKey
    private val connectBefore = SendJob.connect

    @Before
    fun setUp() {
        noHold()
        SendSafe.chip = PlayedChip()
        SendJob.clock = { steady }
        SendJob.lockKey = { true }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, steady.wallMs)))
        assertTrue(SendBox.keepOffset(app, 0))
        assertTrue(SendBox.keep(app, Pending(id, Attendance.CHECK_IN, mapOf("payload" to """{"request_id":"$id","offline":true}"""), "", "own|SITE-1|2026-12-26", "in", me, steady.wallMs - 60_000, Outbox.ONE_DAY_MS, mark = steady)))
    }

    @After
    fun tearDown() {
        try {
            SendSafe.wipe(app)
        } finally {
            SendSafe.chip = chipBefore
            SendJob.clock = clockBefore
            SendJob.lockKey = lockKeyBefore
            SendJob.connect = connectBefore
            noHold()
        }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() }
    }

    private fun noHold() {
        APP_HOLDS.clearBusy()
        APP_HOLDS.release(Requests.STATUS)
    }

    private fun waiting() = SendBox.ids(app)!!.map { it.first }

    /** The first run (saved, the answer lost at the gateway), a second whose question is answered with [ask], a third on a good line. */
    private fun askedWith(ask: String) = CountingServer(ask).use { server ->
        connect(server)
        assertEquals("the save met a bad gateway", PassEnd.AGAIN, SendJob.runOnce(app))
        assertEquals("it waits, so the job is planned again", PassEnd.AGAIN, SendJob.runOnce(app))
        assertEquals("still on the phone", listOf(id), waiting())
        assertEquals("the server had it: done", PassEnd.DONE, SendJob.runOnce(app))
        server.assertOnce()
        assertEquals("asked twice", 2, server.asked.size)
    }

    @Test
    fun aBusyServerAtTheQuestion() = askedWith(answer(503, "<html>Busy</html>"))

    @Test
    fun aBadGatewayAtTheQuestion() = askedWith(answer(502, "<html>Bad gateway</html>"))

    @Test
    fun aPageAtTheQuestion() = askedWith(answer(200, "<html><body>Sign in to this network</body></html>"))

    /** The server names its wait: the job comes back, sends nothing before the wait is over, and is done after it. */
    @Test
    fun aNamedWaitAtTheQuestionIsKeptAndThenItIsDone() = CountingServer(answer(429, "{}", "Retry-After: 120\r\n")).use { server ->
        connect(server)
        assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
        assertEquals("asked to wait: planned again", PassEnd.AGAIN, SendJob.runOnce(app))
        val connections = server.connections.size
        ShadowSystemClock.advanceBy(Duration.ofSeconds(100))
        assertEquals("the wait is not over", PassEnd.AGAIN, SendJob.runOnce(app))
        assertEquals("the server is left alone", connections, server.connections.size)
        assertEquals(listOf(id), waiting())
        ShadowSystemClock.advanceBy(Duration.ofSeconds(21))
        assertEquals(PassEnd.DONE, SendJob.runOnce(app))
        server.assertOnce()
    }

    /** The system's side: told to run it again, with its growing wait, and only ever one job. */
    private fun theSystemRunsTheOneJobAgainAfter(ask: String) {
        // The job first waits 0 to 60 s at random (S3b); not in this test.
        val random = Spread::class.java.getDeclaredField("random").apply { isAccessible = true }
        val before = random.get(Spread.SHARED)
        random.set(Spread.SHARED, null)
        try {
            CountingServer(ask).use { server ->
                connect(server)
                SendJob.plan(app)
                assertTrue("the save met a bad gateway", jobAsksToRunAgain())
                assertTrue("the question met a busy server", jobAsksToRunAgain())
                val job = app.getSystemService(JobScheduler::class.java).allPendingJobs.single()
                assertEquals(SendJob.ID, job.id)
                // The second try is never at once: the system waits 30 s, then twice as long each time, 5 hours at most.
                assertEquals("a growing wait between the tries", JobInfo.BACKOFF_POLICY_EXPONENTIAL, job.backoffPolicy)
                assertEquals(30_000L, job.initialBackoffMillis)
                assertEquals("the system's own longest wait", 5 * 60 * 60_000L, JobInfo.MAX_BACKOFF_DELAY_MILLIS)
                assertEquals("one question a run", 1, server.asked.size)
                assertEquals("all done: over", false, jobAsksToRunAgain())
                assertTrue("and no longer planned", app.getSystemService(JobScheduler::class.java).allPendingJobs.isEmpty())
                server.assertOnce()
            }
        } finally {
            random.set(Spread.SHARED, before)
        }
    }

    @Test
    fun a503PlansTheOneJobAgainAndNotAtOnce() = theSystemRunsTheOneJobAgainAfter(answer(503, "<html>Busy</html>"))

    @Test
    fun a429PlansTheOneJobAgainAndNotAtOnce() = theSystemRunsTheOneJobAgainAfter(answer(429, "{}"))

    private fun jobAsksToRunAgain(): Boolean {
        val job = Robolectric.buildService(SendJob::class.java).create().get()
        assertTrue(job.onStartJob(Shadow.newInstanceOf(JobParameters::class.java)))
        Thread.getAllStackTraces().keys.firstOrNull { it.name == "send-job" }?.join(20_000)
        assertTrue("it ended", shadowOf(job).isJobFinished)
        return shadowOf(job).isRescheduleNeeded
    }

    /** The job's connection as the app makes it, to [server]. */
    private fun connect(server: CountingServer) {
        SendJob.connect = { token, go ->
            val http = HttpTransport(server.base)
            Transport { method, args, tracking -> http.callWithSendToken(token, method, args, tracking, read = method == Requests.STATUS, go = go) }
        }
    }

    private fun CountingServer.assertOnce() {
        assertEquals("0 doubles: one save came, under its own ID", listOf(id), saved)
        assertTrue("nothing waits any more", waiting().isEmpty())
    }

    /** Records every save and answers it with a gateway's 502; answers the first question with [firstAsk], later ones truly. */
    private class CountingServer(firstAsk: String) : AutoCloseable {
        private val asks = ConcurrentLinkedQueue(listOf(firstAsk))
        private val socket = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
        val saved = CopyOnWriteArrayList<String>()
        val asked = CopyOnWriteArrayList<String>()
        val connections = CopyOnWriteArrayList<Socket>()
        val base: String get() = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()

        init {
            thread(isDaemon = true) {
                while (!socket.isClosed) {
                    val client = runCatching { socket.accept() }.getOrNull() ?: break
                    connections += client
                    thread(isDaemon = true) { client.use { runCatching { serve(it) } } }
                }
            }
        }

        private fun serve(client: Socket) {
            val input = client.getInputStream().buffered()
            val head = StringBuilder()
            while (!head.endsWith("\r\n\r\n")) head.append(input.read().also { if (it < 0) return }.toChar())
            val first = head.lines().first()
            val length = head.lines().firstOrNull { it.startsWith("Content-Length:", ignoreCase = true) }?.substringAfter(":")?.trim()?.toInt() ?: 0
            val body = String(input.readNBytes(length), Charsets.UTF_8)
            val reply = if (Requests.STATUS in first) {
                val id = first.substringAfter("request_id=").substringBefore(" ")
                asked += id
                asks.poll() ?: (id in saved).let { answer(200, """{"message": {"received": $it, "state": "${if (it) "done" else "not_received"}", "keep_days": 120}}""") }
            } else {
                saved += JSONObject(JSONObject(body).getString("payload")).getString("request_id")
                answer(502, "<html>Bad gateway</html>")
            }
            client.getOutputStream().apply { write(reply.toByteArray()); flush() }
        }

        override fun close() {
            socket.close()
            connections.forEach { runCatching { it.close() } }
        }
    }

    private companion object {
        fun answer(status: Int, body: String, more: String = "") = "HTTP/1.1 $status Answer\r\nContent-Length: ${body.length}\r\nConnection: close\r\n$more\r\n$body"
    }
}
