package com.example.erp.app

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.Approvals
import com.example.erp.core.ApprovedDays
import com.example.erp.core.Attendance
import com.example.erp.core.BackgroundSend
import com.example.erp.core.LateSave
import com.example.erp.core.NewTask
import com.example.erp.core.LeaveForm
import com.example.erp.core.MyHr
import com.example.erp.core.Outbox
import com.example.erp.core.Palettes
import com.example.erp.core.Pending
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.TaskAction
import com.example.erp.core.TaskInput
import com.example.erp.core.TaskResult
import com.example.erp.core.Tasks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The outbox on the phone (core `Outbox`, I1-I8, OB1-OB7): kept sealed, kept across a new process, sent once when the
 * signal is back, `request_status` before a resend, refusals and too-old items told and cleared, another person's never
 * shown or sent, listed at sign-out. The fingerprint is played by opening the session with a data key.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class OutboxStoreTest {
    @get:Rule
    val compose = createComposeRule()

    private val app: Context get() = RuntimeEnvironment.getApplication()
    private var me: String? = "a@example.com"
    private var wall = T0

    private fun store(): OutboxStore = OutboxStore.of(app).also { it.user = { me } }

    /** A new process: the store is made again and reads only what the safe holds. */
    private fun newProcess(): OutboxStore {
        newStore()
        Session.lock()
        Session.open(ByteArray(32) { 7 })
        return store()
    }

    private fun checkIn(id: String = ID, at: Long = T0, user: String = "a@example.com", tried: Boolean = false) = Pending(
        id, Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$id\",\"offline\":true}"), "Check in at Site A, without signal",
        Outbox.ownDoc("SITE-A", java.time.LocalDate.of(2026, 12, 6)), "in|SITE-A|2026-12-06", user, at, Outbox.ONE_DAY_MS, tried, "eyJ1Ijoi.AQID",
    )

    /** A pretend server: each method's answers in turn (the last one repeats); every call kept. */
    private class Server(vararg script: Pair<String, Reply>, val onCall: (String) -> Unit = {}) : Transport {
        private val answers = script.groupBy({ it.first }, { it.second }).mapValues { ArrayDeque(it.value) }
        val calls = mutableListOf<Pair<String, Map<String, String?>>>()
        override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
            calls += method to args
            onCall(method)
            val queue = answers[method] ?: return Reply.NoConnection("no route")
            return if (queue.size > 1) queue.removeFirst() else queue.first()
        }
        fun count(method: String) = calls.count { it.first == method }
    }

    private fun flush(box: OutboxStore, server: Server) = box.flush(server, server, Tracer(), now = { wall }, pause = {})

    @Before
    fun open() {
        newStore()
        Session.open(ByteArray(32) { 7 })
        store().forget()
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) } // a steady clock: Robolectric has no boot count, which OB9 treats as a restart
    }

    @After
    fun close() {
        store().forget()
        Session.lock()
    }

    @Test
    fun i2_keptSealedInTheSafeNeverAsPlainText() {
        assertTrue(store().keep(checkIn()))
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).getString(OutboxStore.NAME, null)!!
        assertFalse("sealed: nothing readable on the disk", raw.contains("Check in") || raw.contains(ID) || raw.contains("payload"))
        assertEquals(listOf(checkIn()), store().waiting)
        Session.lock()
        assertEquals("locked: nothing shown", emptyList<Pending>(), store().waiting)
        assertNull(store().pendingCheckIn())
    }

    /**
     * X32 (cleanup 3.54 a, b): the trusted time reads the phone's clocks once, and gives nothing when the wall clock was
     * set back or forward on the same boot since the last start answer; within the slack it is the wall time plus the
     * offset of that reading.
     */
    @Test
    fun x32_theTrustedTimeReadsTheClockOnceAndNotAfterTheWallClockMoved() {
        val box = store()
        box.keepClock(30)
        var reads = 0
        var wallNow = T0
        box.phoneClock = { reads++; com.example.erp.core.ClockMark(wallNow, 50_000, 3) }
        reads = 0
        assertEquals(T0 + 30_000, box.trustedNowMs())
        assertEquals("one reading of the clocks", 1, reads)
        wallNow = T0 + 60_000
        assertEquals("a minute of drift is within the slack", T0 + 60_000 + 30_000, box.trustedNowMs())
        wallNow = T0 - 3_600_000
        assertNull("set back an hour, same boot", box.trustedNowMs())
        wallNow = T0 + 3_600_000
        assertNull("set forward an hour, same boot", box.trustedNowMs())
        // The same instant on both readings: a clock that moves between two reads can no longer pair a check with another time.
        var flip = false
        box.phoneClock = { flip = !flip; com.example.erp.core.ClockMark(if (flip) T0 else T0 + 3_600_000, 50_000, 3) }
        assertEquals(T0 + 30_000, box.trustedNowMs())
    }

    @Test
    fun i2_survivesANewProcess() {
        store().keep(checkIn())
        store().keepClock(-3)
        val again = newProcess()
        assertEquals(listOf(checkIn()), again.waiting)
        assertEquals(-3L, again.clockOffsetS)
        assertEquals("eyJ1Ijoi.AQID", again.pendingCheckIn())
    }

    @Test
    fun i1_theSameIdIsKeptOnce() {
        assertTrue(store().keep(checkIn()))
        assertTrue(store().keep(checkIn().copy(what = "changed")))
        assertEquals("Check in at Site A, without signal", store().waiting.single().what)
        assertEquals(ID, store().idOf("in|SITE-A|2026-12-06"))
    }

    @Test
    fun ob6_aDecisionIsNeverKept() {
        val decision = checkIn().copy(method = Approvals.REVIEW)
        assertFalse(store().keep(decision))
        assertFalse("a task's confirm is a decision", store().keep(checkIn().copy(method = Tasks.ACT, args = mapOf("action" to "confirm"))))
        assertTrue(store().waiting.isEmpty())
    }

    @Test
    fun i4_sentOnceWhenTheSignalIsBack() {
        store().keep(checkIn())
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), server)
        flush(store(), server)
        assertEquals("sent once", 1, server.count(Attendance.CHECK_IN))
        assertEquals("a first send asks nothing first", 0, server.count(Requests.STATUS))
        assertEquals("""{"request_id":"$ID","offline":true}""", server.calls.single().second["payload"])
        assertTrue(store().waiting.isEmpty())
        assertEquals("Sent: Check in at Site A, without signal.", store().told.single().sentence)
        assertNull("nothing waits: no header", store().pendingCheckIn())
        store().dismiss(ID)
        assertTrue(store().told.isEmpty())
    }

    /** A3 (TR7, C58): a kept team request is asked about first (`request_status`), then sent again unchanged under its ID. */
    @Test
    fun c58_aKeptTeamRequestIsAskedAboutThenSentUnderTheSameId() {
        val id = "c58-request-0000000000000000000000"
        val args = mapOf("payload" to "{\"site\":\"S1\",\"supervisor\":\"lead-b@example.com\",\"employee\":\"EMP-1\",\"remarks\":\"\",\"request_id\":\"$id\"}")
        assertTrue(store().keep(Pending(id, com.example.erp.core.TeamRequests.REQUEST, args, "Team request: Worker One", "team|EMP-1", "S1\nlead-b\nEMP-1\n", "a@example.com", T0, tried = true)))
        val server = Server(
            Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
            com.example.erp.core.TeamRequests.REQUEST to Reply.Answer(200, fields = mapOf("requests" to "[]")),
        )
        flush(store(), server)
        assertEquals(listOf(Requests.STATUS, com.example.erp.core.TeamRequests.REQUEST), server.calls.map { it.first })
        assertEquals("asked about its own ID", id, server.calls[0].second["request_id"])
        assertEquals("sent unchanged, the same ID inside", args, server.calls[1].second)
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** b56 (core `Spread` S10): a "slow down" keeps the item; while the server's wait runs nothing is sent at all. */
    @Test
    fun b56_slowDownKeepsItAndAHeldCallIsNotSent() {
        store().keep(checkIn())
        for (answer in listOf(Reply.Answer(429), Reply.Answer(429, fields = mapOf("code" to "rate_limited")), Reply.Answer(503))) {
            flush(store(), Server(Attendance.CHECK_IN to answer, Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))))
            assertEquals("kept, never dropped: $answer", ID, store().waiting.single().id)
            assertTrue(store().told.isEmpty())
        }
        var now = 0L
        val hold = com.example.erp.core.SlowDown { now }
        hold.note(Attendance.CHECK_IN, 503, "60", T0)
        store().slowDown = hold
        try {
            val server = Server(
                Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
                Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")),
            )
            flush(store(), server)
            assertTrue("nothing leaves while held", server.calls.isEmpty())
            assertEquals(ID, store().waiting.single().id)
            now += 60_000
            flush(store(), server)
            assertTrue("sent once the wait is over", store().waiting.isEmpty())
        } finally {
            store().slowDown = APP_HOLDS
        }
    }

    /** OB10 (opus B2): a gateway's refusal without a code (404 in a deploy, 408, 413, 425, a 403 page) keeps the item. */
    @Test
    fun ob10_aCodelessRefusalKeepsTheSignedCheckIn() {
        for (status in listOf(404, 408, 413, 425, 403)) {
            store().forget()
            store().keep(checkIn())
            val server = Server(
                Attendance.CHECK_IN to Reply.Answer(status),
                Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
            )
            flush(store(), server)
            assertEquals("kept after $status", ID, store().waiting.single().id)
            assertEquals("told once why it waits", listOf(Outbox.notTakenYet(checkIn())), store().told)
            assertEquals("not sent again in the same run", 1, server.count(Attendance.CHECK_IN))
            flush(store(), server)
            assertEquals("nor at the next resume", 1, server.count(Attendance.CHECK_IN))
            assertEquals("still told once", 1, store().told.size)
            store().unpark()
            flush(store(), server)
            assertEquals("sent again after the next start answer, asked first", 2, server.count(Attendance.CHECK_IN))
            assertEquals(1, server.count(Requests.STATUS))
        }
    }

    /**
     * OB12 (b56 review B1): an own online check-in held for 30 minutes goes at the latest a minute before its 10 minutes
     * end, by itself (S1), and is never dropped as too old because of the hold.
     */
    @Test
    fun ob12_aHeldOnlineCheckInGoesBeforeItsMinutesEnd() {
        var boot = 50_000L
        store().phoneClock = { com.example.erp.core.ClockMark(T0, boot, 3) }
        val online = checkIn().copy(online = true, limitMs = Outbox.onlineLimitMs(10), header = null, tried = true)
        assertTrue(store().keep(online))
        var now = 0L
        val asked = mutableListOf<Long>()
        // Both the check-in and its `request_status` held for 30 minutes, through a transport that honours the hold.
        val hold = com.example.erp.core.SlowDown { now }.also { it.note(Attendance.CHECK_IN, 503, "1800", T0); it.note(Requests.STATUS, 429, "1800", T0) }
        store().slowDown = hold
        store().sendIn = { asked += it }
        try {
            val server = Server(
                Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
                Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")),
            )
            val honouring = holding(server, hold)
            store().flush(honouring, honouring, Tracer(), now = { wall }, pause = {})
            assertTrue("held: nothing went", server.calls.isEmpty())
            assertEquals("one send by itself at the last call, not at the hold's end", listOf(9 * 60_000L), asked)
            // The phone's own later send, a minute before the minutes end.
            boot += 9 * 60_000L
            now += 9 * 60_000L
            store().flush(honouring, honouring, Tracer(), now = { wall }, pause = {})
            assertEquals(listOf(Requests.STATUS, Attendance.CHECK_IN), server.calls.map { it.first })
            assertTrue(store().waiting.isEmpty())
            boot += 2 * 60_000L
            flush(store(), server)
            assertEquals("sent, never too old", listOf("Sent: ${online.what}."), store().told.map { it.sentence })
            assertFalse(store().told.any { it.sentence == Outbox.tooOldWords(online) })
        } finally {
            store().slowDown = APP_HOLDS
            store().sendIn = {}
        }
    }

    /**
     * OB12 (Opus review of b56): a hold that came in an online check-in's last minute does not keep it past its minutes:
     * held, past its minutes, `in_progress` on the server: settled at once with OB8's words, never held for 30 minutes.
     */
    @Test
    fun ob12_aHeldCheckInPastItsMinutesIsSettledAtOnce() {
        var boot = 50_000L
        store().phoneClock = { com.example.erp.core.ClockMark(T0, boot, 3) }
        val online = checkIn().copy(online = true, limitMs = Outbox.onlineLimitMs(10), header = null, tried = true)
        assertTrue(store().keep(online))
        // A later check-in at another site in the same run: it still waits for the hold (Opus review of b58).
        val later = checkIn("req-0000000000000002", at = T0 + 1).copy(doc = Outbox.ownDoc("SITE-B", java.time.LocalDate.of(2026, 12, 6)), key = "in|SITE-B|2026-12-06")
        assertTrue(store().keep(later))
        val hold = com.example.erp.core.SlowDown { 0L }.also { it.note(Attendance.CHECK_IN, 429, "1800", T0); it.note(Requests.STATUS, 429, "1800", T0) }
        store().slowDown = hold
        try {
            val server = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress", "keep_days" to "90")))
            boot += Outbox.onlineLimitMs(10) + 1_000
            store().flush(holding(server, hold), holding(server, hold), Tracer(), now = { wall }, pause = {})
            assertEquals("its status asked, nothing sent again", listOf(Requests.STATUS), server.calls.map { it.first })
            assertEquals("the past one settled; the later one still held, not sent", listOf(later.id), store().waiting.map { it.id })
            assertEquals(Outbox.maybeSavedWords(online), store().told.single().sentence)
            assertTrue("the check-in's own hold stays", hold.held(Attendance.CHECK_IN))
        } finally {
            store().slowDown = APP_HOLDS
        }
    }

    /** OB12: a parked item (OB10) at its last call goes too, before the next start answer. */
    @Test
    fun ob12_aParkedOnlineCheckInGoesAtItsLastCall() {
        var boot = 50_000L
        store().phoneClock = { com.example.erp.core.ClockMark(T0, boot, 3) }
        assertTrue(store().keep(checkIn().copy(online = true, limitMs = Outbox.onlineLimitMs(10), header = null)))
        val asked = mutableListOf<Long>()
        store().sendIn = { asked += it }
        try {
            val server = Server(
                Attendance.CHECK_IN to Reply.Answer(404),
                Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")),
                Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
            )
            flush(store(), server)
            assertEquals("parked after a codeless 404", ID, store().waiting.single().id)
            flush(store(), server)
            assertEquals("parked: not sent at a resume", 1, server.count(Attendance.CHECK_IN))
            assertEquals("its last call asked for", 9 * 60_000L, asked.last())
            boot += 9 * 60_000L
            flush(store(), server)
            assertEquals(2, server.count(Attendance.CHECK_IN))
            assertTrue(store().waiting.isEmpty())
        } finally {
            store().sendIn = {}
        }
    }

    /** A transport that answers a held call as `HttpTransport` does: 429 at once, nothing sent. */
    private fun holding(server: Server, hold: com.example.erp.core.SlowDown) = Transport { method, args, id -> if (hold.held(method)) Reply.Answer(429) else server.call(method, args, id) }

    /** OB12: still refused at the last call: kept (the hold does not drop it) until its minutes end, and the run stops. */
    @Test
    fun ob12_stillRefusedAtTheLastCallStaysKept() {
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000L + 9 * 60_000L, 3) }
        val online = checkIn().copy(online = true, limitMs = Outbox.onlineLimitMs(10), header = null, mark = com.example.erp.core.ClockMark(T0, 50_000L, 3))
        assertTrue(store().keep(online))
        store().slowDown = com.example.erp.core.SlowDown { 0L }.also { it.note(Attendance.CHECK_IN, 429, "1800", T0) }
        val next = mutableListOf<Long>()
        store().sendIn = { next += it }
        try {
            val server = Server(Attendance.CHECK_IN to Reply.Answer(429))
            flush(store(), server)
            assertEquals("sent whatever the hold said", 1, server.count(Attendance.CHECK_IN))
            assertEquals(ID, store().waiting.single().id)
            assertTrue(store().told.isEmpty())
            // An item already in its last minute plans no last-call run of its own: else a run every second against a busy server.
            assertTrue("no run within the last minute: $next", next.none { it < 60_000L })
        } finally {
            store().slowDown = APP_HOLDS
            store().sendIn = {}
        }
    }

    /** Review S4: a held call holds only its own document; another call's items still go (I7). */
    @Test
    fun b56_aHeldCallHoldsOnlyItsOwnDocument() {
        store().keep(checkIn())
        val task = checkIn(id = "req-0000000000000002").copy(method = Tasks.ACT, args = mapOf("action" to "start", "request_id" to "req-0000000000000002"), doc = Outbox.taskDoc("T-1"), key = "task|T-1", what = "Start: Fix the gate", header = null)
        assertTrue(store().keep(task))
        var now = 0L
        store().slowDown = com.example.erp.core.SlowDown { now }.also { it.note(Attendance.CHECK_IN, 429, "60", T0) }
        try {
            val server = Server(Tasks.ACT to Reply.Answer(200, fields = mapOf("ok" to "true")))
            flush(store(), server)
            assertEquals(listOf(Tasks.ACT), server.calls.map { it.first })
            assertEquals(ID, store().waiting.single().id)
        } finally {
            store().slowDown = APP_HOLDS
        }
    }

    /** b56: a held item is never marked as tried (nothing left the phone), so its first send asks nothing first. */
    @Test
    fun b56_aHeldItemIsNotMarkedTried() {
        store().keep(checkIn())
        var now = 0L
        store().slowDown = com.example.erp.core.SlowDown { now }.also { it.note(Attendance.CHECK_IN, 429, "30", T0) }
        try {
            val server = Server(Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
            flush(store(), server)
            assertFalse(store().waiting.single().tried)
            now += 30_000
            flush(store(), server)
            assertEquals("sent once, nothing asked first", listOf(Attendance.CHECK_IN), server.calls.map { it.first })
        } finally {
            store().slowDown = APP_HOLDS
        }
    }

    /** b56 (core `Spread` S1): the `in_progress` wait between rounds is spread, never under 1 s. */
    @Test
    fun b56_theInProgressWaitIsSpread() {
        store().keep(checkIn(tried = true))
        val server = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress", "keep_days" to "90")))
        val pauses = mutableListOf<Long>()
        store().flush(server, server, Tracer(), now = { wall }, pause = { pauses += it }, spread = com.example.erp.core.Spread { 0.0 })
        assertEquals(listOf(3_500L, 3_500L), pauses)
    }

    @Test
    fun i4_noSignalKeepsItAndTheNextTryAsksTheStatusFirst() {
        store().keep(checkIn())
        val gone = Server(Attendance.CHECK_IN to Reply.NoConnection("timeout", sent = true))
        flush(store(), gone)
        assertTrue("kept, now marked as tried", store().waiting.single().tried)
        val back = Server(
            Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")),
            Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")),
        )
        flush(newProcess(), back)
        assertEquals(listOf(Requests.STATUS, Attendance.CHECK_IN), back.calls.map { it.first })
        assertEquals(mapOf("request_id" to ID), back.calls.first().second)
        assertTrue(store().waiting.isEmpty())
    }

    /**
     * b59: a send past its total time limit (a server that takes the check-in and never answers) answers as a lost
     * answer: the item is kept as tried, and the outbox is free for the next run at once (its `running` mark is never held).
     */
    @Test
    fun b59_aSendPastItsLimitFreesTheOutboxForTheNextRun() {
        store().keep(checkIn())
        val socket = java.net.ServerSocket(0, 4, java.net.InetAddress.getByName("127.0.0.1"))
        val taken = java.util.concurrent.atomic.AtomicInteger()
        val clients = java.util.concurrent.CopyOnWriteArrayList<java.net.Socket>()
        kotlin.concurrent.thread(isDaemon = true) {
            while (!socket.isClosed) {
                val client = runCatching { socket.accept() }.getOrNull() ?: break
                clients += client
                taken.incrementAndGet()
                kotlin.concurrent.thread(isDaemon = true) { runCatching { val input = client.getInputStream(); val buffer = ByteArray(8192); while (input.read(buffer) >= 0) Unit } }
            }
        }
        try {
            val http = HttpTransport(java.net.URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString(), limit = { _, _ -> 300L })
            val started = System.nanoTime()
            store().flush(http, http, Tracer(), now = { wall }, pause = {})
            assertTrue("ended at the limit", (System.nanoTime() - started) / 1_000_000 < 5_000)
            assertTrue("kept, now marked as tried", store().waiting.single().tried)
            store().flush(http, http, Tracer(), now = { wall }, pause = {})
            assertEquals("the next run went out: the outbox was not held", 2, taken.get())
        } finally {
            socket.close()
            clients.forEach { runCatching { it.close() } }
        }
    }

    @Test
    fun i4_theServerAlreadyHadItNothingIsSentAgain() {
        store().keep(checkIn(tried = true))
        val server = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done")))
        flush(store(), server)
        assertEquals(0, server.count(Attendance.CHECK_IN))
        assertEquals(Outbox.doneWords(checkIn()), store().told.single().sentence)
        assertTrue(store().waiting.isEmpty())
    }

    @Test
    fun i4_inProgressWaitsAndIsAskedAgain() {
        store().keep(checkIn(tried = true))
        val server = Server(
            Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress")),
            Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done")),
        )
        flush(store(), server)
        assertEquals(2, server.count(Requests.STATUS))
        assertEquals(0, server.count(Attendance.CHECK_IN))
        assertTrue(store().waiting.isEmpty())
    }

    /** OB4: a server failure at the question is asked again in the same run, as `in_progress` is. */
    @Test
    fun ob4_aServerFailureAtTheQuestionIsAskedAgainSoon() {
        store().keep(checkIn(tried = true))
        val server = Server(
            Requests.STATUS to Reply.Answer(503),
            Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done")),
        )
        flush(store(), server)
        assertEquals("asked again, nothing sent again", listOf(Requests.STATUS, Requests.STATUS), server.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** OB4: a server that stays busy is asked three times a run, about 5 s apart, never at once and never without an end. */
    @Test
    fun ob4_aServerThatStaysBusyIsAskedAtMostThreeTimesARunWithAWaitBetween() {
        store().keep(checkIn(tried = true))
        val server = Server(Requests.STATUS to Reply.Answer(503))
        val pauses = mutableListOf<Long>()
        store().flush(server, server, Tracer(), now = { wall }, pause = { pauses += it }, spread = com.example.erp.core.Spread { 0.0 })
        assertEquals(List(3) { Requests.STATUS }, server.calls.map { it.first })
        assertEquals(listOf(3_500L, 3_500L), pauses)
        assertEquals("kept", ID, store().waiting.single().id)
    }

    /** While the app is open the outbox times its own next question to a busy server: never at once, 5 minutes apart at most, or when the wait it named is over. */
    private fun nextQuestionAfter(status: Int) {
        store().keep(checkIn(tried = true).copy(mark = com.example.erp.core.ClockMark(T0, 50_000, 3)))
        val asked = mutableListOf<Long>()
        store().sendIn = { asked += it }
        val hold = com.example.erp.core.SlowDown { 0L }
        store().slowDown = hold
        try {
            for ((waited, next) in listOf(0L to 5_000L, 60_000L to 60_000L, 3_600_000L to 300_000L)) {
                store().phoneClock = { com.example.erp.core.ClockMark(T0 + waited, 50_000 + waited, 3) }
                asked.clear()
                val server = Server(Requests.STATUS to Reply.Answer(status))
                store().flush(server, server, Tracer(), now = { wall }, pause = {}, spread = com.example.erp.core.Spread.NONE)
                assertEquals("$status after $waited ms", listOf(next), asked)
            }
            hold.note(Requests.STATUS, status, "600", T0)
            asked.clear()
            flush(store(), Server(Requests.STATUS to Reply.Answer(status)))
            assertEquals("the wait the server named", listOf(600_000L), asked)
            assertEquals("kept", ID, store().waiting.single().id)
        } finally {
            store().slowDown = APP_HOLDS
            store().sendIn = {}
        }
    }

    @Test
    fun ob11_a429AtTheQuestionPlansALaterRunByItself() = nextQuestionAfter(429)

    @Test
    fun ob4_a503AtTheQuestionPlansALaterRunByItself() = nextQuestionAfter(503)

    /** The wait to the next question runs on the time since boot: a clock set back never makes it short, and a wait not known is the longest. */
    @Test
    fun ob4_aClockSetBackNeverShortensTheWaitToTheNextQuestion() {
        val asked = mutableListOf<Long>()
        store().sendIn = { asked += it }
        try {
            // Kept a minute ago on this boot; then before a restart; then without its clocks. The wall clock went back an hour.
            wall = T0 - 3_600_000L
            store().phoneClock = { com.example.erp.core.ClockMark(wall, 110_000, 3) }
            for ((mark, next) in listOf(com.example.erp.core.ClockMark(T0, 50_000, 3) to 60_000L, com.example.erp.core.ClockMark(T0, 50_000, 2) to 300_000L, null to 300_000L)) {
                store().keep(checkIn(tried = true).copy(mark = mark))
                asked.clear()
                val server = Server(Requests.STATUS to Reply.Answer(503))
                store().flush(server, server, Tracer(), now = { wall }, pause = {}, spread = com.example.erp.core.Spread.NONE)
                assertEquals("$mark", listOf(next), asked)
                store().forget()
            }
        } finally {
            store().sendIn = {}
        }
    }

    /**
     * S6, OB12: past its minutes an own check-in's question goes whatever the hold said, but once a run when the busy server
     * ([ID]: 503, "600") names a wait; [others] are answered `in_progress`, which asks for a further round. The IDs asked about.
     */
    private fun askedWithANamedWait(vararg others: Pending): List<String?> {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        for (other in others) store().keep(other)
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        val slow = com.example.erp.core.SlowDown { 0L }
        val next = mutableListOf<Long>()
        store().slowDown = slow
        store().sendIn = { next += it }
        try {
            val asked = mutableListOf<String?>()
            val server = Transport { method, args, _ ->
                asked += args["request_id"]
                if (args["request_id"] == ID) Reply.Answer(503).also { slow.note(method, 503, "600", T0) } else busy
            }
            store().flush(server, server, Tracer(), now = { wall }, pause = {})
            assertEquals("the next run comes when the wait is over", listOf(600_000L), next)
            assertEquals("all kept", others.size + 1, store().waiting.size)
            return asked
        } finally {
            store().slowDown = APP_HOLDS
            store().sendIn = {}
        }
    }

    @Test
    fun ob12_aNamedWaitIsNotAskedThroughInTheSameRun() = assertEquals(listOf<String?>(ID), askedWithANamedWait())

    @Test
    fun ob12_aNamedWaitEndsTheRunAlsoWhenAnotherItemWaits() {
        val other = checkIn(id = "req-0000000000000002", at = T0 - 1, tried = true).copy(doc = "own|SITE-B|2026-12-06", key = "in|SITE-B|2026-12-06")
        assertEquals(listOf<String?>(other.id, ID), askedWithANamedWait(other))
    }

    /**
     * OB12: a busy server names a wait of 10 minutes for the question, so past an own online check-in's 10 minutes. The next run
     * comes at the check-in's last call all the same, a minute before its minutes end, and sends it. [first]: a save made before
     * it whose question gets that answer; null: the check-in's own question does.
     */
    private fun lastCallComesBefore(status: Int, first: Pending?) {
        var since = 0L
        store().phoneClock = { com.example.erp.core.ClockMark(T0 + since, 50_000L + since, 3) }
        val slow = com.example.erp.core.SlowDown { since }
        val next = mutableListOf<Long>()
        store().slowDown = slow
        store().sendIn = { next += it }
        try {
            first?.let { store().keep(it) }
            store().keep(checkIn(tried = first == null).copy(online = true, limitMs = Outbox.onlineLimitMs(10), header = null))
            var asked = 0
            val busyNow = Transport { method, _, _ -> if (slow.held(method)) Reply.Answer(429) else Reply.Answer(status).also { asked++; slow.note(method, status, "600", T0) } }
            store().flush(busyNow, busyNow, Tracer(), now = { wall }, pause = {})
            assertEquals("each call once", if (first == null) 1 else 2, asked)
            assertEquals("at the last call, not when the wait is over", listOf(9 * 60_000L), next)
            since = 9 * 60_000L
            val sent = mutableListOf<String>()
            val back = Transport { method, _, _ ->
                if (slow.held(method)) Reply.Answer(429)
                else (if (method == Requests.STATUS) notReceived else Reply.Answer(200, fields = mapOf("name" to "FAE-1"))).also { sent += method }
            }
            store().flush(back, back, Tracer(), now = { wall }, pause = {})
            assertEquals("asked first, then sent in time", listOf(Requests.STATUS, Attendance.CHECK_IN), sent)
            assertEquals(listOfNotNull(first?.id), store().waiting.map { it.id })
        } finally {
            store().slowDown = APP_HOLDS
            store().sendIn = {}
        }
    }

    @Test
    fun ob12_aNamedWaitForAnotherSavesQuestionNeverSkipsTheLastCall() =
        lastCallComesBefore(503, checkIn(id = "req-0000000000000002", at = T0 - 1, tried = true).copy(doc = "own|SITE-B|2026-12-06", key = "in|SITE-B|2026-12-06"))

    @Test
    fun ob12_aNamedWaitForItsOwnQuestionNeverSkipsTheLastCall() {
        for (status in listOf(429, 503)) lastCallComesBefore(status, null)
    }

    /** OB11: a 429 at the question is not asked again in the same run. */
    @Test
    fun ob11_a429AtTheQuestionIsNotAskedAgainInTheSameRun() {
        store().keep(checkIn(tried = true))
        val server = Server(Requests.STATUS to Reply.Answer(429))
        flush(store(), server)
        assertEquals(listOf(Requests.STATUS), server.calls.map { it.first })
        assertEquals(ID, store().waiting.single().id)
        assertTrue(store().told.isEmpty())
    }

    @Test
    fun i7_aDocumentsLaterItemWaitsForTheOneBefore() {
        store().keep(checkIn())
        store().keep(checkIn(id = "req-0000000000000002", at = T0 + 1).copy(method = Attendance.CHECK_OUT, key = "out|FAE-1", what = "Check out at Site A, without signal", header = null))
        val server = Server(Attendance.CHECK_IN to Reply.Answer(500))
        flush(store(), server)
        assertEquals("the check-out is not sent while the check-in is unanswered", 0, server.count(Attendance.CHECK_OUT))
        assertEquals(2, store().waiting.size)
    }

    @Test
    fun ob3_aRefusalIsToldAndTheItemCleared() {
        store().keep(checkIn())
        val server = Server(Attendance.CHECK_IN to Reply.Answer(417, "x", mapOf("code" to "offline_too_old")))
        flush(store(), server)
        assertTrue(store().waiting.isEmpty())
        val told = store().told.single()
        assertFalse(told.ok)
        assertTrue(told.sentence, told.sentence.startsWith("Not accepted: Check in at Site A, without signal. "))
    }

    /** P336 R3: each way out of the queue leaves one row with its word; what still waits leaves none. */
    @Test
    fun p336_everyWayOutOfTheQueueIsOneRow() {
        fun uuid() = java.util.UUID.randomUUID().toString()
        store().keepClock(0)
        val clock = store().phoneClock
        store().phoneClock = { com.example.erp.core.ClockMark(T0 - 20_000, 30_000, 3) } // the recording begins before the taps
        SpeedCatcher(app).use { speed ->
            store().phoneClock = clock
            val steady = com.example.erp.core.ClockMark(T0, 50_000, 3)
            fun kept(made: Long = T0, tried: Boolean = false) = checkIn(uuid(), at = made, tried = tried).copy(mark = steady.copy(sinceBootMs = 40_000)).also { assertTrue(store().keep(it)) }
            val sent = kept()
            flush(store(), Server(Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1"))))
            val refused = kept()
            flush(store(), Server(Attendance.CHECK_IN to Reply.Answer(417, "Ramesh is outside.", mapOf("code" to "outside_fence"))))
            val had = kept(tried = true)
            flush(store(), Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90"))))
            val waits = kept()
            flush(store(), Server())
            assertEquals(listOf(waits), store().waiting.map { it.copy(tried = false) })
            assertEquals(listOf(sent.id to "done", refused.id to "refused", had.id to "done"), speed.rows().map { it["id"] to it["end"] })
            wall = T0 + Outbox.ONE_DAY_MS
            flush(store(), Server(Requests.STATUS to notReceived))
            done("TT-1", photo())
            photoFiles().forEach { it.delete() }
            wall = T0
            flush(store(), Server(Requests.STATUS to notReceived, Tasks.ACT to Reply.Answer(200, fields = mapOf("ok" to "true"))))
            val rows = speed.rows()
            assertTrue("$rows", store().waiting.isEmpty())
            assertEquals(listOf("past_limit", "dropped"), rows.map { it["end"] })
            assertEquals(listOf(Attendance.CHECK_IN, 10_000, 1), listOf("call", "waited", "offline").map(rows.first()::get))
            assertFalse("Ramesh" in "$rows" || "Site" in "$rows" || "a@example" in "$rows")
        }
    }

    @Test
    fun i8_tooOldIsNotSentAndThePersonIsTold() {
        store().keep(checkIn())
        wall = T0 + Outbox.ONE_DAY_MS
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertTrue("never sent", server.calls.isEmpty())
        assertEquals(Outbox.tooOldWords(checkIn()), store().told.single().sentence)
        assertTrue(store().waiting.isEmpty())
    }

    /**
     * I8: a check-in the busy server never answered about is not dropped at the end of its day: it waits. Once the server says it
     * never came, its line with what to do stays on the screen, over a new start of the app, until the person taps OK.
     */
    @Test
    fun i8_pastItsDayTheLineStaysOnTheScreenUntilThePersonReadIt() {
        store().keep(checkIn(tried = true))
        wall = T0 + Outbox.ONE_DAY_MS
        flush(store(), Server(Requests.STATUS to Reply.Answer(503)))
        assertEquals("not known yet: still waiting", ID, store().waiting.single().id)
        assertTrue(store().told.isEmpty())
        val server = Server(Requests.STATUS to notReceived)
        flush(store(), server)
        assertEquals("never sent past its day", listOf(Requests.STATUS), server.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
        newProcess()
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store()) } }
        compose.onNodeWithText("Check in at Site A, without signal: saved on this phone too long ago, so it was not sent. Ask your approver to record the day.").assertIsDisplayed()
        compose.onNodeWithText("OK").performClick()
        compose.runOnIdle { assertTrue("only the person's OK takes it away", store().told.isEmpty()) }
    }

    @Test
    fun ob1_anotherPersonNeverSeesOrSendsThem() {
        store().keep(checkIn())
        me = "b@example.com"
        assertTrue(store().waiting.isEmpty())
        assertNull(store().pendingCheckIn())
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertTrue(server.calls.isEmpty())
        me = null
        assertTrue("signed out: nobody's", store().waiting.isEmpty())
    }

    private val notReceived = Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))

    private fun tasks() = ServerTasks(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 })

    @Test
    fun l1_aTaskWithoutSignalIsKeptAsALateSaveAndSentWithItsTime() {
        store().keepClock(-3)
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks().add(task, emptyMap()))
        val kept = store().waiting.single()
        assertEquals("New task: Fix the gate", kept.what)
        assertTrue("it may have arrived: asked first", kept.tried)
        assertEquals(7 * Outbox.ONE_DAY_MS, kept.limitMs)
        assertEquals("-3", kept.args["clock_offset_s"])
        assertEquals(Outbox.lateFields(T0, java.time.ZoneId.systemDefault(), -3)["made_at"], kept.args["made_at"])
        assertEquals("Fix the gate", kept.args["title"])
        assertEquals("kept: tried again, nothing is sent from the screen", TaskResult.Lost(Outbox.KEPT, kept = true), tasks().add(task, emptyMap()))
        assertEquals(1, tasks().waiting().size)
        val back = Server(Requests.STATUS to notReceived, Tasks.ADD to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(store(), back)
        assertEquals(listOf(Requests.STATUS, Tasks.ADD), back.calls.map { it.first })
        assertEquals("exactly what was kept", kept.args, back.calls.last().second)
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** C51 (P237): a leave request without signal is kept as a late save, its time inside `payload`, sent once later. */
    @Test
    fun c51_aLeaveRequestWithoutSignalIsKeptAndSentWithItsTime() {
        store().keepClock(-3)
        val hr = ServerHr(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 })
        val form = LeaveForm("Casual Leave", java.time.LocalDate.of(2026, 12, 2), java.time.LocalDate.of(2026, 12, 2))
        val answer = hr.ask(form, "req-0000000000000010", "EMP-A")
        assertEquals(LeaveAnswer(true, Outbox.KEPT, kept = true), answer)
        val kept = store().waiting.single()
        assertEquals(MyHr.APPLY, kept.method)
        assertEquals("Leave request: Casual Leave, 02-Dec-26", kept.what)
        assertEquals(7 * Outbox.ONE_DAY_MS, kept.limitMs)
        val payload = org.json.JSONObject(kept.args["payload"]!!)
        assertEquals("req-0000000000000010", payload.getString("request_id"))
        assertEquals(-3, payload.getInt("clock_offset_s"))
        assertEquals(Outbox.lateFields(T0, java.time.ZoneId.systemDefault(), -3)["made_at"], payload.getString("made_at"))
        // Asked again from the screen: kept already, nothing sent twice.
        assertEquals(LeaveAnswer(true, Outbox.KEPT, kept = true), hr.ask(form, "req-0000000000000010", "EMP-A"))
        val back = Server(Requests.STATUS to notReceived, MyHr.APPLY to Reply.Answer(200, fields = mapOf("name" to "LA-9", "status" to "Open")))
        flush(store(), back)
        assertEquals(listOf(Requests.STATUS, MyHr.APPLY), back.calls.map { it.first })
        assertEquals("exactly what was kept", kept.args, back.calls.last().second)
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** C51: Frappe HR's own refusal of a kept request (no code) is final and told in its words, never tried again. */
    @Test
    fun c51_aKeptLeaveRefusedByFrappeHrIsToldOnce() {
        store().keepClock(0)
        val hr = ServerHr(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 })
        hr.ask(LeaveForm("Casual Leave", java.time.LocalDate.of(2026, 12, 2), java.time.LocalDate.of(2026, 12, 2)), "req-0000000000000011", "EMP-A")
        val back = Server(Requests.STATUS to notReceived, MyHr.APPLY to Reply.Answer(417, "Not enough leave balance for Casual Leave.", frappe = true))
        flush(store(), back)
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().sentence.contains("Not enough leave balance for Casual Leave."))
    }

    /** b110 (Opus): a gateway's 404 or 403 page, or a code-less 409, never clears a kept leave request: it waits. */
    @Test
    fun c51_aGatewaysPageOrACodelessConflictKeepsTheLeaveRequest() {
        store().keepClock(0)
        val hr = ServerHr(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 })
        hr.ask(LeaveForm("Casual Leave", java.time.LocalDate.of(2026, 12, 2), java.time.LocalDate.of(2026, 12, 2)), "req-0000000000000012", "EMP-A")
        for (page in listOf(Reply.Answer(404), Reply.Answer(403), Reply.Answer(409, "Conflict"), Reply.Answer(400), Reply.Answer(413))) {
            flush(store(), Server(Requests.STATUS to notReceived, MyHr.APPLY to page))
            assertEquals("$page keeps it", 1, store().waiting.size)
        }
        // A leave item never goes with the send-only token (no late signature kind for leave).
        store().waiting.single().let { assertFalse(BackgroundSend.may(it, it.user)) }
    }

    private val dec2 = LeaveForm("Casual Leave", java.time.LocalDate.of(2026, 12, 2), java.time.LocalDate.of(2026, 12, 2))

    /** Opus recheck (MD 9 Dec): an app stopped mid-send: at the next start the sealed request goes by itself, same ID. */
    @Test
    fun c51_anAppStoppedMidSendSendsTheSameRequestByItself() {
        store().keepClock(-3)
        var sealed: String? = null
        val dying = Transport { _, _, _ -> throw AssertionError("the app stopped") }
        val first = ServerHr(Server(), dying, Tracer(), store(), lateDays = { 7 }, clock = { T0 }, loadDraft = { sealed }, saveDraft = { sealed = it; true })
        assertThrows(AssertionError::class.java) { first.ask(dec2, "req-0000000000000013", "EMP-A") }
        assertTrue("sealed before it left", sealed!!.contains("req-0000000000000013"))
        assertTrue(store().waiting.isEmpty())
        // The next start: no tap, no screen.
        val again = ServerHr(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 + 60_000 }, loadDraft = { sealed }, saveDraft = { sealed = it; true })
        assertTrue(again.adoptUnsent())
        assertNull("the sealed copy goes", sealed)
        val kept = store().waiting.single()
        assertTrue("it may have arrived: asked first", kept.tried)
        assertEquals(T0, kept.madeAt)
        assertEquals(7 * Outbox.ONE_DAY_MS, kept.limitMs)
        val payload = org.json.JSONObject(kept.args["payload"]!!)
        assertEquals("req-0000000000000013", payload.getString("request_id"))
        assertEquals(Outbox.lateFields(T0, java.time.ZoneId.systemDefault(), -3)["made_at"], payload.getString("made_at"))
        val back = Server(Requests.STATUS to notReceived, MyHr.APPLY to Reply.Answer(200, fields = mapOf("name" to "LA-9", "status" to "Open")))
        flush(store(), back)
        assertEquals(listOf(Requests.STATUS, MyHr.APPLY), back.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
    }

    private fun hrWith(sealed: () -> String?, save: (String?) -> Unit, writer: Transport = Server()) =
        ServerHr(Server(), writer, Tracer(), store(), lateDays = { 7 }, clock = { T0 }, loadDraft = sealed, saveDraft = { save(it); true })

    /** P370, the owner's C3 of 23 Dec 2026, point 1: a kept leave request that cannot be read is never saved over: nothing is sent until the person removed it. */
    @Test
    fun p370_c3_aNewLeaveRequestNeverReplacesOneThatCannotBeRead() {
        store().keepClock(0)
        for (kept in listOf("", "not a leave request", """{"request_id":"req-0000000000000001"}""")) {
            var sealed: String? = kept
            val writer = Server(MyHr.APPLY to Reply.Answer(200, fields = mapOf("name" to "LA-9", "status" to "Open")))
            val hr = hrWith({ sealed }, { sealed = it }, writer)
            assertTrue(hr.draftUnreadable())
            assertFalse(hr.adoptUnsent())
            assertEquals(LeaveAnswer(false, ServerHr.DRAFT_UNREADABLE), hr.ask(dec2, "req-0000000000000021", "EMP-A"))
            assertEquals("left as it is", kept, sealed)
            assertTrue("nothing was sent", writer.calls.isEmpty())
            hr.dropUnreadableDraft()
            assertNull(sealed)
            assertTrue(hr.ask(dec2, "req-0000000000000022", "EMP-A").done)
        }
        assertFalse("nothing kept, or locked", hrWith({ null }, {}).draftUnreadable())
    }

    /** Second recheck: a send on its way is never adopted by the outbox's thread; once it ends, it may be. */
    @Test
    fun c51_adoptNeverTakesASendOnItsWay() {
        store().keepClock(0)
        var sealed: String? = null
        val dying = Transport { _, _, _ -> throw AssertionError("the app stopped") }
        assertThrows(AssertionError::class.java) { hrWith({ sealed }, { sealed = it }, dying).ask(dec2, "req-0000000000000018", "EMP-A") }
        assertFalse("the send that stopped leaves the in-flight set", "req-0000000000000018" in ServerHr.InFlight.ids)
        ServerHr.InFlight.ids += "req-0000000000000018"
        try {
            assertFalse("still on its way", hrWith({ sealed }, { sealed = it }).adoptUnsent())
            assertTrue(store().waiting.isEmpty())
            assertNotNull(sealed)
        } finally {
            ServerHr.InFlight.ids -= "req-0000000000000018"
        }
        val hr = hrWith({ sealed }, { sealed = it })
        assertFalse(hr.keptAlready("req-0000000000000018"))
        assertTrue(hr.adoptUnsent())
        assertEquals(1, store().waiting.size)
        // HR's page then shows "kept, sends by itself" with no Try again or Discard (ServerHr's FORM page).
        assertTrue(hr.keptAlready("req-0000000000000018"))
        assertNull(hr.unsent("EMP-A"))
    }

    /** Third recheck: the request rebuilt from the sealed copy is the direct send, apart from made_at and clock_offset_s. */
    @Test
    fun c51_theAdoptedRequestIsTheDirectSendApartFromItsTime() {
        store().keepClock(-3)
        var sealed: String? = null
        val form = LeaveForm("Casual Leave", java.time.LocalDate.of(2026, 12, 2), java.time.LocalDate.of(2026, 12, 4), halfDay = true,
            halfDayDate = java.time.LocalDate.of(2026, 12, 3), reason = "Family", workFromHome = true)
        val seen = mutableListOf<Map<String, String?>>()
        val dying = Transport { _, args, _ -> seen += args; throw AssertionError("the app stopped") }
        assertThrows(AssertionError::class.java) { hrWith({ sealed }, { sealed = it }, dying).ask(form, "req-0000000000000022", "EMP-A") }
        assertTrue(hrWith({ sealed }, { sealed = it }).adoptUnsent())
        val direct = org.json.JSONObject(seen.single()["payload"]!!)
        val adopted = org.json.JSONObject(store().waiting.single().args["payload"]!!)
        assertEquals(setOf("made_at", "clock_offset_s"), adopted.keys().asSequence().toSet() - direct.keys().asSequence().toSet())
        for (key in direct.keys()) assertEquals(key, direct.get(key), adopted.get(key))
    }

    /** Third recheck: Discard on a request the outbox took meanwhile keeps it ("kept, sends by itself"); else it forgets. */
    @Test
    fun c51_discardAfterTheOutboxTookItKeepsIt() {
        store().keepClock(0)
        var sealed: String? = null
        val dying = Transport { _, _, _ -> throw AssertionError("the app stopped") }
        assertThrows(AssertionError::class.java) { hrWith({ sealed }, { sealed = it }, dying).ask(dec2, "req-0000000000000023", "EMP-A") }
        // Taken by the outbox's thread while HR's page still offers Discard.
        val id = "req-0000000000000023"
        assertTrue(store().keep(Pending(id, MyHr.APPLY, com.example.erp.core.LeaveSend.applyArgs(dec2, id), "Leave request", Outbox.leaveDoc("new|$id"), "leave|new|$id", me!!, T0)))
        val hr = hrWith({ sealed }, { sealed = it })
        assertFalse("never discarded: it sends by itself", hr.discardUnsent(id))
        assertEquals(1, store().waiting.size)
        assertNotNull(sealed)
        // Not in the outbox: Discard forgets the sealed copy.
        assertTrue(hr.discardUnsent("req-0000000000000024"))
        assertNull(sealed)
    }

    /** Fourth recheck: Discard and the outbox's adoption share one lock: an adoption waits and then finds nothing. */
    @Test
    fun c51_adoptionWaitsForADiscardOnItsWay() {
        store().keepClock(0)
        var sealed: String? = null
        val dying = Transport { _, _, _ -> throw AssertionError("the app stopped") }
        assertThrows(AssertionError::class.java) { hrWith({ sealed }, { sealed = it }, dying).ask(dec2, "req-0000000000000025", "EMP-A") }
        var adopted: Boolean? = null
        var adopter: Thread? = null
        var waitedForDiscard = false
        val other = hrWith({ sealed }, { sealed = it })
        val hr = hrWith({ sealed }, { text ->
            if (text == null) {
                // Discard is between its check and its act: the outbox's thread tries to adopt now.
                adopter = Thread { adopted = other.adoptUnsent() }.also { it.start() }
                adopter!!.join(300)
                waitedForDiscard = adopter!!.isAlive
            }
            sealed = text
        })
        assertTrue(hr.discardUnsent("req-0000000000000025"))
        adopter!!.join(5_000)
        assertTrue("the adoption waited for the discard", waitedForDiscard)
        assertEquals("then found nothing to move", false, adopted)
        assertTrue(store().waiting.isEmpty())
    }

    /** Second recheck: another account's sealed request is never adopted; one sealed on an untrusted clock neither. */
    @Test
    fun c51_otherAccountOrUntrustedClockIsNotAdopted() {
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }
        store().keepClock(-3)
        var sealed: String? = null
        val dying = Transport { _, _, _ -> throw AssertionError("the app stopped") }
        // The clock changed since the last start answer: sealed without an offset.
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000 + 3_600_000, 50_000 + 60_000, 3) }
        assertThrows(AssertionError::class.java) { hrWith({ sealed }, { sealed = it }, dying).ask(dec2, "req-0000000000000019", "EMP-A") }
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }
        assertFalse("never today's offset for a time taken on an untrusted clock", hrWith({ sealed }, { sealed = it }).adoptUnsent())
        assertNotNull("left for Try again or Discard", sealed)
        // Another account's.
        val other = org.json.JSONObject(sealed!!).put("account", "someone@example.com").put("offset_s", 0).toString()
        var otherSealed: String? = other
        assertFalse(hrWith({ otherSealed }, { otherSealed = it }).adoptUnsent())
        assertTrue(store().waiting.isEmpty())
    }

    /** Second recheck: a sealed copy from before the recheck (no employee or time) is never sent. P370 (the owner's C3, point 1): nor dropped unsaid; the person removes it. */
    @Test
    fun c51_anOldSealedCopyIsNeverSentAndStaysUntilThePersonRemovesIt() {
        store().keepClock(0)
        var sealed: String? = """{"user": "EMP-A", "request_id": "req-0000000000000020", "leave_type": "Casual Leave", "from_date": "2026-12-02", "to_date": "2026-12-02"}"""
        val hr = hrWith({ sealed }, { sealed = it })
        val old = sealed
        assertFalse(hr.adoptUnsent())
        assertTrue(store().waiting.isEmpty())
        assertNull(hr.unsent("EMP-A"))
        assertTrue("the page asks about it", hr.draftUnreadable())
        assertEquals("not dropped unsaid", old, sealed)
        hr.dropUnreadableDraft()
        assertNull(sealed)
    }

    /** Second recheck: "Failed to get method" for a kept request is told as the off sentence, never the raw words. */
    @Test
    fun c51_aKeptRequestOnAServerWithoutTheCallIsToldAsOff() {
        store().keepClock(0)
        hrWith({ null }, {}).ask(dec2, "req-0000000000000021", "EMP-A")
        flush(store(), Server(Requests.STATUS to notReceived, MyHr.APPLY to Reply.Answer(417, "Failed to get method for command erpnext_drive_integrations.custom_hr.api.leave_apply with No module named x", frappe = true)))
        assertTrue(store().waiting.isEmpty())
        val told = store().told.single().sentence
        assertTrue(told, told.endsWith(com.example.erp.core.LeaveSend.OFF))
        assertFalse(told.contains("Failed to get method"))
    }

    /** Opus recheck: `in_progress` is kept and asked again by itself, as the outbox does; asked again: the sealed copy goes. */
    @Test
    fun c51_inProgressIsKeptAndTheSealedCopyGoes() {
        store().keepClock(0)
        var sealed: String? = null
        var copy: String? = null
        val busy = Server(MyHr.APPLY to Reply.Answer(409, "busy", mapOf("code" to "in_progress"), frappe = true))
        val hr = ServerHr(Server(), busy, Tracer(), store(), lateDays = { 7 }, clock = { T0 }, loadDraft = { sealed }, saveDraft = { sealed = it; if (it != null) copy = it; true })
        assertEquals(LeaveAnswer(true, Outbox.KEPT, kept = true), hr.ask(dec2, "req-0000000000000014", "EMP-A"))
        assertNull(sealed)
        assertEquals(1, store().waiting.size)
        sealed = copy!! // left over: the app stopped between the outbox's write and this one
        assertEquals(LeaveAnswer(true, Outbox.KEPT, kept = true), hr.ask(dec2, "req-0000000000000014", "EMP-A"))
        assertNull("kept already: the sealed copy goes too", sealed)
        // P370 (the owner's C3, point 1): one that cannot be read may be another request: only the person removes it.
        sealed = "cannot be read"
        assertEquals(LeaveAnswer(true, Outbox.KEPT, kept = true), hr.ask(dec2, "req-0000000000000014", "EMP-A"))
        assertEquals("cannot be read", sealed)
    }

    /** #359 review: a busy server (503) or "slow down" (429, with or without a code) keeps the request to send by itself. */
    @Test
    fun c51_aBusyServerOrASlowDownKeepsTheRequest() {
        for ((n, busy) in listOf(
            Reply.Answer(503, "Service Unavailable"),
            Reply.Answer(429, "Too many requests"),
            Reply.Answer(429, "Too many requests", mapOf("code" to "rate_limited"), frappe = true),
        ).withIndex()) {
            store().keepClock(0)
            val id = "req-00000000000000${30 + n}"
            val hr = ServerHr(Server(), Server(MyHr.APPLY to busy), Tracer(), store(), lateDays = { 7 }, clock = { T0 })
            assertEquals("$busy", LeaveAnswer(true, Outbox.KEPT, kept = true), hr.ask(dec2, id, "EMP-A"))
            assertTrue("$busy", store().waiting.any { it.id == id })
            // Kept, never final: the same 503 or 429 on the outbox's own send keeps it waiting too.
            flush(store(), Server(Requests.STATUS to notReceived, MyHr.APPLY to busy))
            assertTrue("$busy", store().waiting.any { it.id == id })
        }
    }

    /** Opus recheck: a request that could not be sealed first (locked, storage full) is never sent. */
    @Test
    fun c51_notSealedIsNotSent() {
        store().keepClock(0)
        val server = Server(MyHr.APPLY to Reply.Answer(200, fields = mapOf("name" to "LA-9")))
        val hr = ServerHr(Server(), server, Tracer(), store(), clock = { T0 }, saveDraft = { false })
        assertEquals(LeaveAnswer(false, ServerHr.NOT_SEALED), hr.ask(dec2, "req-0000000000000015", "EMP-A"))
        assertEquals(0, server.count(MyHr.APPLY))
    }

    /** Opus recheck: Frappe's own 404 and 409 (`exc_type`) are final for a kept leave request. */
    @Test
    fun c51_frappesOwn404And409AreFinal() {
        for ((n, status) in listOf(16 to 404, 17 to 409)) {
            store().keepClock(0)
            ServerHr(Server(), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 }).ask(dec2, "req-00000000000000$n", "EMP-A")
            flush(store(), Server(Requests.STATUS to notReceived, MyHr.APPLY to Reply.Answer(status, "Leave Application LA-1 not found", frappe = true)))
            assertTrue("$status", store().waiting.isEmpty())
        }
    }

    /** b97: the late document says exactly what the late copy sends, as the owner's `signed_content` reads it. */
    private fun assertSignedAsSent(kept: Pending, document: String) {
        val signed = org.json.JSONObject(String(java.util.Base64.getUrlDecoder().decode(document), Charsets.UTF_8))
        val sent = kept.args - setOf(BackgroundSend.LATE_SIGNED, BackgroundSend.LATE_SIGNATURE)
        assertEquals(sent.keys + setOf("photo_sha256", "user"), signed.keys().asSequence().toSet())
        for ((field, value) in sent) assertEquals(field, value, signed.opt(field).takeUnless { it == org.json.JSONObject.NULL }?.toString())
        assertEquals(kept.user, signed.getString("user"))
        assertEquals(kept.id, signed.getString("request_id"))
        assertTrue("its save time", signed.getString("made_at").isNotEmpty())
    }

    /** b97: a task step and a new task whose one fingerprint signed their late documents are kept with them, for the job. */
    @Test
    fun b97_aTaskWriteSignedAtItsFingerprintIsKeptWithItsLateSignature() {
        store().keepClock(-3)
        val tasks = tasks()
        val step = tasks.planAct("TT-1", 2, TaskAction.START, TaskInput(), own = true)!!
        assertEquals(LateSave.TASK_ACT, step.kind)
        tasks.hold(step, byteArrayOf(1, 2, 3))
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks.act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate"))
        val kept = store().waiting.single()
        assertEquals(step.document, kept.args[BackgroundSend.LATE_SIGNED])
        assertEquals("AQID", kept.args[BackgroundSend.LATE_SIGNATURE])
        assertSignedAsSent(kept, step.document)
        assertTrue("the job may send it", BackgroundSend.may(kept, kept.user))
        val task = NewTask("Fix the gate", null, me, requestId = "req-0000000000000009")
        val add = tasks.planAdd(task)!!
        assertEquals(LateSave.TASK_ADD, add.kind)
        tasks.hold(add, byteArrayOf(4))
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks.add(task, emptyMap()))
        val added = store().waiting.single { it.method == Tasks.ADD }
        assertSignedAsSent(added, add.document)
        assertTrue(BackgroundSend.may(added, added.user))
        assertNull("a decision is never planned", tasks.planAct("TT-1", 2, TaskAction.CONFIRM, TaskInput(), own = true))
    }

    /** b97: the server's offset changed between the fingerprint and the keep: kept as before, without the late signature. */
    @Test
    fun b97_aLateSignatureForAnotherOffsetIsNotUsed() {
        store().keepClock(-3)
        val tasks = tasks()
        val step = tasks.planAct("TT-1", 2, TaskAction.START, TaskInput(), own = true)!!
        tasks.hold(step, byteArrayOf(1, 2, 3))
        store().keepClock(40)
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks.act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate"))
        val kept = store().waiting.single()
        assertNull(kept.args[BackgroundSend.LATE_SIGNED])
        assertEquals("40", kept.args["clock_offset_s"])
        assertFalse("left to the open app", BackgroundSend.may(kept, kept.user))
    }

    /** b97, review 2: a held late signature is used only for the same request and person; else kept as before, for the open app. */
    @Test
    fun b97_aLateSignatureForAnotherRequestOrPersonIsNotUsed() {
        store().keepClock(0)
        val tasks = tasks()
        val step = tasks.planAct("TT-1", 2, TaskAction.START, TaskInput(), own = true)!!
        tasks.hold(step, byteArrayOf(1))
        // The same task step under a new request ID (its ID was given up): other arguments.
        TaskIds.forget(Tasks.actKey("TT-1", 2, TaskAction.START, TaskInput()))
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks.act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate"))
        val other = store().waiting.single()
        assertNotEquals(step.document, other.args[BackgroundSend.LATE_SIGNED])
        assertNull(other.args[BackgroundSend.LATE_SIGNED])
        assertFalse(BackgroundSend.may(other, other.user))
        // Another person signed in between the fingerprint and the keep.
        val wait = tasks.planAct("TT-2", 2, TaskAction.WAIT, TaskInput(reason = "rain"), own = true)!!
        tasks.hold(wait, byteArrayOf(2))
        me = "b@example.com"
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks.act("TT-2", 2, TaskAction.WAIT, TaskInput(reason = "rain"), emptyMap(), title = "Fix the roof"))
        val theirs = store().waiting.single()
        assertEquals("b@example.com", theirs.user)
        assertNull(theirs.args[BackgroundSend.LATE_SIGNED])
        assertFalse(BackgroundSend.may(theirs, theirs.user))
    }

    /** b97, review 5: a done step's proof photo is signed as the server hashes it: SHA-256 of the bytes after the comma. */
    @Test
    fun b97_aDoneStepsProofPhotoIsSignedAsItsDigest() {
        store().keepClock(0)
        val bytes = ByteArray(600) { (it * 7).toByte() }
        val photo = "data:image/jpeg;base64," + java.util.Base64.getEncoder().encodeToString(bytes)
        val step = tasks().planAct("TT-1", 2, TaskAction.DONE, TaskInput(hasFile = true, photo = photo), own = true)!!
        val signed = org.json.JSONObject(String(java.util.Base64.getUrlDecoder().decode(step.document), Charsets.UTF_8))
        val digest = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        assertEquals(digest, signed.getString("photo_sha256"))
        assertFalse("the photo itself is never in the document", signed.has("photo"))
    }

    /** b97, review 5: Tasks' wiring: nothing to plan: the plain question; signed: held for the write; confirmed plainly: nothing held. */
    @Test
    fun b97_tasksWiringAsksOneQuestion() {
        store().keepClock(0)
        val tasks = tasks()
        var plain = 0
        val late = mutableListOf<com.example.erp.core.LateSave>()
        var give: LateAnswer = LateAnswer.Signed(byteArrayOf(9))
        val keys = KeyQuestions(checkIn = { _, _ -> }, late = { _, kind, _, done -> late += kind; done(give) })
        val ask = lateSign(tasks, keys, { _, done -> plain++; done(true, null) }) { true }
        val answers = mutableListOf<Pair<Boolean, String?>>()
        ask("Confirm the task", TaskSave.Act("TT-1", 2, TaskAction.CONFIRM, TaskInput())) { ok, why -> answers += ok to why }
        assertEquals("a decision: never kept, so the plain question", listOf(1, 0), listOf(plain, late.size))
        ask("Start", TaskSave.Act("TT-1", 2, TaskAction.START, TaskInput())) { ok, why -> answers += ok to why }
        assertEquals(listOf(1, 1), listOf(plain, late.size))
        tasks.act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate")
        assertEquals("CQ", store().waiting.single().args[BackgroundSend.LATE_SIGNATURE])
        give = LateAnswer.Confirmed
        ask("Wait", TaskSave.Act("TT-2", 2, TaskAction.WAIT, TaskInput(reason = "rain"))) { ok, why -> answers += ok to why }
        tasks.act("TT-2", 2, TaskAction.WAIT, TaskInput(reason = "rain"), emptyMap(), title = "Fix the roof")
        assertNull(store().waiting.single { it.args["name"] == "TT-2" }.args[BackgroundSend.LATE_SIGNED])
        give = LateAnswer.No("Not signed. 4 tries left.")
        ask("Done", TaskSave.Act("TT-3", 2, TaskAction.START, TaskInput())) { ok, why -> answers += ok to why }
        assertEquals(listOf(true to null, true to null, true to null, false to "Not signed. 4 tries left."), answers)
        assertEquals("never a second question", 1, plain)
    }

    @Test
    fun l1_withoutTheServersTimeNothingIsKept() {
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        assertEquals(TaskResult.NoConnection, tasks().add(task, emptyMap()))
        assertTrue(store().waiting.isEmpty())
    }

    /** b56 review S3, S4: a task step asked to slow down keeps its request ID and is kept as a late save, sent by itself. */
    @Test
    fun b56_aTaskStepAskedToSlowDownIsKeptAsALateSave() {
        store().keepClock(0)
        val slow = ServerTasks(Server(Tasks.ACT to Reply.Answer(429)), Server(), Tracer(), store(), lateDays = { 7 }, clock = { T0 })
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), slow.act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate"))
        val kept = store().waiting.single()
        assertEquals("Start: Fix the gate", kept.what)
        assertEquals("the same request ID", kept.id, kept.args["request_id"])
    }

    @Test
    fun l1_aDecisionOnATaskIsNeverKept() {
        store().keepClock(0)
        for (decision in listOf(TaskAction.CONFIRM, TaskAction.REOPEN, TaskAction.CANCEL, TaskAction.ASSIGN, TaskAction.MOVE_DUE)) {
            assertEquals(decision.wire, TaskResult.NoConnection, tasks().act("TT-1", 2, decision, TaskInput(reason = "r"), emptyMap()))
        }
        assertEquals("someone else's task: done is the owner's question (C55)", TaskResult.NoConnection, tasks().act("TT-1", 2, TaskAction.DONE, TaskInput(), emptyMap(), own = false))
        for (step in listOf(TaskAction.START, TaskAction.WAIT)) assertEquals("a manager's ${step.wire} on another's task", TaskResult.NoConnection, tasks().act("TT-1", 2, step, TaskInput(reason = "r"), emptyMap(), own = false))
        assertTrue(store().waiting.isEmpty())
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks().act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate"))
        assertEquals("Start: Fix the gate", store().waiting.single().what)
        assertEquals(Outbox.taskDoc("TT-1"), store().waiting.single().doc)
    }

    // ---- ProofPhotos, PP1-PP5 (second review of a2b1354a): each kept proof photo in its own sealed file.

    /** A made-up "photo" of about [kb] KB (not a picture): the outbox never looks inside. */
    private fun photo(kb: Int = 300, mark: String = "bWFkZS11cA==") = "data:image/jpeg;base64," + mark.repeat(kb * 1024 / mark.length)

    private fun done(name: String, photo: String) = tasks().act(name, 2, TaskAction.DONE, TaskInput(hasFile = true, photo = photo), emptyMap(), title = "Photograph $name")

    private val photoDir get() = java.io.File(app.noBackupFilesDir, "proof-photos")
    private fun photoFiles() = photoDir.listFiles().orEmpty().filter { it.name.endsWith(".sealed") }

    @Test
    fun pp1_aKeptPhotoIsItsOwnSealedFileAndTheOutboxStaysSmall() {
        store().keepClock(0)
        val taken = photo()
        for (n in 1..3) assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), done("TT-$n", photo(mark = "UGhvdG8$n")))
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), done("TT-9", taken))
        assertEquals(4, photoFiles().size)
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).getString(OutboxStore.NAME, null)!!
        assertTrue("the outbox holds names, not photos: ${raw.length} characters", raw.length < 20_000)
        val kept = store().waiting.last()
        assertNull(kept.args["photo"])
        assertEquals(Tasks.fingerprint(taken), kept.args[ProofPhotos.SHA])
        assertTrue("the name is not from the content", kept.args[ProofPhotos.FILE]!!.length == 36)
        assertFalse("sealed, never plain", photoFiles().any { "bWFkZS11cA==" in it.readText(Charsets.ISO_8859_1) })
        // Tapped again with the same photo: the same request, kept already; no second file.
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), done("TT-9", taken))
        assertEquals(4, photoFiles().size)
    }

    @Test
    fun pp2_aResendReadsTheSameBytesUnderTheSameRequestId() {
        store().keepClock(0)
        val taken = photo()
        done("TT-1", taken)
        val id = store().waiting.single().id
        // No answer the first time: kept; the next run sends the very same photo under the same ID.
        val first = Server(Requests.STATUS to notReceived, Tasks.ACT to Reply.NoConnection("SocketTimeoutException", sent = true))
        flush(store(), first)
        assertEquals(1, store().waiting.size)
        val back = Server(Requests.STATUS to notReceived, Tasks.ACT to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(store(), back)
        val sent = (first.calls + back.calls).filter { it.first == Tasks.ACT }.map { it.second }
        assertTrue(sent.size >= 2)
        for (args in sent) {
            assertEquals(taken, args["photo"])
            assertEquals(Tasks.fingerprint(taken), Tasks.fingerprint(args["photo"]!!))
            assertEquals(id, args["request_id"])
            assertNull("its own fields are never sent", args[ProofPhotos.FILE])
        }
        assertTrue(store().waiting.isEmpty())
        assertTrue("answered: its file goes", photoFiles().isEmpty())
    }

    /** P216 (S9): the app paused by the server: both steps kept under their IDs, their photos kept, one request only. */
    @Test
    fun aPausedAppKeepsEveryStepAndItsPhotoAndStopsThePass() {
        store().keepClock(0)
        done("TT-1", photo())
        done("TT-2", photo(mark = "T3RoZXI="))
        val ids = store().waiting.map { it.id }
        val paused = Reply.Answer(503, com.example.erp.core.SignIn.PAUSED, mapOf("code" to com.example.erp.core.SignIn.CLIENT_REVOKED))
        val server = Server(Requests.STATUS to notReceived, Tasks.ACT to paused)
        flush(store(), server)
        assertEquals("the pass stops at the first", 1, server.count(Tasks.ACT))
        assertEquals("both kept, the same IDs", ids, store().waiting.map { it.id })
        assertEquals("no photo deleted", 2, photoFiles().size)
        assertTrue("nothing told as done or refused", store().told.isEmpty())
    }

    /** P216 (S9): what sendOnce does with a paused answer; [outbox] null as on My team. */
    private fun sendPaused(request: Unsent, outbox: OutboxStore?): Triple<AttendanceDraft, String?, String?> {
        val paused = com.example.erp.core.SaveResult(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, com.example.erp.core.Trace("t", "x", 0, emptyList()), paused = true)
        val actions = AttendanceActions(
            sign = { _, done -> done(true, null) },
            save = { _, _, _, _, done -> done(paused, com.example.erp.core.SignIn.CLIENT_REVOKED) },
            place = { _ -> }, photo = { _, done -> done(null) }, refresh = {}, phoneSettings = null, outbox = outbox,
        )
        var made = 0 // the first ID is the request's; any later one would be a new request
        val draft = AttendanceDraft { if (made++ == 0) request.id else "req-a-new-one-000000" }.apply { id(request.key) }
        var trouble: String? = null
        var kept: String? = null
        sendOnce(draft, actions, request, sign = false, {}, { trouble = it }, { _, _ -> }, {}, onKept = if (outbox == null) null else { words -> kept = words })
        return Triple(draft, trouble, kept)
    }

    @Test
    fun aCheckInTappedDuringAPauseIsKeptInTheOutboxNotTriedAndSaysSo() {
        val request = Unsent("check-in|SITE-A", "req-0000000000000001", "Check in", Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in at Site A", doc = "own|SITE-A|2026-12-06")
        val (_, trouble, kept) = sendPaused(request, store())
        val item = store().waiting.single()
        assertEquals("the same request ID", request.id, item.id)
        assertFalse("nothing was done: not tried", item.tried)
        assertEquals(Outbox.PAUSED_KEPT, kept)
        assertNull(trouble)
    }

    /** b90 (cleanup 3.55): My team's online mark, as TeamScreen sends it: a request ID for the entry, a capture ID for the attempt. */
    private val markPayload = """{"site":"SITE-A","shift":"S1","employee":"E1","request_id":"req-0000000000000002","capture_id":"cap-0000000000000003","attendance_status":"Present"}"""

    private fun mark() = Unsent(
        "mark|SITE-A|S1|2026-12-06|E1", "req-0000000000000002", "Mark attendance", Attendance.SAVE_CAPTURE, mapOf("payload" to markPayload),
        "Worker One: present, Site A", doc = "mark|SITE-A|S1|2026-12-06|E1", captureId = "cap-0000000000000003",
    )

    private class Sent(val draft: AttendanceDraft, val trouble: String?, val kept: String?, val lostKept: Boolean, val saves: Int, val refused: String?)

    /** What sendOnce does with one answer to a team mark, wired as My team wires it (b90). */
    private fun sendMark(request: Unsent, answer: com.example.erp.core.SaveResult, code: String? = null, outbox: OutboxStore? = store()): Sent {
        var saves = 0
        val actions = AttendanceActions(
            sign = { _, done -> done(true, null) },
            save = { _, _, _, _, done -> saves++; done(answer, code) },
            place = { _ -> }, photo = { _, done -> done(null) }, refresh = {}, phoneSettings = null, outbox = outbox,
            // Made on the test's wall clock, so its minutes run from there.
            now = { java.time.LocalDateTime.ofInstant(java.time.Instant.ofEpochMilli(wall), java.time.ZoneId.systemDefault()) },
        )
        var made = 0 // the first ID is the request's; any later one would be a new request
        val draft = AttendanceDraft { if (made++ == 0) request.id else "req-a-new-one-000000" }.apply { id(request.key) }
        var trouble: String? = null
        var kept: String? = null
        var lostKept = false
        var refused: String? = null
        sendOnce(
            draft, actions, request, sign = false, {}, { trouble = it }, { answer, _ -> refused = answer.sentence }, {}, onlineLimitMs = Outbox.onlineLimitMs(5),
            onKept = { words -> kept = words ?: Outbox.KEPT_ONLINE }, onLostKept = { lostKept = true },
        )
        return Sent(draft, trouble, kept, lostKept, saves, refused)
    }

    private fun result(outcome: com.example.erp.core.Outcome, sentence: String = "No answer came.", paused: Boolean = false) =
        com.example.erp.core.SaveResult(outcome, sentence, com.example.erp.core.Trace("t", "x", 0, emptyList()), paused = paused)

    private val savedMark = Reply.Answer(200, fields = mapOf("name" to "ATT-1", "state" to "Draft"))

    /** b90: a lost answer is kept in the outbox under the capture ID, as tried, and never asks the supervisor to Try again. */
    @Test
    fun b90_aTeamMarkWithALostAnswerIsKeptAsTriedAndNeverWaitsForTryAgain() {
        val request = mark()
        val sent = sendMark(request, result(com.example.erp.core.Outcome.NO_CONNECTION))
        val item = store().waiting.single()
        assertEquals("kept under the key the server keeps it by", "cap-0000000000000003", item.id)
        assertEquals("exactly what was sent", request.args, item.args)
        assertTrue("it left the phone: request_status first", item.tried)
        assertTrue(item.online)
        assertTrue("the screen says it is kept", sent.lostKept)
        assertNull("no Try again page", sent.draft.unanswered)
        assertNull(sent.trouble)
        assertEquals(1, sent.saves)
    }

    /** b90: the kept mark is asked first, then sent by itself once, unchanged, and told as a draft (never "sent"). */
    @Test
    fun b90_aKeptTeamMarkIsSentByItselfOnceUnchangedUnderTheSameIds() {
        val request = mark()
        sendMark(request, result(com.example.erp.core.Outcome.NO_CONNECTION))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 60_000, 3) }
        val server = Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to savedMark)
        flush(store(), server)
        assertEquals("asked first, then sent", listOf(Requests.STATUS, Attendance.SAVE_CAPTURE), server.calls.map { it.first })
        assertEquals("asked by its capture ID", mapOf("request_id" to "cap-0000000000000003"), server.calls[0].second)
        assertEquals("the same payload: the same request ID and capture ID", request.args, server.calls[1].second)
        assertTrue(store().waiting.isEmpty())
        assertEquals("Saved as a draft: Worker One: present, Site A. Not sent for approval yet.", store().told.single().sentence)
        flush(store(), server)
        assertEquals("never sent twice", 1, server.count(Attendance.SAVE_CAPTURE))
    }

    /** b90: a lost mark the server already has is never sent again. */
    @Test
    fun b90_aLostTeamMarkTheServerHasIsNotSentAgain() {
        sendMark(mark(), result(com.example.erp.core.Outcome.NO_CONNECTION))
        val server = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done")), Attendance.SAVE_CAPTURE to savedMark)
        flush(store(), server)
        assertEquals(0, server.count(Attendance.SAVE_CAPTURE))
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** b90, P216: a mark tapped during a pause is kept, not tried, said so, and sent by itself when the pause ends. */
    @Test
    fun b90_aTeamMarkTappedDuringAPauseIsKeptNotTriedAndSentWhenThePauseEnds() {
        val request = mark()
        val sent = sendMark(request, result(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, paused = true), com.example.erp.core.SignIn.CLIENT_REVOKED)
        val item = store().waiting.single()
        assertEquals("cap-0000000000000003", item.id)
        assertFalse("nothing was done: not tried", item.tried)
        assertEquals(Outbox.PAUSED_KEPT, sent.kept)
        assertNull(sent.draft.unanswered)
        assertNull(sent.trouble)
        val server = Server(Attendance.SAVE_CAPTURE to savedMark)
        flush(store(), server)
        assertEquals("not tried: sent without asking first", listOf(Attendance.SAVE_CAPTURE), server.calls.map { it.first })
        assertEquals(request.args, server.calls.single().second)
        assertTrue(store().waiting.isEmpty())
    }

    /** b90, OB8: past its place's minutes a kept mark is not sent, and the supervisor is told plainly. */
    @Test
    fun b90_aKeptTeamMarkPastItsMinutesEndsWithHonestWords() {
        sendMark(mark(), result(com.example.erp.core.Outcome.NO_CONNECTION))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        val server = Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to savedMark)
        flush(store(), server)
        assertEquals("asked, never sent again", 0, server.count(Attendance.SAVE_CAPTURE))
        assertTrue(store().waiting.isEmpty())
        assertEquals("Worker One: present, Site A: no answer came in time, so it was not tried again. Mark the worker again.", store().told.single().sentence)
    }

    /** b90 (Opus 1): `save_capture` refuses its rules with a plain 417 or 403 and no code: refused at once, nothing kept. */
    @Test
    fun b90_aFreshTeamMarkRefusedWithoutACodeIsRefusedAndNeverKept() {
        for ((outcome, words) in listOf(
            com.example.erp.core.Outcome.REFUSED to "This record changed. Refresh before editing.",
            com.example.erp.core.Outcome.NOT_ALLOWED to "This worker is no longer assigned to you. Refresh your team.",
        )) {
            // A refusal in Frappe's own frame (b110): final; a gateway's page would keep it.
            val sent = sendMark(mark(), result(outcome, words).copy(framed = true))
            assertTrue(words, store().waiting.isEmpty())
            assertEquals("the server's own words", words, sent.refused)
            assertNull(sent.kept)
            assertFalse(sent.lostKept)
            assertNull(sent.draft.unanswered)
        }
    }

    /** b90 (Opus 2): a kept hand mark counts for K15 only when the outbox says it was saved, once, with the line if due. */
    @Test
    fun b90_aKeptHandMarkCountsOnlyOnceSaved() {
        val counted = mutableListOf<String>()
        // As MainActivity sets it at app start (phoneHandMarks), with no team screen open: three hand marks this week.
        store().saved = handMarkCounter(count = { counted += it; true }, marks = { List(3) { wall } }, limit = { 3 }, now = { wall })
        try {
            val hand = mark().let { Unsent(it.key, it.id, it.action, it.method, mapOf("payload" to markPayload.replace("}", ",\"chosen_by\":\"by_hand\"}")), it.what, doc = it.doc, captureId = it.captureId) }
            sendMark(hand, result(com.example.erp.core.Outcome.NO_CONNECTION))
            assertTrue("kept only: not counted", counted.isEmpty())
            val server = Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to Reply.NoConnection("SocketTimeoutException", sent = true))
            flush(store(), server)
            assertTrue("still not saved: not counted", counted.isEmpty())
            flush(store(), Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to savedMark))
            assertEquals(listOf("E1"), counted)
            assertTrue(store().told.single().sentence.endsWith("Not sent for approval yet. " + reregisterWords("This worker", 3)))
            flush(store(), Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to savedMark))
            assertEquals("once", listOf("E1"), counted)
        } finally {
            store().saved = { null }
        }
    }

    /** b90 (Opus, third look): a kept mark refused with a code this app does not know tells the server's words at its end. */
    @Test
    fun b90_aKeptTeamMarkWithAnUnknownCodeTellsTheServersWordsWhenItsMinutesEnd() {
        sendMark(mark(), result(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, paused = true), com.example.erp.core.SignIn.CLIENT_REVOKED)
        val server = Server(Requests.STATUS to notReceived, Attendance.SAVE_CAPTURE to Reply.Answer(417, "The shift was closed early.", mapOf("code" to "something_new")))
        flush(store(), server)
        assertEquals("kept (OB10)", 1, store().waiting.size)
        assertTrue("the server's words kept with it, across a new process", newProcess().waiting.single().refused!!.contains("closed early"))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        flush(store(), server)
        assertTrue(store().waiting.isEmpty())
        val told = store().told.single().sentence
        assertTrue(told, told.startsWith("Worker One: present, Site A: the company system did not take it: ") && told.contains("closed early") && told.endsWith("Mark the worker again."))
        assertFalse(told, told.contains("no answer came"))
    }

    /** b90 (Opus 3): a paused mark that never left the phone does not say "no answer came". */
    @Test
    fun b90_aPausedTeamMarkPastItsMinutesSaysThePauseNotNoAnswer() {
        sendMark(mark(), result(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, paused = true), com.example.erp.core.SignIn.CLIENT_REVOKED)
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        flush(store(), Server(Attendance.SAVE_CAPTURE to savedMark))
        assertEquals("Worker One: present, Site A: the company had paused this app or was busy, so it was not taken in time. Mark the worker again.", store().told.single().sentence)
    }

    /** b90: a refusal when it is sent later, with a code or a plain 417 or 403 (Opus 1), is told and cleared, never retried. */
    @Test
    fun b90_aKeptTeamMarkRefusedLaterIsToldAndCleared() {
        for ((answer, words) in listOf(
            Reply.Answer(403, "Outside", mapOf("code" to "outside_fence")) to null,
            Reply.Answer(417, "This record changed. Refresh before editing.", frappe = true) to "This record changed. Refresh before editing.",
            Reply.Answer(403, "This worker is no longer assigned to you. Refresh your team.", frappe = true) to "This worker is no longer assigned to you. Refresh your team.",
        )) {
            store().forget()
            sendMark(mark(), result(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, paused = true), com.example.erp.core.SignIn.CLIENT_REVOKED)
            val server = Server(Attendance.SAVE_CAPTURE to answer)
            flush(store(), server)
            assertTrue(store().waiting.isEmpty())
            val told = store().told.single()
            assertFalse(told.ok)
            words?.let { assertTrue(told.sentence, told.sentence.contains(it)) }
            flush(store(), server)
            assertEquals("never tried again", 1, server.count(Attendance.SAVE_CAPTURE))
        }
    }

    /** b90: kept twice (a second tap of the same attempt) is still one item. */
    @Test
    fun b90_theSameAttemptKeptTwiceIsOneItem() {
        sendMark(mark(), result(com.example.erp.core.Outcome.NO_CONNECTION))
        sendMark(mark(), result(com.example.erp.core.Outcome.NO_CONNECTION))
        assertEquals(1, store().waiting.size)
    }

    /** Where no outbox is wired (a stand-in), a paused mark keeps its ID for Try again, as before. */
    @Test
    fun withoutAnOutboxAPausedTeamMarkKeepsItsIdForTryAgain() {
        val request = mark()
        val sent = sendMark(request, result(com.example.erp.core.Outcome.SERVER_FAILED, com.example.erp.core.SignIn.PAUSED, paused = true), com.example.erp.core.SignIn.CLIENT_REVOKED, outbox = null)
        assertEquals("the same ID", request.id, sent.draft.id(request.key))
        assertNotNull("kept as unanswered, so Try again resends it", sent.draft.unanswered)
        assertEquals(com.example.erp.core.SignIn.PAUSED, sent.trouble)
        assertTrue(store().waiting.isEmpty())
    }

    @Test
    fun pp3_aDamagedOrMissingPhotoIsNeverSentAndSaysSo() {
        store().keepClock(0)
        done("TT-1", photo())
        done("TT-2", photo(mark = "T3RoZXI="))
        val (one, two) = store().waiting
        java.io.File(photoDir, one.args[ProofPhotos.FILE] + ".sealed").writeBytes(ByteArray(64) { 1 })
        java.io.File(photoDir, two.args[ProofPhotos.FILE] + ".sealed").delete()
        val back = Server(Requests.STATUS to notReceived, Tasks.ACT to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(store(), back)
        assertEquals("nothing sent without its photo", 0, back.count(Tasks.ACT))
        assertTrue(store().waiting.isEmpty())
        assertEquals(listOf(OutboxStore.photoLost(one), OutboxStore.photoLost(two)), store().told.map { it.sentence })
        assertTrue(store().told.none { it.ok })
        assertTrue(photoFiles().isEmpty())
    }

    @Test
    fun pp4_pastTheStorageLimitAPhotoIsNotKeptAndSaysSo() {
        store().keepClock(0)
        for (n in 1..ProofPhotos.MAX_PHOTOS) assertEquals("photo $n", TaskResult.Lost(Outbox.KEPT, kept = true), done("TT-$n", photo(kb = 1, mark = "UGhvdG8$n")))
        assertEquals(TaskResult.Lost(OutboxStore.PHOTOS_FULL), done("TT-X", photo(kb = 1)))
        assertEquals(ProofPhotos.MAX_PHOTOS, store().waiting.size)
        assertEquals(ProofPhotos.MAX_PHOTOS, photoFiles().size)
        // The store refuses it too, whoever asks.
        assertFalse(store().keep(store().waiting.first().copy(id = "req-0000000000000077", key = "other", args = mapOf("action" to "done", "photo" to photo(kb = 1)))))
        // A step without a photo is still kept.
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks().act("TT-S", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Start it"))
    }

    /** Re-check of b4cf45cb: an own check-in's selfie stays inside the sealed outbox value, and a full photo store never blocks it. */
    @Test
    fun pp6_aCheckInsSelfieStaysAsBeforeAndIsNeverBlockedByTaskPhotos() {
        store().keepClock(0)
        for (n in 1..ProofPhotos.MAX_PHOTOS) done("TT-$n", photo(kb = 1, mark = "UGhvdG8$n"))
        assertEquals(ProofPhotos.MAX_PHOTOS, photoFiles().size)
        val selfie = photo(kb = 2, mark = "U2VsZmll")
        val checkIn = checkIn().copy(args = checkIn().args + ("photo" to selfie))
        assertTrue("kept although 40 task photos wait", store().keep(checkIn))
        assertEquals("no file of its own", ProofPhotos.MAX_PHOTOS, photoFiles().size)
        val kept = store().waiting.single { it.id == ID }
        assertEquals(selfie, kept.args["photo"])
        assertNull(kept.args[ProofPhotos.FILE])
    }

    /** PP6 in the check-in's real shape: the selfie inside `payload`, as `Attendance.payload` builds it (made-up place and photo). */
    @Test
    fun pp6_aRealShapedCheckInWithItsSelfieInThePayloadIsKeptAgainstAFullPhotoStore() {
        store().keepClock(0)
        for (n in 1..ProofPhotos.MAX_PHOTOS) done("TT-$n", photo(kb = 1, mark = "UGhvdG8$n"))
        val selfie = photo(kb = 2, mark = "U2VsZmll")
        val fields = Attendance.checkInFields("SITE-A", com.example.erp.core.PlaceRead.Fix(12.9, 77.6, 8.0, java.time.LocalDateTime.of(2026, 12, 6, 9, 0)), selfie, ID, 0) + mapOf("offline" to true)
        val checkIn = checkIn().copy(args = Attendance.payload(fields))
        assertTrue(store().keep(checkIn))
        assertEquals("no file of its own", ProofPhotos.MAX_PHOTOS, photoFiles().size)
        val kept = store().waiting.single { it.id == ID }
        assertNull(kept.args[ProofPhotos.FILE])
        assertTrue("the selfie stays in its payload", selfie in kept.args["payload"]!!)
    }

    @Test
    fun pp5_everyWipeDeletesThePhotoFiles() {
        store().keepClock(0)
        done("TT-1", photo())
        assertEquals(1, photoFiles().size)
        assertEquals(1, store().forget())
        assertTrue("the outbox's wipe", photoFiles().isEmpty())
        store().keepClock(0)
        done("TT-2", photo())
        assertEquals(1, photoFiles().size)
        Safe.wipe(app)
        assertTrue("the safe's wipe (sign-out, a key erase, a new key)", photoFiles().isEmpty())
        // A file no item names (a stop between the two) goes at the next run.
        store().forget()
        store().keepClock(0)
        done("TT-3", photo())
        java.io.File(photoDir, "left-over.sealed").writeBytes(ByteArray(8))
        flush(store(), Server())
        assertEquals(1, photoFiles().size)
    }

    @Test
    fun l2_aLateSavesRefusalIsToldInItsWords() {
        store().keepClock(0)
        tasks().act("TT-1", 2, TaskAction.START, TaskInput(), emptyMap(), title = "Fix the gate")
        val back = Server(Requests.STATUS to notReceived, Tasks.ACT to Reply.Answer(200, fields = mapOf("ok" to "false", "code" to "too_old_to_save", "message" to "x")))
        flush(store(), back)
        assertTrue(store().waiting.isEmpty())
        assertEquals("Not accepted: Start: Fix the gate. " + Outbox.lateRefusal("too_old_to_save"), store().told.single().sentence)
    }

    /** S-b (Opus on e94e6986): while locked nothing is erased uncounted; once open, the erase counts what went. */
    @Test
    fun sb_forgetWhileLockedErasesNothingAndCountsOnceOpen() {
        assertTrue(store().keep(checkIn()))
        Session.lock()
        assertNull("locked: not erased", store().forget())
        assertNotNull(Safe(app).sealed(OutboxStore.NAME))
        Session.open(ByteArray(32) { 7 })
        assertEquals(1, store().forget())
        assertNull(Safe(app).sealed(OutboxStore.NAME))
    }

    @Test
    fun ob10_somethingStoredThatCannotBeOpenedIsNeverWrittenOver() {
        store().keep(checkIn())
        Session.lock()
        assertFalse("locked: nothing is written over what is kept", store().keep(checkIn(id = "req-0000000000000002")))
        Session.open(ByteArray(32) { 7 })
        assertEquals(listOf(checkIn()), store().waiting)
    }

    @Test
    fun ob10_nothingOpenedStaysInMemoryAfterTheLock() {
        store().keep(checkIn())
        assertEquals(1, store().waiting.size)
        val memo = OutboxStore::class.java.getDeclaredField("memo").apply { isAccessible = true }
        assertTrue(memo.get(store()) != null)
        Session.lock()
        assertNull(memo.get(store()))
        Session.open(ByteArray(32) { 7 })
        assertEquals("opened again after the lock", 1, store().waiting.size)
    }

    @Test
    fun ob10_anItemAnsweredMeanwhileIsToldOnceOnly() {
        store().keep(checkIn())
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200), onCall = { store().remove(ID) })
        flush(store(), server)
        assertTrue("removed elsewhere while it was sent: nothing told", store().told.isEmpty())
    }

    @Test
    fun ob10_twoRunsAtOnceSendOnce() {
        store().keep(checkIn())
        val inner = Server(Attendance.CHECK_IN to Reply.Answer(200))
        val outer = Server(Attendance.CHECK_IN to Reply.Answer(200), onCall = { flush(store(), inner) })
        flush(store(), outer)
        assertTrue("the second run waited for none: it did not run", inner.calls.isEmpty())
        assertEquals(1, outer.count(Attendance.CHECK_IN))
    }

    @Test
    fun ob5_aSecondNotSignedInStopsTheRun() {
        for (tried in listOf(true, false)) {
            store().forget()
            for (n in 1..3) assertTrue(store().keep(leave(tried, n)))
            val server = Server(Requests.STATUS to Reply.Answer(401), MyHr.APPLY to Reply.Answer(302))
            flush(store(), server)
            assertEquals("tried $tried: nothing after the second", 2, server.calls.size)
            assertEquals(3, store().waiting.size)
        }
    }

    /** A leave request older than every [checkIn]; [n]: its order among them. */
    private fun leave(tried: Boolean, n: Int = 9) = Pending(
        "req-000000000000000$n", MyHr.APPLY, mapOf("payload" to "{}"), "Leave request", Outbox.leaveDoc("new|$n"), "leave|new|$n", "a@example.com", T0 - 10 + n, 7 * Outbox.ONE_DAY_MS, tried,
    )

    /** OB5: after two documents answered "not signed in" the own check-in still goes; what was taken between them changes nothing. */
    @Test
    fun ob5_afterTheSecondNotSignedInTheCheckInStillGoes() {
        val done = Reply.Answer(200, fields = mapOf("name" to "X-1"))
        val no = Reply.Answer(401)
        for ((answers, left) in listOf(listOf(no, no) to listOf(2, 3, 4, 5), listOf(no, done, no) to listOf(2, 4, 5))) {
            store().forget()
            for (n in 2..5) assertTrue(store().keep(leave(tried = false, n = n)))
            assertTrue(store().keep(checkIn()))
            val server = Server(*(answers + done).map { MyHr.APPLY to it }.toTypedArray(), Attendance.CHECK_IN to done)
            flush(store(), server)
            assertEquals(answers.map { MyHr.APPLY } + Attendance.CHECK_IN, server.calls.map { it.first })
            assertEquals(left.map { "req-000000000000000$it" }, store().waiting.map { it.id })
        }
    }

    private val inProgress = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress", "keep_days" to "90"))

    /** OB5: the sign-in is really over: the check-in is tried once in the whole run, also when the run has more passes, and stays kept. */
    @Test
    fun ob5_aSignInThatIsOverTriesTheCheckInOnceARun() {
        assertTrue(store().keep(leave(tried = true, n = 2))) // still being saved: the run comes round again
        for (n in 3..4) assertTrue(store().keep(leave(tried = false, n = n)))
        assertTrue(store().keep(checkIn()))
        assertTrue(store().keep(checkIn(id = "req-0000000000000006", at = T0 + 1).copy(method = Attendance.CHECK_OUT, key = "out|SITE-A|2026-12-06")))
        val server = Server(Requests.STATUS to inProgress, MyHr.APPLY to Reply.Answer(401), Attendance.CHECK_IN to Reply.Answer(401))
        flush(store(), server)
        assertEquals(listOf(Requests.STATUS, MyHr.APPLY, MyHr.APPLY, Attendance.CHECK_IN), server.calls.map { it.first })
        assertEquals(5, store().waiting.size)
        assertTrue(store().told.isEmpty())
    }

    /** OB5: a mark made online has only minutes: after two documents answered "not signed in" it is still tried, once. */
    @Test
    fun ob5_afterTheSecondNotSignedInAnOnlineMarkIsTriedOnce() {
        for (n in 2..3) assertTrue(store().keep(leave(tried = false, n = n)))
        assertTrue(store().keep(checkIn().copy(method = Attendance.SAVE_CAPTURE, doc = "mark|E1", key = "mark|E1", online = true, limitMs = Outbox.onlineLimitMs(10), header = null)))
        val server = Server(MyHr.APPLY to Reply.Answer(401), Attendance.SAVE_CAPTURE to Reply.Answer(401))
        flush(store(), server)
        assertEquals(listOf(MyHr.APPLY, MyHr.APPLY, Attendance.SAVE_CAPTURE), server.calls.map { it.first })
        assertEquals(3, store().waiting.size)
        assertTrue(store().told.isEmpty())
    }

    /** OB5, I8: past its limit an item is closed and told without a call, also then; one that was tried may be saved: it waits for its question. */
    @Test
    fun ob5_afterTheSecondNotSignedInAnItemPastItsLimitIsStillTold() {
        for (n in 2..3) assertTrue(store().keep(leave(tried = false, n = n)))
        val old = leave(tried = false, n = 4).copy(limitMs = 1)
        assertTrue(store().keep(old))
        assertTrue(store().keep(leave(tried = true, n = 5).copy(limitMs = 1)))
        val server = Server(MyHr.APPLY to Reply.Answer(401))
        flush(store(), server)
        assertEquals(listOf(MyHr.APPLY, MyHr.APPLY), server.calls.map { it.first })
        assertEquals(Outbox.tooOldWords(old), store().told.single().sentence)
        assertEquals(listOf(2, 3, 5).map { "req-000000000000000$it" }, store().waiting.map { it.id })
    }

    /** OB5: one answered "not signed in" is not asked again in the later passes of its run and counts once. */
    @Test
    fun ob5_theCountIsForTheWholeRun() {
        assertTrue(store().keep(leave(tried = true, n = 2)))
        assertTrue(store().keep(leave(tried = false, n = 3)))
        val server = Server(Requests.STATUS to inProgress, MyHr.APPLY to Reply.Answer(401))
        flush(store(), server)
        assertEquals(listOf(Requests.STATUS, MyHr.APPLY, Requests.STATUS, Requests.STATUS), server.calls.map { it.first })
        assertTrue("always about the one being saved", server.calls.filter { it.first == Requests.STATUS }.all { it.second == Requests.statusArgs("req-0000000000000002") })
        assertEquals(2, store().waiting.size)
    }

    /** OB5: only the leave call is refused as not signed in: a younger check-in goes in the same run, and each goes once. */
    @Test
    fun ob5_aLeaveRequestNotSignedInHoldsOnlyItself() {
        val notReceived = Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))
        val done = Reply.Answer(200, fields = mapOf("name" to "X-1"))
        for (refusal in listOf(401, 302)) for (tried in listOf(false, true)) {
            val what = "$refusal, tried $tried"
            store().forget()
            assertTrue(store().keep(leave(tried)))
            assertTrue(store().keep(checkIn()))
            val server = Server(
                // Tried: the question itself is refused first; else the send.
                *listOfNotNull((Requests.STATUS to Reply.Answer(refusal)).takeIf { tried }, Requests.STATUS to notReceived).toTypedArray(),
                *listOfNotNull((MyHr.APPLY to Reply.Answer(refusal)).takeIf { !tried }, MyHr.APPLY to done).toTypedArray(),
                Attendance.CHECK_IN to done,
            )
            flush(store(), server)
            assertEquals(what, listOf(if (tried) Requests.STATUS else MyHr.APPLY, Attendance.CHECK_IN), server.calls.map { it.first })
            assertEquals("$what: only the leave request waits", listOf("req-0000000000000009"), store().waiting.map { it.id })
            assertEquals("$what: nothing is told about it", listOf(ID), store().told.map { it.id })
            server.calls.clear()
            flush(store(), server)
            assertEquals("$what: asked about first, then sent, and the check-in never again", listOf(Requests.STATUS, MyHr.APPLY), server.calls.map { it.first })
            assertTrue(store().waiting.isEmpty())
        }
    }

    /** I7 with OB5: the day's check-out stays behind its check-in; another document goes on. */
    @Test
    fun ob5_theSameDocumentKeepsItsOrder() {
        assertTrue(store().keep(checkIn()))
        assertTrue(store().keep(checkIn(id = "req-0000000000000002", at = T0 + 1).copy(method = Attendance.CHECK_OUT, key = "out|SITE-A|2026-12-06")))
        assertTrue(store().keep(leave(tried = false).copy(madeAt = T0 + 2)))
        val done = Reply.Answer(200, fields = mapOf("name" to "X-1"))
        val server = Server(Attendance.CHECK_IN to Reply.Answer(401), Attendance.CHECK_OUT to done, MyHr.APPLY to done)
        flush(store(), server)
        assertEquals(listOf(Attendance.CHECK_IN, MyHr.APPLY), server.calls.map { it.first })
        assertEquals(listOf(ID, "req-0000000000000002"), store().waiting.map { it.id })
    }

    @Test
    fun ob5_aStatusReadRefusedAsNotSafeSendsNothingAndStopsTheRun() {
        store().keep(checkIn(tried = true))
        store().keep(checkIn(id = "req-0000000000000002", at = T0 + 1, tried = true).copy(doc = "own|SITE-B|2026-12-06", key = "in|SITE-B"))
        val server = Server(Requests.STATUS to Reply.Unsafe("SSLHandshakeException"), Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), server)
        assertEquals("nothing after the refusal, nothing sent", listOf(Requests.STATUS), server.calls.map { it.first })
        assertEquals(2, store().waiting.size)
    }

    @Test
    fun ob5_aSendRefusedAsNotSafeKeepsItUntriedAndStopsTheRun() {
        store().keep(checkIn())
        store().keep(checkIn(id = "req-0000000000000002", at = T0 + 1).copy(doc = "own|SITE-B|2026-12-06", key = "in|SITE-B"))
        val server = Server(Attendance.CHECK_IN to Reply.Unsafe("SSLHandshakeException"))
        flush(store(), server)
        assertEquals("the pass stops at the first refusal", 1, server.count(Attendance.CHECK_IN))
        assertEquals(2, store().waiting.size)
        assertFalse("nothing left the phone: not tried, so the next pass sends without asking first", store().waiting.any { it.tried })
    }

    @Test
    fun ob6_aStepOnAnotherPersonsTaskIsNeverKept() {
        for (step in listOf("start", "wait", "done")) {
            val other = checkIn(id = "req-00000000000000$step".take(20)).copy(method = Tasks.ACT, args = mapOf("action" to step), own = false)
            assertFalse(step, store().keep(other))
        }
        assertTrue(store().waiting.isEmpty())
    }

    @Test
    fun ob8_aLostCheckInMadeOnlineIsKeptOnlyItsMinutes() {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        wall = T0 + 5 * 60_000L
        val server = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")))
        flush(store(), server)
        assertEquals("asked first, never sent again", listOf(Requests.STATUS), server.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
        assertEquals("Check in at Site A, without signal: no answer came in time, so it was not sent again. Check in again.", store().told.single().sentence)
    }

    /** OUT-2: a lost own check-in, within its minutes, that never arrived is sent again by itself: the same ID, unchanged. */
    @Test
    fun out2_aLostOwnCheckInThatNeverArrivedIsSentAgainUnchanged() {
        val lost = checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true)
        store().keep(lost)
        wall = T0 + 60_000L
        store().phoneClock = { com.example.erp.core.ClockMark(wall, 50_000 + 60_000, 3) }
        val server = Server(Requests.STATUS to notReceived, Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), server)
        assertEquals("asked first, then sent", listOf(Requests.STATUS, Attendance.CHECK_IN), server.calls.map { it.first })
        assertEquals(mapOf("request_id" to ID), server.calls[0].second)
        assertEquals("exactly what was kept", lost.args, server.calls[1].second)
        assertTrue(store().waiting.isEmpty())
        assertTrue(store().told.single().ok)
    }

    /** OUT-2: the app's recovery pass runs the outbox while a lost own check-in waits; nothing else starts it. */
    @Test
    fun out2_aPassSendsALostOwnCheckInByItself() {
        Recover.reset()
        Recover.known(true)
        try {
            val server = Server(Requests.STATUS to notReceived, Attendance.CHECK_IN to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
            var runs = 0
            compose.setContent { ResendLost(store()) { runs++; flush(store(), server) } }
            store().keep(checkIn()) // an offline check-in waits for a network, not for a pass
            compose.waitForIdle()
            passNow()
            compose.waitForIdle()
            assertEquals("nothing lost: a pass runs nothing", 0, runs)
            store().forget()
            store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
            compose.waitForIdle()
            passNow()
            compose.waitForIdle()
            assertEquals("the pass sent the lost one", 1, runs)
            assertEquals(listOf(Requests.STATUS, Attendance.CHECK_IN), server.calls.map { it.first })
            assertTrue(store().waiting.isEmpty())
            passNow()
            compose.waitForIdle()
            assertEquals("nothing lost waits: no more runs", 1, runs)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    private val busy = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress"))

    /** Re-check of dc4cfe4d, S1: past its minutes and still being saved, it is closed with "look first" words. */
    @Test
    fun ob8_pastItsMinutesAndStillBeingSavedItIsClosedAndThePersonLooksFirst() {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        val server = Server(Requests.STATUS to busy, Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertEquals("asked, never sent again", 0, server.count(Attendance.CHECK_IN))
        assertTrue(store().waiting.isEmpty())
        assertEquals("This check-in may already be saved. Look at My days before you check in again.", store().told.single().sentence)
    }

    /** S2: within its minutes and still being saved, it waits and is asked again soon. */
    @Test
    fun ob8_withinItsMinutesAndStillBeingSavedItWaits() {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 60_000, 3) }
        val server = Server(Requests.STATUS to busy)
        flush(store(), server)
        assertEquals("asked again in the same run (again == true)", 3, server.count(Requests.STATUS))
        assertEquals(1, store().waiting.size)
        assertTrue(store().told.isEmpty())
    }

    /** S1, S2: past its minutes with an answer that cannot be read, it is kept and asked again (a late "done" still says sent). */
    @Test
    fun ob8_pastItsMinutesWithAnUnreadableAnswerItIsKept() {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
        flush(store(), Server(Requests.STATUS to Reply.Answer(503)))
        assertEquals(1, store().waiting.size)
        assertTrue(store().told.isEmpty())
        flush(store(), Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done"))))
        assertTrue(store().waiting.isEmpty())
        assertTrue("a late done says sent", store().told.single().ok)
    }

    /** Re-check of dc50d42e: after a known restart a check-in still being saved is closed, and the day's check-out behind it goes. */
    @Test
    fun ob8_aKnownRestartClosesAStillSavingCheckInAndTheCheckOutBehindItGoes() {
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        val out = checkIn(id = "req-0000000000000002").copy(method = Attendance.CHECK_OUT, what = "Check out at Site A, without signal", key = "out|SITE-A|2026-12-06", header = null)
        store().keep(out)
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 1_000, 4) } // restarted: another boot count
        val server = Server(Requests.STATUS to busy, Attendance.CHECK_OUT to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), server)
        assertEquals("the check-in is never sent again", 0, server.count(Attendance.CHECK_IN))
        assertEquals("the check-out behind it goes", 1, server.count(Attendance.CHECK_OUT))
        assertTrue(store().waiting.isEmpty())
        assertEquals(
            listOf("This check-in may already be saved. Look at My days before you check in again.", "Sent: Check out at Site A, without signal."),
            store().told.map { it.sentence },
        )
    }

    /** OB11 (b77): an offline check-in still being saved past its one day is closed with "look first", and the check-out behind it goes. */
    @Test
    fun ob11_anOfflineCheckInStillBeingSavedPastItsDayIsClosedAndTheCheckOutBehindItGoes() {
        store().keep(checkIn(tried = true))
        val out = checkIn(id = "req-0000000000000002", at = T0 + 1_000).copy(method = Attendance.CHECK_OUT, what = "Check out at Site A, without signal", key = "out|SITE-A|2026-12-06", header = null)
        store().keep(out)
        // Within its day: it waits, and holds the check-out.
        wall = T0 + Outbox.ONE_DAY_MS - 60_000
        val early = Server(Requests.STATUS to busy, Attendance.CHECK_OUT to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), early)
        assertEquals(0, early.count(Attendance.CHECK_OUT))
        assertEquals(2, store().waiting.size)
        assertTrue(store().told.isEmpty())
        // Past its day: closed, never sent again; the check-out (still within its own day) goes.
        wall = T0 + Outbox.ONE_DAY_MS
        val server = Server(Requests.STATUS to busy, Attendance.CHECK_OUT to Reply.Answer(200, fields = mapOf("name" to "FAE-1")))
        flush(store(), server)
        assertEquals("the check-in is never sent again", 0, server.count(Attendance.CHECK_IN))
        assertEquals("the check-out behind it goes", 1, server.count(Attendance.CHECK_OUT))
        assertTrue(store().waiting.isEmpty())
        assertEquals(
            listOf("This check-in may already be saved. Look at My days before you check in again.", "Sent: Check out at Site A, without signal."),
            store().told.map { it.sentence },
        )
    }

    /** OB11 (b78, cleanup 3.53): a late save still being saved past its `late_save_max_days` is closed with "look first". */
    @Test
    fun ob11_aLateSaveStillBeingSavedPastItsDaysIsClosed() {
        store().keepClock(0)
        assertEquals(TaskResult.Lost(Outbox.KEPT, kept = true), tasks().add(NewTask("Fix the gate", null, null, requestId = "req-0000000000000009"), emptyMap()))
        // Within its 7 days: it waits.
        wall = T0 + 7 * Outbox.ONE_DAY_MS - 60_000
        val early = Server(Requests.STATUS to busy, Tasks.ADD to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(store(), early)
        assertEquals(0, early.count(Tasks.ADD))
        assertEquals(1, store().waiting.size)
        assertTrue(store().told.isEmpty())
        // Past them: closed, never sent again.
        wall = T0 + 7 * Outbox.ONE_DAY_MS
        val server = Server(Requests.STATUS to busy, Tasks.ADD to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(store(), server)
        assertEquals(0, server.count(Tasks.ADD))
        assertTrue(store().waiting.isEmpty())
        assertEquals("New task: Fix the gate: it may already be saved. Look at the task before you do it again.", store().told.single().sentence)
        assertFalse(store().told.single().ok)
    }

    /** OB11 with the corrected time: the phone's clock was set back after the item was saved, and a new start answer says so. */
    @Test
    fun ob11_theDayRunsOnTheServersTimeWhenThePhonesClockWasSetBack() {
        store().keep(checkIn(tried = true).copy(offsetS = 0))
        wall = T0 + Outbox.ONE_DAY_MS - 3_600_000 // on the phone's clock, an hour still to go
        // Before the new start answer: within its day on the phone's clock, it waits.
        flush(store(), Server(Requests.STATUS to busy))
        assertEquals(1, store().waiting.size)
        // The server's clock is now two hours ahead of the phone's: its day is over.
        store().keepClock(2 * 3600L)
        val server = Server(Requests.STATUS to busy, Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertEquals(0, server.count(Attendance.CHECK_IN))
        assertTrue(store().waiting.isEmpty())
        assertEquals(Outbox.maybeSavedWords(checkIn()), store().told.single().sentence)
    }

    /** S1: without a boot count, a first in_progress is never closed for that alone. */
    @Test
    fun ob8_noBootCountNeverClosesAFirstInProgress() {
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, -1) }
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 60_000, -1) }
        flush(store(), Server(Requests.STATUS to busy))
        assertEquals(1, store().waiting.size)
    }

    /** Review of e31c8bc9: past its minutes a lost own check-in no longer starts passes. */
    @Test
    fun out2_pastItsMinutesALostCheckInStartsNoPass() {
        Recover.reset()
        Recover.known(true)
        try {
            var runs = 0
            compose.setContent { ResendLost(store()) { runs++ } }
            store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
            store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000 + 6 * 60_000, 3) }
            store().keepClock(0) // a change, so the page reads the outbox again
            compose.waitForIdle()
            passNow()
            compose.waitForIdle()
            assertEquals(0, runs)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** Re-review 6: a lost online check-in's minutes run on the time since boot; a wall clock set back keeps it no longer. */
    @Test
    fun ob8_theWallClockSetBackKeepsALostOnlineCheckInNoLonger() {
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        assertEquals("the phone's clocks are kept with it", com.example.erp.core.ClockMark(T0, 50_000, 3), store().waiting.single().mark)
        // Six minutes later by the time since boot, but the wall clock was set an hour back.
        wall = T0 - 3_600_000
        store().phoneClock = { com.example.erp.core.ClockMark(wall, 50_000 + 6 * 60_000, 3) }
        val server = Server(Requests.STATUS to notReceived, Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertEquals("asked first, never sent again", listOf(Requests.STATUS), server.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
    }

    /** Re-review 6: after a restart the time since boot says nothing: asked about, not kept longer. */
    @Test
    fun ob8_aRestartEndsALostOnlineCheckIn() {
        store().phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }
        store().keep(checkIn(tried = true).copy(limitMs = Outbox.onlineLimitMs(5), online = true))
        store().phoneClock = { com.example.erp.core.ClockMark(T0 + 60_000, 10_000, 4) }
        val server = Server(Requests.STATUS to notReceived, Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertEquals(listOf(Requests.STATUS), server.calls.map { it.first })
        assertTrue(store().waiting.isEmpty())
    }

    /** Re-review 3: the pass judges the limit on the corrected time (the offset now against the item's own). */
    @Test
    fun i8_thePassUsesTheServersTimeForTheLimit() {
        store().keep(checkIn().copy(offsetS = 0))
        // The server's clock is now two days ahead of the phone's: the phone's clock was set back after the item was made.
        store().keepClock(2 * 24 * 3600L)
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200))
        flush(store(), server)
        assertTrue("past its day on the server's time: never sent", server.calls.isEmpty())
        assertEquals(Outbox.tooOldWords(checkIn()), store().told.single().sentence)
    }

    /** Re-review 9: an item removed while the pass runs is not marked or sent (markTried's `still`). */
    @Test
    fun i4_anItemRemovedDuringThePassIsNotSent() {
        val second = checkIn(id = "req-0000000000000002", at = T0 + 1).copy(doc = "own|SITE-B|2026-12-06", key = "in|SITE-B")
        store().keep(checkIn())
        store().keep(second)
        val server = Server(Attendance.CHECK_IN to Reply.Answer(200), onCall = { store().remove(second.id) })
        flush(store(), server)
        assertEquals("only the first was sent", 1, server.count(Attendance.CHECK_IN))
        assertTrue(store().waiting.isEmpty())
    }

    /** Re-review 9: the screen's `own` for a task step: only the task's responsible; another's or an unknown task is not own. */
    @Test
    fun ob6_aStepIsOnOnesOwnTaskOnlyForItsResponsible() {
        val task = com.example.erp.core.TeamTask("TASK-A", "Clear the drain", com.example.erp.core.TaskState.OPEN, null, responsible = "a@example.com")
        val lists = com.example.erp.core.TaskLists(listOf(task), emptyList(), emptyList(), null)
        assertTrue(ownTask(lists, "TASK-A", "a@example.com"))
        assertFalse("another person's task", ownTask(lists, "TASK-A", "b@example.com"))
        assertFalse("a task not in the lists", ownTask(lists, "TASK-B", "a@example.com"))
        val nobody = com.example.erp.core.TaskLists(listOf(task.copy(responsible = null)), emptyList(), emptyList(), null)
        assertFalse("no responsible, no person", ownTask(nobody, "TASK-A", null))
    }

    /** Re-review 10: a stored outbox that cannot be opened while the app is open has its own words. */
    @Test
    fun ob10_anUnreadableOutboxIsSaidSo() {
        assertFalse(store().unreadable)
        Safe(app).put(OutboxStore.NAME, "not an outbox")
        assertTrue(store().unreadable)
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        assertEquals(TaskResult.Lost(Outbox.UNREADABLE), tasks().add(task, emptyMap()))
    }

    @Test
    fun ob9_aClockChangedOrARestartSinceTheLastStartAnswerIsSeen() {
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }
        assertEquals("no server time yet", OutboxStore.Checked(null, "no time", noTime = true), store().checked("no time"))
        store().keepClock(-3)
        assertEquals(OutboxStore.Checked(-3, null), store().checked("no time"))
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000 + 600_000 + 60_000, 50_000 + 600_000, 3) }
        assertEquals("a minute's drift is fine", OutboxStore.Checked(-3, null), store().checked("no time"))
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000 + 600_000 + 180_000, 50_000 + 600_000, 3) }
        assertEquals(OutboxStore.Checked(null, Outbox.CLOCK_CHANGED), store().checked("no time"))
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 5_000, 4) }
        assertEquals(OutboxStore.Checked(null, Outbox.CLOCK_RESTARTED), store().checked("no time"))
    }

    /** b35 follow-up2 6: a task's late save checks the phone's clock too: a changed clock keeps nothing and says why. */
    @Test
    fun l1_aTaskLateSaveWithAChangedClockIsNotKept() {
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }
        store().keepClock(-3)
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000 + 3_600_000, 50_000 + 60_000, 3) }
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        assertEquals("a task's own words, not the check-in's", TaskResult.Lost(Outbox.TASK_CLOCK_CHANGED), tasks().add(task, emptyMap()))
        assertTrue(store().waiting.isEmpty())
    }

    /** b35 follow-up 4: without a server time yet a task step is not kept and the answer stays as it was (never "restarted"). */
    @Test
    fun l1_aTaskLateSaveWithoutAServerTimeKeepsTheAnswer() {
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        val result = tasks().add(task, emptyMap())
        assertTrue("$result", result != TaskResult.Lost(Outbox.KEPT, kept = true) && result != TaskResult.Lost(Outbox.TASK_CLOCK_RESTARTED))
        assertTrue(store().waiting.isEmpty())
    }

    /** b35 follow-up 3, item 1: a restart since the last start answer keeps no task step either, said in a task's words. */
    @Test
    fun l1_aTaskLateSaveAfterARestartIsNotKept() {
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }
        store().keepClock(-3)
        store().phoneClock = { com.example.erp.core.ClockMark(1_000_000 + 60_000, 10_000, 4) }
        val task = NewTask("Fix the gate", null, null, requestId = "req-0000000000000009")
        assertEquals(TaskResult.Lost(Outbox.TASK_CLOCK_RESTARTED), tasks().add(task, emptyMap()))
        assertTrue(store().waiting.isEmpty())
    }

    @Test
    fun wipedWithTheSafe() {
        store().keep(checkIn())
        Safe.wipe(app)
        store().forgetMemory()
        assertTrue(store().waiting.isEmpty())
        assertTrue(newProcess().waiting.isEmpty())
    }

    @Test
    fun theSignOutQuestionListsWhatIsUnsentFirst() {
        store().keep(checkIn())
        compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
        listed()
        compose.onNodeWithText("Not sent yet, and erased by signing out: Check in at Site A, without signal.", substring = true).assertIsDisplayed()
        assertEquals("1 saved on this phone not sent yet. Signing out erases them.", unsentWords(store().waiting, list = false))
        assertNull(unsentWords(emptyList(), list = true))
    }

    /** The sign-out question has read what waits (off the main thread). */
    private fun listed() {
        compose.waitForIdle()
        compose.waitUntil(30_000) { compose.onAllNodesWithText("Loading…").fetchSemanticsNodes().isEmpty() }
    }

    /** The owner's agent's review of 3de434d2b: what waits is read off the main thread; "Sign out" waits for the list, but not for ever; "Cancel" never waits. */
    @Test
    fun p370_signOutWaitsForTheListButNeverForEver() {
        val (held, go) = java.util.concurrent.CountDownLatch(1) to java.util.concurrent.CountDownLatch(1)
        val holder = kotlin.concurrent.thread { synchronized(ChatStore) { held.countDown(); go.await() } }
        try {
            held.await()
            var (out, stay) = 0 to 0
            compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({ out++ }, { stay++ }) } }
            compose.onNodeWithText("Loading…").assertIsDisplayed()
            compose.onNodeWithText(SIGN_OUT_QUESTION, substring = true).assertIsDisplayed()
            compose.onNodeWithText("Sign out").assertIsNotEnabled().performClick()
            compose.onNodeWithText("Cancel").performClick()
            assertEquals("only Cancel answers", 0 to 1, out to stay)
            listed()
            compose.onNodeWithText("Chat messages not sent yet could not be counted. Signing out erases them. ${Outbox.CANNOT_READ_ERASED}").assertIsDisplayed()
            compose.onNodeWithText("Sign out").assertIsEnabled().performClick()
            assertEquals(1, out)
        } finally {
            go.countDown()
            holder.join()
        }
    }

    /** One limit for the whole wait: what changes while the question is read never starts it anew. A late answer, and a change after it, still show. */
    @Test
    fun p370_aChangeWhileTheSignOutQuestionIsReadStartsNoNewWait() {
        val (held, go) = java.util.concurrent.CountDownLatch(1) to java.util.concurrent.CountDownLatch(1)
        val holder = kotlin.concurrent.thread { synchronized(ChatStore) { held.countDown(); go.await() } }
        try {
            held.await()
            store().keep(checkIn())
            compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
            compose.onNodeWithText("Sign out").assertIsNotEnabled()
            // A change each second, for much longer than the limit.
            for (second in 1..20) {
                if (compose.onAllNodesWithText("Loading…").fetchSemanticsNodes().isEmpty()) break
                store().keepClock(second.toLong())
                Thread.sleep(1_000)
                compose.waitForIdle()
            }
            compose.onNodeWithText("Loading…").assertDoesNotExist()
            compose.onNodeWithText(Outbox.CANNOT_READ_ERASED, substring = true).assertIsDisplayed()
            compose.onNodeWithText("Sign out").assertIsEnabled()
            store().keepClock(99)
            compose.waitForIdle()
            compose.onNodeWithText("Sign out").assertIsEnabled()
        } finally {
            go.countDown()
            holder.join()
        }
        fun named() = compose.onAllNodesWithText("Check in at Site A, without signal", substring = true).fetchSemanticsNodes().isNotEmpty()
        compose.waitUntil(30_000) { named() }
        compose.onNodeWithText(Outbox.CANNOT_READ_ERASED, substring = true).assertDoesNotExist()
        store().remove(ID)
        compose.waitUntil(30_000) { !named() }
        listed()
        compose.onNodeWithText("Sign out").assertIsEnabled()
    }

    /** P370 rows 1 to 5: every other value sign-out erases, put on the phone as the app keeps it; [run], then all of it goes. */
    private fun keptElsewhere(run: () -> Unit) {
        val times = app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE)
        val (canSend, now, word) = Triple(ReceiverInbox.canSend, ReceiverInbox.now, ReceiverInbox.word)
        try {
            Safe(app).put(ServerWalk.KEPT, """{"label":"Site B","points":[[1,2,3,"t"]],"signed":"doc"}""")
            Safe(app).put(ServerHr.DRAFT, """{"request_id":"req-leave-0000000001","leave_type":"Casual Leave","from_date":"2026-12-28","to_date":"2026-12-29"}""")
            times.edit().putString(SendSafe.FENCE_EVENTS, "sealed").commit()
            ReceiverInbox.canSend = { false }
            ReceiverInbox.now = { 1_000_000L }
            ReceiverInbox.word = { "VERIFY" }
            ReceiverInbox.follow(app, listOf(com.example.erp.core.Grant.NumberReceiver("testing")))
            ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
            run()
        } finally {
            ReceiverInbox.forget(app)
            ReceiverInbox.canSend = canSend
            ReceiverInbox.now = now
            ReceiverInbox.word = word
            times.edit().clear().commit()
            com.example.erp.face.TeamMarks.wipe(app)
            Safe(app).remove(ServerWalk.KEPT)
            Safe(app).remove(ServerHr.DRAFT)
        }
    }

    private val leaveWords = "Leave request: ${com.example.erp.core.Inbox.short("Casual Leave")}, ${MyHr.span(java.time.LocalDate.of(2026, 12, 28), java.time.LocalDate.of(2026, 12, 29))}"

    /** P370 rows 1 and 5. */
    @Test
    fun p370_row1_theSignOutQuestionNamesWhatWaitsOutsideTheOutbox() = keptElsewhere {
        store().keep(checkIn())
        compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
        listed()
        compose.onNodeWithText(
            "Not sent yet, and erased by signing out: Check in at Site A, without signal; Site walk of Site B, signed; $leaveWords; Site entry and exit times; Number-check messages: 1.",
            substring = true,
        ).assertIsDisplayed()
        // Past the offline hours only how many: the messages may be several.
        assertEquals("At least 5 saved on this phone not sent yet. Signing out erases them.", unsentWords(store().waiting, list = false, others = otherUnsent(app, store().waiting)))
        // The question only reads: everything is still there.
        assertNotNull(Safe(app).get(ServerWalk.KEPT))
        assertNotNull(Safe(app).get(ServerHr.DRAFT))
        assertEquals(1, ReceiverInbox.all().size)
        // A leave request the outbox holds already is named once; a walk with nothing recorded is no work.
        assertFalse(leaveWords in otherUnsent(app, listOf(checkIn(id = "req-leave-0000000001"))))
        Safe(app).put(ServerWalk.KEPT, """{"label":"Site B","points":[],"signed":null}""")
        assertTrue(otherUnsent(app, emptyList()).none { "alk" in it })
    }

    /** P370 row 2: points recorded, not signed yet. */
    @Test
    fun p370_row2_aWalkNotFinishedIsNamedSo() {
        Safe(app).put(ServerWalk.KEPT, """{"label":"Site B","points":[[1,2,3,"t"]],"signed":null}""")
        try {
            compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
            listed()
            compose.onNodeWithText("Not sent yet, and erased by signing out: Site walk of Site B, not finished.").assertIsDisplayed()
        } finally {
            Safe(app).remove(ServerWalk.KEPT)
        }
    }

    /** A chat client whose library still keeps [count] messages. */
    private fun chatWith(count: Int?) = object : ChatClient {
        override fun spaces() = emptyList<com.example.erp.core.Space>()
        override fun actions(sign: (String, (Boolean, String?) -> Unit) -> Unit): ChatActions = error("not used")
        override fun pusher(address: String?) = true
        override fun close(): kotlinx.coroutines.Job? = null
        override val queued: Int? = count
    }

    /** P370, the owner's C3 of 23 Dec 2026, point 4: unsent chat messages are named by their count, never their words; also when the store is closed; not known is said as not known. */
    @Test
    fun p370_c3_theSignOutQuestionNamesUnsentChatMessages() {
        ChatStore.forget(app)
        try {
            assertEquals("no chat on this phone", 0, ChatStore.unsentCount(app))
            Safe(app).put(ChatStore.SESSION, "a chat session")
            ChatStore.hold(chatWith(2))
            ChatStore.unsent["typed"] = ChatUnsent("room", null, "Concrete at 11", java.time.LocalDateTime.of(2026, 12, 23, 9, 0))
            val list = androidx.compose.runtime.mutableStateOf(true)
            compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}, list.value) } }
            listed()
            compose.onNodeWithText("Not sent yet, and erased by signing out: Chat messages: 3.").assertIsDisplayed()
            compose.onNodeWithText("Concrete", substring = true).assertDoesNotExist()
            // Handed over, not named by the library yet: only the number written before it knows of it. A lower one hides nothing.
            val open = ChatStore.dir(app).apply { mkdirs() }
            for ((note, all) in listOf(3 to 4, 1 to 3)) {
                assertTrue(ChatStore.note(open, note))
                assertEquals("noted $note, queued 2, typed 1", all, ChatStore.unsentCount(app))
            }
            java.io.File(open, "unsent").delete()
            // Past the offline hours, or Chat not opened since the app started: the number chat left, and only how many things.
            ChatStore.close()
            assertNull("no number: not known", ChatStore.unsentCount(app))
            val folder = ChatStore.dir(app).apply { mkdirs() }
            assertTrue(ChatStore.note(folder, 2))
            assertEquals(3, ChatStore.unsentCount(app))
            list.value = false
            listed()
            compose.onNodeWithText("At least 1 saved on this phone not sent yet. Signing out erases them.").assertIsDisplayed()
            compose.onNodeWithText("hat", substring = true).assertDoesNotExist()
            // Nothing waits: nothing is said, also without Chat opened.
            ChatStore.unsent.clear()
            assertTrue(ChatStore.note(folder, 0))
            assertEquals(0, ChatStore.unsentCount(app))
            assertTrue(otherUnsent(app, emptyList()).none { "hat" in it })
            // Not known, damaged, or a new number that could not be written: never an old number.
            for (kept in listOf("?", "", "-1", "two")) {
                java.io.File(folder, "unsent").writeText(kept)
                assertNull(kept, ChatStore.unsentCount(app))
            }
            assertTrue(ChatStore.note(folder, 0))
            java.io.File(folder, "unsent.new").mkdirs()
            assertFalse(ChatStore.note(folder, 1))
            assertNull(ChatStore.unsentCount(app))
            java.io.File(folder, "unsent.new").delete()
            assertTrue(ChatStore.note(folder, 4))
            // The wipe takes the number with the store; a late write never brings the folder back.
            ChatStore.forget(app)
            assertEquals("a wipe leaves no count", 0, ChatStore.unsentCount(app))
            assertFalse(ChatStore.note(folder, 4))
            assertFalse(folder.exists())
            Safe(app).put(ChatStore.SESSION, "the next person's chat session")
            assertNull(ChatStore.unsentCount(app))
            assertEquals("Chat messages not sent yet could not be counted. Signing out erases them.", unsentWords(emptyList(), list = true, chatUnknown = true))
            assertEquals("This phone may hold more that is not sent yet. Signing out erases it.", unsentWords(emptyList(), list = false, chatUnknown = true))
        } finally {
            ChatStore.forget(app)
        }
    }

    /** P370 rows 3 and 4. */
    @Test
    fun p370_row3_theSignOutQuestionNamesWorkItCannotRead_neverWhileLocked() = keptElsewhere {
        ReceiverInbox.forget(app)
        Safe(app).put(OutboxStore.NAME, "not an outbox")
        Safe(app).put(ServerWalk.KEPT, "not a walk")
        Safe(app).put(ServerHr.DRAFT, "not a leave request")
        Safe(app, "safe-receiver").put("waiting", "not a list")
        compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
        listed()
        compose.onNodeWithText(
            "Not sent yet, and erased by signing out: A site walk that cannot be read; A leave request that cannot be read; Site entry and exit times; " +
                "Number-check messages that cannot be read. ${Outbox.CANNOT_READ_ERASED}",
            substring = true,
        ).assertIsDisplayed()
        assertEquals(Outbox.CANNOT_READ_ERASED, unsentWords(emptyList(), list = false, unreadable = true))
        // Locked is not "cannot be read": only what is known without the key is named.
        ReceiverInbox.forget(app)
        Session.lock()
        assertFalse(store().unreadable)
        assertEquals(listOf("Site entry and exit times"), otherUnsent(app, emptyList()))
    }

    /** P384 with P370: before an update every kind of unsent work counts; locked, what was seen or what is known without the key. */
    @Test
    fun p384_beforeAnUpdateTheWorkOutsideTheOutboxCountsToo() = keptElsewhere {
        store().keep(checkIn())
        assertEquals("a check-in, a walk, a leave request, site times, messages", 5, unsentForUpdate(app, store(), 0))
        drawnKept("""{"a":${fence("Yard")}}""") { assertEquals("a drawn fence, also before a pass has counted it", 6, unsentForUpdate(app, store(), 0)) }
        ReceiverInbox.forget(app)
        Session.lock()
        assertEquals("locked: what was last seen", 5, unsentForUpdate(app, store(), 5))
        assertEquals("locked in a just started app: the site times are known without the key", 1, unsentForUpdate(app, store(), 0))
    }

    /** P370: all five kinds at the largest text: the list scrolls, so the question is reached and both answers stay on screen. */
    @Test
    @Config(sdk = [35], fontScale = 2.0f)
    fun p370_aLongListNeverPushesTheQuestionOutOfReach() = keptElsewhere {
        store().keep(checkIn())
        // Counted by its file, never opened here (kept that way by PhoneFacesTest's x32 cases).
        java.io.File(app.noBackupFilesDir, "team-marks").apply { mkdirs() }.resolve("final-capture-1.sealed").writeText("x")
        compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}) } }
        listed()
        compose.onNodeWithText("Number-check messages: 1. Also erased: 1 team mark the company system refused.", substring = true).assertExists()
        compose.onNodeWithText(SIGN_OUT_QUESTION, substring = true).performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Sign out").assertIsDisplayed()
        compose.onNodeWithText("Cancel").assertIsDisplayed()
    }

    /** P298 with P370: a drawn fence that waits has its own line beside the outbox's. */
    @Test
    fun p298_theLinesSayADrawnFenceBesideTheRest() {
        Safe(app).put(OutboxStore.NAME, "not an outbox")
        DrawnWaiting.count = 1
        try {
            compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store()) } }
            compose.onNodeWithText(Outbox.CANNOT_READ).assertExists()
            compose.onNodeWithText(com.example.erp.core.DrawnFence.WAITING).assertExists()
        } finally {
            DrawnWaiting.count = 0
        }
    }

    /** The kept drawn fences ([ServerWalk.DRAWN]) as the draw page keeps them; put on the phone while [run] runs. */
    private fun drawnKept(text: String, run: () -> Unit) {
        assertEquals("the app was just started: no sending pass has counted them", 0, DrawnWaiting.count)
        assertTrue(Safe(app).put(ServerWalk.DRAWN, text))
        try {
            run()
            assertEquals("the question only reads", text, Safe(app).get(ServerWalk.DRAWN) ?: text.takeIf { !Session.isOpen })
        } finally {
            Safe(app).remove(ServerWalk.DRAWN)
        }
    }

    private fun fence(name: String, more: String = "") = """{"site":"SITE-A","name":"$name","reason":"","args":{"label":"$name"},"corners":[]$more}"""

    /** P298, P370: the fence is named from the safe, also just after a start, when no pass has counted what waits. */
    @Test
    fun p298_theQuestionNamesASignedFenceJustAfterAStart() = drawnKept("""{"a":${fence("Yard")},"b":${fence("Gate", ""","refused":"No."""")}}""") {
        val list = androidx.compose.runtime.mutableStateOf(true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { SignOutDialog({}, {}, list.value) } }
        listed()
        compose.onNodeWithText("Not sent yet, and erased by signing out: Fence drawn on the map: Yard. Also erased: 1 fence drawn on the map that the company system refused.").assertIsDisplayed()
        // Past the offline hours ("Not finished"): how many, never what.
        list.value = false
        listed()
        compose.onNodeWithText("At least 1 saved on this phone not sent yet. Signing out erases them. Also erased: 1 thing saved on this phone that the company system refused.").assertIsDisplayed()
        compose.onNodeWithText("ence", substring = true).assertDoesNotExist()
        Session.lock()
        assertEquals("locked: nothing is said to be damaged", emptyList<String>(), otherUnsent(app, emptyList()))
    }

    /** P298, P370: a refused fence is never "not sent yet"; what cannot be read is said, once; nothing kept says nothing. */
    @Test
    fun p298_aFenceIsSaidAsItIs() {
        val unreadable = "Fences drawn on the map that cannot be read"
        assertEquals(emptyList<String>() to 0, ServerWalk.drawnWords(null))
        assertEquals("does not open with the open key", listOf(unreadable) to 0, ServerWalk.drawnWords(""))
        assertEquals(listOf(unreadable) to 0, ServerWalk.drawnWords("not the fences"))
        val notKnown = com.example.erp.core.DrawnFence.SAVED_NOT_KNOWN
        assertEquals(
            "the readable ones by name beside those that are not",
            listOf("Fence drawn on the map: Yard", unreadable) to 0,
            ServerWalk.drawnWords("""{"a":7,"b":{"name":"Pit"},"c":${fence("Yard")},"d":{"name":"Pit","args":"x","refused":"$notKnown"}}"""),
        )
        assertEquals("refused, also when the rest of it cannot be read", emptyList<String>() to 2, ServerWalk.drawnWords("""{"a":${fence("Yard", ""","refused":"No."""")},"b":{"refused":"No."}}"""))
        assertEquals("Also erased: 2 fences drawn on the map that the company system refused.", unsentWords(emptyList(), list = true, refusedFences = 2))
        assertEquals("Also erased: 2 things saved on this phone that the company system refused.", unsentWords(emptyList(), list = false, refusedFences = 2))
    }

    /** P370 row 11: refused marks never go, so they are not "not sent yet" and not in its count; their sentence may stand alone. */
    @Test
    fun p370_row11_refusedTeamMarksHaveTheirOwnSentence() {
        val two = "Also erased: 2 team marks the company system refused."
        assertEquals(two, unsentWords(emptyList(), list = true, refused = 2))
        assertEquals("1 saved on this phone not sent yet. Signing out erases them. $two", unsentWords(listOf(checkIn()), list = false, refused = 2))
        assertNull(unsentWords(emptyList(), list = true, refused = 0))
    }

    /** P370: null is only "nothing stored" or "locked"; what does not open with the open key reads as "". */
    @Test
    fun p370_theSafeTellsLockedFromDamaged() {
        val safe = Safe(app)
        assertNull("nothing stored", safe.read("walk"))
        safe.put("walk", "a walk")
        assertEquals("a walk", safe.read("walk"))
        Session.lock()
        assertNull("locked", safe.read("walk"))
        Session.open(ByteArray(32) { 9 })
        assertEquals("sealed with another key", "", safe.read("walk"))
        app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).edit().putString("walk", "%%%").commit()
        assertEquals("not even base64", "", safe.read("walk"))
        safe.remove("walk")
    }

    /** P370 row 6, for a site entry or exit time that cannot be read (C3, point 2): the same line. */
    @Test
    fun p370_row6_aLineShowsWhileASiteTimeCannotBeRead() {
        val before = SendSafe.chip
        SendSafe.chip = PlayedChip()
        try {
            assertTrue(SendSafe.ready(app))
            assertTrue(SendSafe.put(app, SendSafe.FENCE_EVENTS, """[{"id":"e-1"}]"""))
            compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store()) } }
            compose.waitUntil(30_000) { compose.onAllNodesWithText(Outbox.CANNOT_READ).fetchSemanticsNodes().isNotEmpty() }
            assertEquals(listOf("Site entry and exit times that cannot be read"), otherUnsent(app, emptyList()))
        } finally {
            SendSafe.wipe(app)
            SendSafe.chip = before
        }
    }

    /** P370 row 6. */
    @Test
    fun p370_row6_aLineShowsWhileKeptWorkCannotBeRead() {
        Safe(app).put(OutboxStore.NAME, "not an outbox")
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store()) } }
        compose.onNodeWithText(Outbox.CANNOT_READ).assertIsDisplayed()
        assertEquals("left as it is", "not an outbox", Safe(app).get(OutboxStore.NAME))
        // Drawn again and again: the text that failed is remembered, never past the lock.
        val memo = OutboxStore::class.java.getDeclaredField("memo").apply { isAccessible = true }
        val first = memo.get(store())
        assertNotNull(first)
        assertTrue(store().unreadable && memo.get(store()) === first)
        Session.lock()
        assertFalse("locked is not damaged", store().unreadable)
        Session.open(ByteArray(32) { 7 })
        assertTrue(store().unreadable)
        // Readable again (or gone): no line.
        compose.runOnIdle { store().forget() }
        compose.waitForIdle()
        compose.onNodeWithText(Outbox.CANNOT_READ).assertDoesNotExist()
    }

    /** P370 row 7: an unreadable outbox goes too, its senders' stores with it; while locked nothing goes. */
    @Test
    fun p370_row7_anUnreadableOutboxIsErasedOnceTheAppIsOpen_neverWhileLocked() {
        Safe(app).put(OutboxStore.NAME, "not an outbox")
        var gone = 0
        store().senders = mapOf("team" to object : OutboxStore.Sender {
            override fun send(item: Pending, writer: Transport) = com.example.erp.core.Settled.Keep(stop = true)
            override fun forget() { gone++ }
        })
        try {
            Session.lock()
            assertNull("locked", store().forget())
            assertEquals(0, gone)
            assertNotNull(Safe(app).sealed(OutboxStore.NAME))
            Session.open(ByteArray(32) { 7 })
            assertEquals(Outbox.UNCOUNTED, store().forget())
            assertEquals(1, gone)
            assertNull(Safe(app).sealed(OutboxStore.NAME))
        } finally {
            store().senders = emptyMap()
        }
    }

    @Test
    fun theLineOverTheAppSaysHowManyWait() {
        store().keep(checkIn())
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store()) } }
        compose.onNodeWithText("Saved on this phone, 1 waiting to send.").assertIsDisplayed()
    }

    private fun teamMark() = Pending("req-team-0000000001", com.example.erp.core.TeamOffline.SYNC, mapOf("capture_id" to "capture-1"), "Mark Worker E1 present, without signal", "k", "k", "a@example.com", T0, null)

    @Test
    fun aWaitingTeamMark_offline_saysItGoesWhenOnline() {
        assertTrue(store().keep(teamMark()))
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store(), online = { false }) } }
        compose.onNodeWithText(com.example.erp.core.TeamOffline.MARKS_WAITING).assertIsDisplayed()
    }

    @Test
    fun aWaitingTeamMark_online_saysItIsSentAgainSoon() {
        assertTrue(store().keep(teamMark()))
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(store(), online = { true }) } }
        compose.onNodeWithText(com.example.erp.core.TeamOffline.MARKS_AGAIN).assertIsDisplayed()
    }

    private val decideArgs = mapOf("name" to "PE-1", "action" to "Approve", "request_id" to ID)

    /** S10, SD6 and SD5: a payment approved with a lost answer is kept with its header, sent again unchanged once, then told. */
    @Test
    fun sd6_aKeptPaymentIsSentAgainUnchangedOnceAndToldSent() {
        val box = store()
        box.keepClock(-2)
        assertTrue(box.keepDecision(com.example.erp.core.OtherApprovals.DECIDE, decideArgs, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        assertTrue("kept twice: one item", box.keepDecision(com.example.erp.core.OtherApprovals.DECIDE, decideArgs, ID, "eyJ2.OTHER", madeAt = wall))
        val again = newProcess()
        assertEquals("sealed with its signature, unchanged", "eyJ1Ijoi.MEUCIQ", again.decisionHeader(ID))
        assertEquals(-2L, again.waiting.single().offsetS)
        assertNull("never sent as a waiting check-in", again.pendingCheckIn())
        val server = Server(Requests.STATUS to notReceived, com.example.erp.core.OtherApprovals.DECIDE to Reply.Answer(200, fields = mapOf("ok" to "true")))
        flush(again, server)
        assertEquals("asked first: it may have arrived", 1, server.count(Requests.STATUS))
        assertEquals(listOf(com.example.erp.core.OtherApprovals.DECIDE to decideArgs), server.calls.filter { it.first == com.example.erp.core.OtherApprovals.DECIDE })
        assertEquals(com.example.erp.core.SignedDecision.SENT, again.told.single().sentence)
        assertNull(again.decisionHeader(ID))
        flush(again, server)
        assertEquals("carried out once: never sent again", 1, server.count(com.example.erp.core.OtherApprovals.DECIDE))
    }

    /** P319 (Opus): a kept whole sheet the server took says how many workers were not changed, never a bare "Approval sent.". */
    @Test
    fun s16_aKeptSheetSaysHowManyWereNotChanged() {
        val sheet = com.example.erp.core.SheetReview.METHOD
        val args = mapOf("names" to """[{"name":"FAE-1","revision":2},{"name":"FAE-2","revision":5}]""", "decision" to "Approve", "request_id" to ID)
        val results = """[{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}, {"name": "FAE-2", "ok": false, "code": "review_one_by_one", "skipped": true}]"""
        val words = "Sent. 1 worker was not changed. Read the sheet again."
        // Sent now by the outbox.
        val box = store()
        assertTrue(box.keepDecision(sheet, args, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        flush(box, Server(Requests.STATUS to notReceived, sheet to Reply.Answer(200, fields = mapOf("results" to results, "request_id" to ID))))
        assertEquals("with the Open button", listOf(com.example.erp.core.Told(ID, words, ok = false, sheet)), box.told)
        assertTrue(box.waiting.isEmpty())
        box.dismiss(ID)
        // It had arrived: its first answer, from `request_status`; nothing is sent.
        assertTrue(box.keepDecision(sheet, args, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        val arrived = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "review_many", "answer": $results}]""")))
        flush(box, arrived)
        assertEquals(0, arrived.count(sheet))
        assertEquals(words, box.told.single().sentence)
        box.dismiss(ID)
        // Every entry approved: the usual words.
        assertTrue(box.keepDecision(sheet, args, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        val all = """[{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}, {"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}]"""
        flush(box, Server(Requests.STATUS to notReceived, sheet to Reply.Answer(200, fields = mapOf("results" to all, "request_id" to ID))))
        assertEquals(listOf(com.example.erp.core.Told(ID, com.example.erp.core.SignedDecision.SENT, ok = true, sheet)), box.told)
    }

    /** S16 (P315): a kept step with a Reject is told by each entry's own decision, sent now or found to have arrived. */
    @Test
    fun s16_aKeptStepWithARejectIsToldByItsOwnDecisions() {
        val sheet = com.example.erp.core.SheetReview.METHOD
        val args = mapOf("names" to """[{"name":"FAE-1","revision":2,"decision":"Reject"},{"name":"FAE-2","revision":5,"decision":"Approve"}]""", "site" to "SITE-A", "request_id" to ID)
        val approved = """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}"""
        val cases = mapOf(
            """[{"name": "FAE-1", "ok": true, "code": "done", "state": "Rejected"}, $approved]""" to com.example.erp.core.Told(ID, "Done: 1 approved, 1 rejected.", ok = true, sheet),
            """[{"name": "FAE-1", "ok": false, "code": "refused", "rule": "not_ready"}, $approved]""" to com.example.erp.core.Told(ID, "Sent. 1 worker was not changed. Read the sheet again.", ok = false, sheet),
            "not a list" to com.example.erp.core.Told(ID, com.example.erp.core.SheetReview.SENT_NOT_KNOWN_REJECTS, ok = false, sheet),
        )
        val box = store()
        for ((results, told) in cases) {
            val now = Server(Requests.STATUS to notReceived, sheet to Reply.Answer(200, fields = mapOf("results" to results, "request_id" to ID)))
            val arrived = Server(Requests.STATUS to Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
                "found" to if (results.startsWith("[")) """[{"what": "call", "method": "review_many", "answer": $results}]""" else "[]")))
            for (server in listOf(now, arrived)) {
                assertTrue(box.keepDecision(sheet, args, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
                flush(box, server)
                assertEquals(results, listOf(told), box.told)
                assertTrue(box.waiting.isEmpty())
                box.dismiss(ID)
            }
            assertEquals("had arrived: never sent again", 0, arrived.count(sheet))
        }
    }

    /** S10, SD7: past `decision_resend_hours` it is never sent; the person is told to approve again. */
    @Test
    fun sd7_pastItsHoursADecisionIsNotSentAndThePersonApprovesAgain() {
        assertTrue(store().keepDecision(com.example.erp.core.OtherApprovals.DECIDE, decideArgs, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        wall += com.example.erp.core.SignedDecision.RESEND_MS
        val server = Server(Requests.STATUS to notReceived)
        flush(store(), server)
        assertEquals(0, server.count(com.example.erp.core.OtherApprovals.DECIDE))
        assertEquals("This approval could not be sent in time. Please approve again.", store().told.single().sentence)
        assertTrue(store().waiting.isEmpty())
    }

    /**
     * SD17, SD18 (b137): a kept decision answered `busy` stays (never "Not accepted") and is sent again unchanged under the
     * same request ID; a final refusal still takes it, its line naming the document.
     */
    @Test
    fun sd17_busyKeepsAKeptDecisionAndAFinalRefusalStillTakesIt() {
        val box = store()
        val args = decideArgs + mapOf("doctype" to "Leave Application")
        assertTrue(box.keepDecision(com.example.erp.core.OtherApprovals.DECIDE, args, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
        val busy = Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"), frappe = true)
        val server = Server(Requests.STATUS to notReceived, com.example.erp.core.OtherApprovals.DECIDE to busy)
        flush(box, server)
        assertTrue("sent again in the run", server.count(com.example.erp.core.OtherApprovals.DECIDE) >= 2)
        assertEquals("still kept", ID, box.waiting.single().id)
        assertEquals("with its signature", "eyJ1Ijoi.MEUCIQ", box.decisionHeader(ID))
        assertTrue("nothing told: ${box.told}", box.told.isEmpty())
        assertTrue("every send the same request", server.calls.filter { it.first == com.example.erp.core.OtherApprovals.DECIDE }.all { it.second == args })
        val decided = Reply.Answer(409, "Decided already.", mapOf("code" to "decided"), frappe = true)
        flush(box, Server(Requests.STATUS to notReceived, com.example.erp.core.OtherApprovals.DECIDE to decided))
        assertTrue(box.waiting.isEmpty())
        assertEquals("Not accepted: Leave Application PE-1 was already decided by someone else.", box.told.single().sentence)
    }

    private val cancelArgs = mapOf("name" to "FAE-1", "what" to "not_there", "cause" to "Technical", "reason" to "Wrong worker marked", "revision" to "3", "request_id" to ID)

    private fun keepCancel() = assertTrue(store().keepDecision(ApprovedDays.CANCEL, cancelArgs, ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))

    /** P24 (CD9): a kept cancel is called what it is, everywhere the outbox names it, and never asks HR to approve. */
    @Test
    fun p24_aKeptCancelIsNamedAndSentAsACancel() {
        keepCancel()
        val kept = store().waiting.single()
        assertEquals("Waiting to send: Cancel a day.", com.example.erp.core.Outbox.waitingWords(kept, java.time.ZoneOffset.UTC, java.time.LocalDateTime.of(2026, 12, 21, 9, 0)).substringBefore(" Send by"))
        val server = Server(Requests.STATUS to notReceived, ApprovedDays.CANCEL to Reply.Answer(200, fields = mapOf("name" to "FAE-1", "state" to "Cancelled")))
        flush(store(), server)
        assertEquals(1, server.count(ApprovedDays.CANCEL))
        assertTrue(store().told.single().sentence, store().told.single().sentence.startsWith("Sent: Cancel a day, made at "))
    }

    @Test
    fun p24_aKeptCancelPastItsHoursSaysToLookAndCancelAgain() {
        keepCancel()
        wall += com.example.erp.core.SignedDecision.RESEND_MS
        val server = Server(Requests.STATUS to notReceived)
        flush(store(), server)
        assertEquals(0, server.count(ApprovedDays.CANCEL))
        endedAs(ApprovedDays.LATE)
    }

    @Test
    fun p24_aKeptCancelTheServerNoLongerTakesHasItsOwnWords() {
        val ends = listOf("signature_expired" to ApprovedDays.LATE, "decision_too_old" to ApprovedDays.LATE, "stale_decision" to ApprovedDays.LATE,
            com.example.erp.core.SignedDecision.USED_LOST_CODE to ApprovedDays.LOST)
        for ((code, words) in ends) {
            keepCancel()
            flush(store(), Server(Requests.STATUS to notReceived, ApprovedDays.CANCEL to Reply.Answer(409, "This approval is too old.", mapOf("code" to code))))
            endedAs(words)
            store().forget()
        }
    }

    private fun endedAs(words: String) {
        val told = store().told.single().sentence
        assertTrue(told, told.startsWith("Cancel a day, made at ") && told.endsWith(words))
        assertFalse(told, told.contains("approve again", ignoreCase = true) || told.contains("This approval"))
        assertTrue(store().waiting.isEmpty())
    }

    /** S10: a zone call keeps no request ID on the server, so it is never kept to send again; nor is anything but a decision. */
    /** S10: at the lock (dropMemory) and at a wipe or another person (forgetMemory) no unlocked signature stays in memory. */
    @Test
    fun sd5_theLockAndTheWipeForgetTheDecisionsInMemory() {
        fun armed() = DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA")), "Approve PE-1")
        armed()
        assertEquals("Approve PE-1", DECISIONS.armedFor())
        OutboxStore.dropMemory()
        assertNull("the lock", DECISIONS.armedFor())
        armed()
        store().forgetMemory()
        assertNull("the wipe", DECISIONS.armedFor())
    }

    /** P311 (SD14, SD15): a kept decision lives as long as its kind's hours in the start answer; with 0, or no table, it is not kept. */
    @Test
    fun sd14_theResendWindowIsTheKindsHoursFromTheStartAnswer() {
        val decide = com.example.erp.core.OtherApprovals.DECIDE
        try {
            SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
                "hours" to mapOf("purchases" to 4, "payments" to 0, "other" to 24), "methods" to mapOf(decide to "by_document"),
                "documents" to mapOf("Purchase Order" to "purchases", "Payment Entry" to "payments"), "by_document" to "by_document",
            ))
            assertTrue(store().keepDecision(decide, decideArgs + ("doctype" to "Purchase Order"), ID, "eyJ1Ijoi.MEUCIQ", madeAt = wall))
            assertEquals(4 * 3_600_000L, store().waiting.single().limitMs)
            assertFalse("payments: only with signal", store().keepDecision(decide, decideArgs + ("doctype" to "Payment Entry") + ("request_id" to "req-2"), "req-2", "eyJ1Ijoi.MEUCIQ", madeAt = wall))
            assertFalse("a document of no kind: the fewest hours", store().keepDecision(decide, decideArgs + ("doctype" to "Sales Order") + ("request_id" to "req-3"), "req-3", "eyJ1Ijoi.MEUCIQ", madeAt = wall))
            SettingsInUse.windows = com.example.erp.core.DecisionWindows.NONE
            assertFalse("no table read: nothing kept", store().keepDecision(decide, decideArgs + ("doctype" to "Purchase Order") + ("request_id" to "req-4"), "req-4", "eyJ1Ijoi.MEUCIQ", madeAt = wall))
            assertEquals(1, store().waiting.size)
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
    }

    /** SD12 (cleanup 3.64 a): after a restart the store closes it only once a start answer of this boot gave the offset. */
    @Test
    fun sd12_afterARestartTheStoreWaitsForAnOffsetOfThisBoot() {
        val box = store()
        box.keepClock(0)
        val after = com.example.erp.core.SignedDecision.USED_LOST_AFTER_MS
        assertTrue(box.keepDecision(com.example.erp.core.OtherApprovals.DECIDE, decideArgs, ID, "eyJ1Ijoi.MEUCIQ", mark = com.example.erp.core.ClockMark(T0 - after, 1_000, 3)))
        box.phoneClock = { com.example.erp.core.ClockMark(T0, 5_000, 4) } // restarted: another boot count
        assertFalse("the offset is from before the restart", box.usedLost(ID))
        box.keepClock(0)
        assertTrue("a start answer of this boot", box.usedLost(ID))
    }

    @Test
    fun sd6_onlyADecisionTheServerDoesOnceIsKept() {
        assertFalse(store().keepDecision(com.example.erp.core.Zones.DECIDE, decideArgs, ID, "eyJ1Ijoi.MEUCIQ"))
        assertFalse(store().keepDecision(Attendance.CHECK_IN, decideArgs, ID, "eyJ1Ijoi.MEUCIQ"))
        me = null
        assertFalse("nobody signed in", store().keepDecision(com.example.erp.core.OtherApprovals.DECIDE, decideArgs, ID, "eyJ1Ijoi.MEUCIQ"))
        me = "a@example.com"
        assertTrue(store().waiting.isEmpty())
    }

    companion object {
        /** Robolectric gives every test a new application: the one store is made again from it, as in a new process. */
        fun newStore() {
            OutboxStore::class.java.getDeclaredField("one").apply { isAccessible = true }.set(null, null)
            SettingsInUse.windows = TestWindows.ALL // P311: the tests before it keep every decision 24 hours
        }

        private const val ID = "req-0000000000000001"
        private const val T0 = 1_800_000_000_000L
    }
}
