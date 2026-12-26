package com.example.erp.app

import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Attendance
import com.example.erp.core.JobAnswer
import com.example.erp.core.PassEnd
import com.example.erp.core.Pending
import com.example.erp.core.Reply
import com.example.erp.core.SendToken
import com.example.erp.core.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** The background job (BG-1 plan rows S2, J1, J4, J9, J11, J12, J14, K7): one pass with the token, nothing shown. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SendJobTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "a@example.com"
    private val token = "T".repeat(43)
    private val chipBefore = SendSafe.chip
    private val calls = mutableListOf<Triple<String, String, Map<String, String?>>>()
    private var reply: (String) -> Reply = { Reply.Answer(200, fields = mapOf("name" to "ATT-1")) }

    /** The phone's clocks, steady on one boot (Robolectric has no boot count, which J11 treats as a restart). */
    private val steady = com.example.erp.core.ClockMark(System.currentTimeMillis(), 50_000, 3)
    private var phoneClock: (Context) -> com.example.erp.core.ClockMark = SendJob.clock

    private fun item(id: String = "req-0000000000000001", doc: String = "own|SITE-A|2026-12-06") =
        Pending(id, Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"$id\",\"offline\":true}"), "Check in at Site A", doc, "in", me, System.currentTimeMillis() - 60_000, com.example.erp.core.Outbox.ONE_DAY_MS, mark = steady)

    private var windowsBefore = SettingsInUse.windows

    @Before
    fun setUp() {
        // P311 keeps a decision only for a kind with hours from the start answer. Set here, never left to a test that ran
        // earlier in the same test JVM: with P312's parallel forks the classes are split across JVMs.
        windowsBefore = SettingsInUse.windows
        SettingsInUse.windows = TestWindows.ALL
        SendSafe.chip = PlayedChip()
        phoneClock = SendJob.clock
        SendJob.clock = { steady }
        SendJob.lockKey = { true }
        SendJob.connect = { sendToken, _ -> Transport { method, args, _ -> calls += Triple(sendToken, method, args); reply(method) } }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        Session.lock()
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken(token, me, System.currentTimeMillis())))
        assertTrue(SendBox.keepOffset(app, 0))
    }

    @After
    fun tearDown() {
        SettingsInUse.windows = windowsBefore
        SendJob.clock = phoneClock
        // The chip as it was before this test, also when the wipe throws: a played chip left behind changes later classes.
        try {
            SendSafe.wipe(app)
        } finally {
            SendSafe.chip = chipBefore
        }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() }
        signOutAsked(false)
    }

    /** P331: the mark a sign-out sets before its few seconds of sending phone reports. */
    private fun signOutAsked(due: Boolean) = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit(commit = true) { putBoolean(Account.SIGN_OUT_DUE, due) }

    /** A fresh outbox for this test's application (the store is one per process). */
    private fun outbox(): OutboxStore {
        OutboxStore::class.java.getDeclaredField("one").apply { isAccessible = true }.set(null, null)
        return OutboxStore.of(app).also { store -> store.user = { me }; store.phoneClock = { steady } }
    }

    private fun pending() = app.getSystemService(JobScheduler::class.java).allPendingJobs

    @Test
    fun s2_theJobCarriesNoExtrasAndWaitsForAValidatedNetwork() {
        SendJob.plan(app)
        val job = pending().single()
        assertEquals(SendJob.ID, job.id)
        assertTrue("no entry, token or person in the system's job file", job.extras.isEmpty && job.transientExtras.isEmpty)
        assertTrue(job.isPersisted)
        assertNotNull(job.requiredNetwork)
        assertTrue(job.requiredNetwork!!.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED))
        SendJob.plan(app)
        assertEquals("planned again, it replaces the one planned", 1, pending().size)
    }

    @Test
    fun j1_sendsWhileLockedWithTheTokenAndKeepsTheAnswer() {
        assertFalse(Session.isOpen)
        assertTrue(SendBox.keep(app, item()))
        assertEquals(PassEnd.DONE, SendJob.runOnce(app))
        assertEquals(listOf(Triple(token, Attendance.CHECK_IN, item().args)), calls)
        assertTrue("the item goes", SendBox.items(app)!!.items.isEmpty())
        assertEquals(JobAnswer.Kind.ANSWERED, SendBox.answers(app)!!.single().kind)
        assertFalse("nothing opened the app", Session.isOpen)
    }

    @Test
    fun j4_oneRunAtATime() {
        assertTrue(SendBox.keep(app, item()))
        SendBox.sending.set(true)
        try {
            assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
            assertTrue(calls.isEmpty())
        } finally {
            SendBox.sending.set(false)
        }
    }

    @Test
    fun j9_aRefusedTokenIsDeletedAndTheItemsStay() {
        assertTrue(SendBox.keep(app, item()))
        reply = { Reply.Answer(401, "No.", mapOf("code" to "send_token_invalid")) }
        assertEquals(PassEnd.TOKEN_ENDED, SendJob.runOnce(app))
        assertNull(SendBox.token(app))
        assertTrue("B1: every copy goes with the token", SendBox.ids(app)!!.isEmpty())
        calls.clear()
        assertEquals("without a token nothing is sent", PassEnd.DONE, SendJob.runOnce(app))
        assertTrue(calls.isEmpty())
    }

    @Test
    fun j11_aWipeDuringARunStopsTheNextCall() {
        assertTrue(SendBox.keep(app, item()))
        assertTrue(SendBox.keep(app, item("req-0000000000000002", "own|SITE-B|2026-12-06")))
        reply = {
            SendSafe.wipe(app)
            Reply.Answer(200, fields = mapOf("name" to "ATT-1"))
        }
        SendJob.runOnce(app)
        assertEquals("the second is never sent", 1, calls.size)
    }

    /** P331: the person was told that what waits is erased: once the sign-out is asked for, no save and no site entry goes. */
    @Test
    fun p331_nothingGoesOnceASignOutIsAskedFor() {
        assertTrue(SendBox.keep(app, item()))
        assertTrue(com.example.erp.app.fence.FenceWatch.keep(app, com.example.erp.core.FenceTimes.Event("e-1", me, "SITE-A", true, "2026-12-06 08:00:00", 0, null, System.currentTimeMillis())))
        signOutAsked(true)
        assertEquals("not planned again either", PassEnd.DONE, SendJob.runOnce(app))
        assertTrue(calls.isEmpty())
        signOutAsked(false)
        SendJob.runOnce(app)
        assertEquals("both were ready to go", listOf(Attendance.CHECK_IN, com.example.erp.core.FenceTimes.EVENT), calls.map { it.second })
    }

    @Test
    fun p331_aSignOutDuringAPassStopsTheNextCall() {
        assertTrue(SendBox.keep(app, item()))
        assertTrue(SendBox.keep(app, item("req-0000000000000002", "own|SITE-B|2026-12-06")))
        reply = {
            signOutAsked(true)
            Reply.Answer(200, fields = mapOf("name" to "ATT-1"))
        }
        SendJob.runOnce(app)
        assertEquals("the second is not sent", 1, calls.size)
    }

    /**
     * P331 (the review of b33d59e38): the first answer meets a sign-out that is asked for and done in the meantime: its wipe
     * cleared the mark last, and the pass still holds the events and the token in memory. The second entry does not go.
     */
    @Test
    fun p331_aSignOutDoneDuringAPassStopsTheNextSiteEntry() {
        for (id in listOf("e-1", "e-2")) {
            assertTrue(com.example.erp.app.fence.FenceWatch.keep(app, com.example.erp.core.FenceTimes.Event(id, me, "SITE-A", id == "e-1", "2026-12-06 08:00:00", 0, null, System.currentTimeMillis())))
        }
        reply = {
            signOutAsked(true)
            SendSafe.wipe(app)
            signOutAsked(false)
            Reply.Answer(200, fields = mapOf("name" to "ATT-1"))
        }
        SendJob.runOnce(app)
        assertEquals("exactly one call", listOf(com.example.erp.core.FenceTimes.EVENT), calls.map { it.second })
    }

    /** P331 with P333's lanes: the job's own call waited for its turn; the whole sign-out was done meanwhile: it must not leave. */
    @Test
    fun p331_theJobsCallAsksAgainWhenItsTurnComes() {
        assertTrue(SendBox.keep(app, item()))
        val said = mutableListOf<Boolean>()
        SendJob.connect = { _, go ->
            Transport { _, _, _ ->
                said += go()
                signOutAsked(true)
                said += go()
                SendSafe.wipe(app)
                signOutAsked(false)
                said += go()
                Reply.NoConnection("not sent")
            }
        }
        SendJob.runOnce(app)
        assertEquals("before the tap, after it, after its wipe", listOf(true, false, false), said)
    }

    /** Google's wake-up, a crossing of a site's circle and a kept save all plan through [SendJob.plan]. */
    @Test
    fun p331_noJobIsPlannedOnceASignOutIsAskedFor() {
        signOutAsked(true)
        val service = org.robolectric.Robolectric.setupService(AlertService::class.java)
        service.onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("v", "2").addData("kind", "send_wake").build())
        assertTrue(pending().isEmpty())
    }

    @Test
    fun j12_nothingLeftCancelsTheJob() {
        assertTrue(SendBox.keep(app, item()))
        SendJob.plan(app)
        assertEquals(PassEnd.DONE, SendJob.runOnce(app))
        assertTrue(pending().isEmpty())
    }

    @Test
    fun j14_theJobShowsNothingAndTouchesNoLock() {
        assertTrue(SendBox.keep(app, item()))
        reply = { Reply.Answer(417, "No.", mapOf("code" to "already_checked_in")) }
        val misses = PhoneLock(app).misses
        SendJob.runOnce(app)
        assertTrue("no notification", shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.isEmpty())
        assertFalse(Session.isOpen)
        assertEquals(misses, PhoneLock(app).misses)
    }

    @Test
    fun u1_aKeptItemGetsItsSendCopyAndTheNextOpeningTellsTheJobsAnswer() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            assertEquals("its send copy, never its words", "", SendBox.items(app)!!.items.single().what)
            assertEquals(SendJob.ID, pending().single().id)
            Session.lock()
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            Session.open(ByteArray(32) { 7 })
            assertEquals("told only at the next opening", 1, box.waiting.size)
            val silent = Transport { _, _, _ -> Reply.NoConnection("none") }
            box.flush(silent, silent, com.example.erp.core.Tracer(), pause = {})
            assertTrue(box.waiting.isEmpty())
            assertTrue(box.told.single().ok)
            assertTrue("told once", SendBox.answers(app)!!.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun u1_aCopyTheJobSentWithoutAnAnswerIsAskedAboutFirst() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            reply = { Reply.NoConnection("lost") }
            assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
            val asked = mutableListOf<String>()
            val server = Transport { method, _, _ -> asked += method; Reply.NoConnection("none") }
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertEquals(listOf(com.example.erp.core.Requests.STATUS), asked)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** The open app's question met a busy server, then the app was closed: the job planned at the save is still planned, waits as the system does, asks and settles it. */
    private fun theJobTakesOverAfter(status: Int) {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            reply = { Reply.NoConnection("lost", sent = true) }
            assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
            val busy = Transport { _, _, _ -> Reply.Answer(status) }
            box.flush(busy, busy, com.example.erp.core.Tracer(), pause = {})
            assertEquals(item().id, box.waiting.single().id)
            Session.lock()
            val job = pending().single()
            assertEquals(SendJob.ID, job.id)
            assertEquals("never at once: 30 s, then twice as long each time", 30_000L to android.app.job.JobInfo.BACKOFF_POLICY_EXPONENTIAL, job.initialBackoffMillis to job.backoffPolicy)
            calls.clear()
            reply = { Reply.Answer(status) }
            assertEquals("still busy: planned again", PassEnd.AGAIN, SendJob.runOnce(app))
            reply = { Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90")) }
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertEquals("asked, never sent again", List(2) { com.example.erp.core.Requests.STATUS }, calls.map { it.second })
            assertEquals(JobAnswer.Kind.HAD_IT, SendBox.answers(app)!!.single().kind)
        } finally {
            Session.open(ByteArray(32) { 7 })
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun j8_a429InTheOpenAppThenClosedTheJobAsksLater() = theJobTakesOverAfter(429)

    @Test
    fun j8_a503InTheOpenAppThenClosedTheJobAsksLater() = theJobTakesOverAfter(503)

    /**
     * J10: at the end of its day the job stops asking about a check-in nobody answered for; only its copy goes. The open app
     * still holds the check-in, and what became of it is told there.
     */
    @Test
    fun j10_pastItsDayTheJobStopsAndTheOpenAppStillHoldsTheCheckIn() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            reply = { method -> Reply.Answer(if (method == com.example.erp.core.Requests.STATUS) 503 else 502) }
            Session.lock()
            assertEquals("the save met a bad gateway", PassEnd.AGAIN, SendJob.runOnce(app))
            assertEquals("the question met a busy server", PassEnd.AGAIN, SendJob.runOnce(app))
            assertEquals("one call a run", listOf(Attendance.CHECK_IN, com.example.erp.core.Requests.STATUS), calls.map { it.second })
            val day = com.example.erp.core.Outbox.ONE_DAY_MS
            SendJob.clock = { steady.copy(wallMs = steady.wallMs + day, sinceBootMs = steady.sinceBootMs + day) }
            assertEquals("no more tries", PassEnd.DONE, SendJob.runOnce(app))
            assertEquals("nothing asked or sent past the day", 2, calls.size)
            assertTrue(SendBox.ids(app)!!.isEmpty())
            assertTrue("the job is over", pending().isEmpty())
            Session.open(ByteArray(32) { 7 })
            assertEquals("the check-in itself is still kept", item().id, box.waiting.single().id)
            val server = Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90")) }
            box.flush(server, server, com.example.erp.core.Tracer(), now = { steady.wallMs + day }, pause = {})
            assertEquals(com.example.erp.core.Outbox.tooOldWords(item()), box.told.single().sentence)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * I4 (third check of 04e0ff7d): what the job sent without an answer stays "tried" when its copy goes, dropped after
     * a restart or with the token's end: the open app asks `request_status` first, never sends it as new.
     */
    @Test
    fun i4_theJobsTriedMarkOutlivesItsCopy() {
        for (end in listOf("token", "restart")) {
            Session.open(ByteArray(32) { 7 })
            val box = outbox()
            try {
                assertTrue(SendBox.keepToken(app, SendToken(token, me, System.currentTimeMillis())))
                assertTrue(box.keep(item()))
                reply = { Reply.NoConnection("lost", sent = true) }
                Session.lock()
                assertEquals(end, PassEnd.AGAIN, SendJob.runOnce(app))
                if (end == "token") SendBox.forgetToken(app) else SendBox.drop(app, item().id, forGood = false)
                assertTrue(end, SendBox.ids(app)!!.isEmpty())
                Session.open(ByteArray(32) { 7 })
                val asked = mutableListOf<String>()
                val server = Transport { method, _, _ -> asked += method; Reply.NoConnection("none") }
                box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
                assertEquals(end, listOf(com.example.erp.core.Requests.STATUS), asked)
                assertTrue(end, box.waiting.single().tried)
            } finally {
                box.forget()
                Session.lock()
                assertTrue(SendSafe.ready(app))
            }
        }
    }

    /**
     * Fourth check of 04e0ff7d: "cannot know" is never "not tried". A send list that cannot be read: every kept item
     * asks `request_status` first, only the second safe is wiped, the run goes on (never stuck); an adopted tried mark
     * that cannot be written ends the run; answers that cannot be read leave the item tried, so it asks first.
     */
    @Test
    fun i4_cannotKnowIsNeverNotTried() {
        val asked = mutableListOf<String>()
        val server = Transport { method, _, _ -> asked += method; Reply.NoConnection("none") }
        Session.open(ByteArray(32) { 7 })
        var box = outbox()
        try {
            assertTrue(box.keep(item()))
            assertTrue(box.keep(item("req-0000000000000002", "own|SITE-B|2026-12-06")))
            assertTrue(SendSafe.put(app, SendSafe.ITEMS, "not a list"))
            // The phone locks during the first mark: nothing is wiped, nothing sent; the next opening takes the same path.
            (SendSafe.chip as PlayedChip).onUnwrap = { Session.lock() }
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            (SendSafe.chip as PlayedChip).onUnwrap = {}
            assertTrue(asked.isEmpty())
            assertTrue("the unreadable list stays until every mark is saved", SendSafe.has(app, SendSafe.ITEMS))
            Session.open(ByteArray(32) { 7 })
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertEquals("an unreadable send list: asked first, nothing sent blind", listOf(com.example.erp.core.Requests.STATUS), asked)
            assertTrue("every kept item is tried", box.waiting.all { it.tried })
            assertEquals(2, box.waiting.size)
            assertTrue("only the second safe is wiped", app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
            asked.clear()
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertEquals("the next run too: never stuck, never blind", listOf(com.example.erp.core.Requests.STATUS), asked)
            asked.clear()
        } finally {
            box.forget()
        }
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken(token, me, System.currentTimeMillis())))
        box = outbox()
        var mended = 0
        box.senders = mapOf("x.none" to object : OutboxStore.Sender {
            override fun send(item: Pending, writer: Transport) = error("never")
            override fun mend() { mended++ }
        })
        try {
            assertTrue(box.keep(item()))
            Session.lock()
            reply = { Reply.NoConnection("lost", sent = true) }
            assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
            Session.open(ByteArray(32) { 7 })
            (SendSafe.chip as PlayedChip).onUnwrap = { Session.lock() }
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            (SendSafe.chip as PlayedChip).onUnwrap = {}
            assertEquals("a tried mark not written: the run stops there", 0, mended)
            assertTrue(asked.isEmpty())
        } finally {
            (SendSafe.chip as PlayedChip).onUnwrap = {}
            Session.open(ByteArray(32) { 7 })
            box.forget()
        }
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken(token, me, System.currentTimeMillis())))
        box = outbox()
        try {
            assertTrue(box.keep(item()))
            Session.lock()
            reply = { Reply.Answer(200, fields = mapOf("name" to "ATT-1")) }
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertTrue(SendSafe.put(app, SendSafe.ANSWERS, "not answers"))
            Session.open(ByteArray(32) { 7 })
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertEquals("answers unreadable: asked first, never sent as new", listOf(com.example.erp.core.Requests.STATUS), asked)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** SD10 (b95, cleanup 3.61): a kept signed decision never gets a send copy, so the job never sends it. */
    @Test
    fun sd10_aKeptDecisionIsNeverCopied() {
        val windows = SettingsInUse.windows
        SettingsInUse.windows = TestWindows.ALL // P323: set here, not left over from an earlier class's test
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keepDecision(com.example.erp.core.OtherApprovals.DECIDE, mapOf("name" to "PE-1", "action" to "Approve"), "req-0000000000000040", "eyJ1Ijoi.MEUCIQ"))
            val silent = Transport { _, _, _ -> Reply.NoConnection("none") }
            box.flush(silent, silent, com.example.erp.core.Tracer(), pause = {})
            assertEquals(1, box.waiting.size)
            assertTrue("no copy of a decision", SendBox.ids(app)!!.isEmpty())
            Session.lock()
            SendJob.runOnce(app)
            assertTrue(calls.isEmpty())
        } finally {
            Session.open(ByteArray(32) { 7 })
            box.forget()
            Session.lock()
            SettingsInUse.windows = windows
        }
    }

    /** A phone that does not tell its boot count: nothing is copied, the open app sends as before (cleanup 2.83). */
    @Test
    fun boot_anUnknownBootCountCopiesNothing() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            box.phoneClock = { steady.copy(boot = -1) }
            assertTrue(box.keep(item()))
            assertTrue(SendBox.ids(app)!!.isEmpty())
            assertTrue(pending().isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** No duplicate: the job and the open app send one request ID once between them (I4, one run at a time). */
    @Test
    fun noDuplicate_theSameRequestIdGoesOnceBetweenTheJobAndTheOpenApp() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            Session.lock()
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            Session.open(ByteArray(32) { 7 })
            val open = mutableListOf<String>()
            val server = Transport { method, _, _ -> open += method; Reply.Answer(200, fields = mapOf("name" to "ATT-1")) }
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertEquals("sent by the job only", 1, calls.count { it.second == Attendance.CHECK_IN })
            assertTrue("the open app sends nothing again", open.isEmpty())
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertEquals("and the job nothing again", 1, calls.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** B1, B3 (Opus review of 3a36a0bd): copies only while a token is held, and only of what the job may ever send. */
    @Test
    fun b1b3_copiesOnlyWithATokenAndOnlyWhatTheJobMaySend() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            val photo = "data:image/jpeg;base64,AAAA"
            val online = item("req-0000000000000031").copy(online = true)
            val capture = Pending("req-0000000000000032", Attendance.SAVE_CAPTURE, mapOf("photo" to photo, "employee" to "EMP-1"), "Mark W", "team|W", "team|W", me, System.currentTimeMillis(), online = true)
            val other = Pending("req-0000000000000033", com.example.erp.core.Tasks.ADD, mapOf("title" to "Fix", "responsible" to "b@example.com", "late_signed" to "x", "late_signature" to "y"), "New task", "task|new", "add", me, System.currentTimeMillis())
            for (each in listOf(online, capture, other)) box.keep(each)
            assertTrue("never copied: the token can never send them", SendBox.ids(app)!!.isEmpty())
            SendBox.forgetToken(app)
            assertTrue(box.keep(item()))
            assertTrue("no token: no copy", SendBox.ids(app)!!.isEmpty())
            assertTrue(SendBox.keepToken(app, SendToken(token, me, System.currentTimeMillis())))
            SendJob.cancel(app)
            box.flush(Transport { _, _, _ -> Reply.NoConnection("none") }, Transport { _, _, _ -> Reply.NoConnection("none") }, com.example.erp.core.Tracer(), pause = {})
            assertEquals("a token came: what waits is copied at the next run", listOf(item().id), SendBox.ids(app)!!.map { it.first })
            assertEquals("and the job is planned for it", SendJob.ID, pending().single().id)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * R1 (recheck of 04e0ff7d): a copy the job dropped after a refusal for good does not come back at the open app's next
     * offline run; its sealed item stays for the open app.
     */
    @Test
    fun r1_aCopyDroppedForGoodIsNotCopiedAgainByTheNextRun() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            Session.lock()
            reply = { Reply.Answer(403, "Not this.", mapOf("code" to "send_only")) }
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertTrue(SendBox.ids(app)!!.isEmpty())
            Session.open(ByteArray(32) { 7 })
            val silent = Transport { _, _, _ -> Reply.NoConnection("none") }
            box.flush(silent, silent, com.example.erp.core.Tracer(), pause = {})
            assertEquals("the open app keeps it", 1, box.waiting.size)
            assertTrue("no copy again", SendBox.ids(app)!!.isEmpty())
            calls.clear()
            SendJob.runOnce(app)
            assertTrue("never sent again by the job", calls.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** J11: a copy made before a restart goes, not for good: the open app copies it again with its clocks then. */
    @Test
    fun j11_aCopyFromBeforeARestartIsCopiedAgainByTheOpenApp() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            box.phoneClock = { steady.copy(boot = 2) }
            assertTrue(box.keep(item()))
            Session.lock()
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertTrue("not sent", calls.isEmpty())
            assertTrue(SendBox.ids(app)!!.isEmpty())
            box.phoneClock = { steady }
            Session.open(ByteArray(32) { 7 })
            val silent = Transport { _, _, _ -> Reply.NoConnection("none") }
            box.flush(silent, silent, com.example.erp.core.Tracer(), pause = {})
            assertEquals("copied again", listOf(item().id), SendBox.ids(app)!!.map { it.first })
            assertEquals(steady, SendBox.items(app)!!.items.single().mark)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** U1: the job keeps only an answer's code, never the server's words. */
    @Test
    fun u1_aJobAnswerKeepsNoServerSentence() {
        assertTrue(SendBox.keep(app, item()))
        reply = { Reply.Answer(417, "Worker One is already in.", mapOf("code" to "already_checked_in")) }
        SendJob.runOnce(app)
        val kept = SendSafe.get(app, SendSafe.ANSWERS)!!
        assertTrue(kept, "already_checked_in" in kept)
        assertFalse(kept, "Worker One" in kept)
    }

    /** B1: an issue the server refuses leaves no token and no copies. */
    @Test
    fun b1_aRefusedIssueTakesTheCopies() {
        assertTrue("a day-old token: asked again", SendBox.keepToken(app, SendToken(token, me, 1L)))
        assertTrue(SendBox.keep(app, item()))
        SendJob.issue(app, me, Transport { _, _, _ -> Reply.Answer(403, "No.", mapOf("code" to "phone_only")) })
        assertNull(SendBox.token(app))
        assertTrue(SendBox.ids(app)!!.isEmpty())
    }

    /** J0: the open app sends an item itself: its copy goes at once (nothing is left that the job could send again). */
    @Test
    fun j0_aCopyGoesWhenTheOpenAppSettlesItsItem() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            assertEquals(1, SendBox.items(app)!!.items.size)
            val server = Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("name" to "ATT-1")) }
            box.flush(server, server, com.example.erp.core.Tracer(), pause = {})
            assertTrue(box.waiting.isEmpty())
            assertTrue("its copy went", SendBox.items(app)!!.items.isEmpty())
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertTrue("the job sends nothing", calls.isEmpty())
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** J20: a team mark is sent by the job; the open app sends it again under the same ID to read its first answer. */
    @Test
    fun j20_aTeamMarkGoesAndTheOpenAppReadsItsAnswer() {
        val mark = Pending("req-0000000000000020", com.example.erp.core.TeamOffline.SYNC, mapOf("device_id" to "d", "request_id" to "req-0000000000000020", "complete" to "false", "captures" to "[{}]", "attempts" to "[]"), "", "team|W-1", "team|W-1", me, System.currentTimeMillis() - 60_000, 7 * com.example.erp.core.Outbox.ONE_DAY_MS, mark = steady)
        assertTrue(SendBox.keep(app, mark))
        reply = { Reply.Answer(200, fields = mapOf("captures" to "[]")) }
        assertEquals(PassEnd.DONE, SendJob.runOnce(app))
        assertEquals(listOf(com.example.erp.core.TeamOffline.SYNC), calls.map { it.second })
        assertEquals("sent unchanged", mark.args, calls.single().third)
        assertTrue("its copy (with its photos) goes", SendBox.items(app)!!.items.isEmpty())
        assertEquals(JobAnswer.Kind.SENT, SendBox.answers(app)!!.single().kind)
        // Too old: the job drops the copy without sending.
        calls.clear()
        assertTrue(SendBox.keep(app, mark.copy(id = "req-0000000000000021", madeAt = 1L)))
        SendJob.runOnce(app)
        assertTrue(calls.isEmpty())
        assertTrue(SendBox.items(app)!!.items.isEmpty())
    }

    /** K10: `no_access` (and `account_disabled`) erases the outbox, and the second safe with it. */
    @Test
    fun k10_theOutboxErasedTakesTheSecondSafe() {
        Session.open(ByteArray(32) { 7 })
        val box = outbox()
        try {
            assertTrue(box.keep(item()))
            assertEquals(1, box.forget())
            assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
            assertTrue(pending().isEmpty())
        } finally {
            Session.lock()
        }
    }

    /** S7 (BG-S9): Google's content-free `send_wake` plans the job too, also with the app closed. */
    @Test
    fun wake_aSendWakePlansTheJob() {
        assertTrue(pending().isEmpty())
        val service = org.robolectric.Robolectric.setupService(AlertService::class.java)
        service.onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("v", "2").addData("kind", "send_wake").build())
        assertEquals(SendJob.ID, pending().single().id)
        assertTrue("shows nothing", shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.isEmpty())
    }

    /** b58: a busy hold the server asked for: the job sends nothing and comes back later. */
    @Test
    fun busy_aBusyHoldWaits() {
        assertTrue(SendBox.keep(app, item()))
        APP_HOLDS.note("x.y", 503, "120", System.currentTimeMillis())
        try {
            assertEquals(PassEnd.AGAIN, SendJob.runOnce(app))
            assertTrue(calls.isEmpty())
        } finally {
            APP_HOLDS.clearBusy()
            APP_HOLDS.release("x.y")
        }
    }

    @Test
    fun n1_theOpenAppAsksForTheTokenOnceADay() {
        SendBox.forgetToken(app)
        val asked = mutableListOf<String>()
        val server = Transport { method, _, _ ->
            asked += method
            Reply.Answer(200, fields = mapOf("token" to "N".repeat(43), "header" to com.example.erp.core.BackgroundSend.HEADER, "expires_at" to "2026-12-20 10:00:00"))
        }
        SendJob.issue(app, me, server, now = { 1_000L })
        assertEquals(listOf(com.example.erp.core.BackgroundSend.ISSUE), asked)
        assertEquals("N".repeat(43), SendBox.token(app)!!.token)
        SendJob.issue(app, me, server, now = { 2_000L })
        assertEquals("not again the same day", 1, asked.size)
        SendJob.issue(app, "b@example.com", server, now = { 3_000L })
        assertEquals("another person: asked again", 2, asked.size)
    }

    @Test
    fun k7_aDestroyedLockKeyStopsTheJobAndEmptiesTheSecondSafe() {
        assertTrue(SendBox.keep(app, item()))
        SendJob.lockKey = { false }
        assertEquals(PassEnd.DONE, SendJob.runOnce(app))
        assertTrue(calls.isEmpty())
        assertTrue(app.getSharedPreferences(SendSafe.FILE, Context.MODE_PRIVATE).all.isEmpty())
        SendSafe.chip = PlayedChip()
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken(token, me, 1L)))
        assertTrue(SendBox.keep(app, item()))
        SendJob.lockKey = { null }
        assertEquals("a key store that does not answer decides nothing", PassEnd.AGAIN, SendJob.runOnce(app))
        assertTrue(calls.isEmpty())
        assertEquals(1, SendBox.items(app)!!.items.size)
    }

    /** P323 (Opus re-review of a508a5c75, 2): nothing is sent for a person whose wipe is not finished. */
    @Test
    fun p323_nothingIsSentWhileAWipeIsUnfinished() {
        assertTrue(SendBox.keep(app, item()))
        val note = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE)
        note.edit(commit = true) { putBoolean(Account.WIPE_STARTED, true) }
        try {
            assertEquals(PassEnd.DONE, SendJob.runOnce(app))
            assertTrue("nothing sent", calls.isEmpty())
        } finally {
            note.edit(commit = true) { clear() }
        }
    }

    /** P336 R3: what the job sent leaves one row, how long it waited since the tap; the open app adds none when it tells it. */
    @Test
    fun p336_aWaitTheJobEndedIsRecordedOnce() {
        SendJob.clock = { com.example.erp.core.ClockMark(steady.wallMs - 45_000, 5_000, 3) } // the recording begins before the tap
        SpeedCatcher(app).use { speed ->
            val id = java.util.UUID.randomUUID().toString()
            Session.open(ByteArray(32) { 7 })
            val box = outbox()
            try {
                // Tapped 40 s before its send copy was made; the job runs 30 s after that.
                assertTrue(box.keep(item(id).copy(madeAt = steady.wallMs - 40_000, args = mapOf("payload" to "{\"note\":\"Ramesh\",\"offline\":true}"))))
                Session.lock()
                SendJob.clock = { steady.copy(sinceBootMs = 80_000) }
                assertEquals(PassEnd.DONE, SendJob.runOnce(app))
                Speed.stopped() // its process ended; what it recorded was written before
                Speed.install(app)
                Session.open(ByteArray(32) { 7 })
                val none = Transport { _, _, _ -> Reply.NoConnection("no signal") }
                box.flush(none, none, com.example.erp.core.Tracer(), pause = {})
                assertTrue("told now", box.waiting.isEmpty())
                val row = speed.rows().single { it["k"] == "wait" }
                assertEquals(listOf(Attendance.CHECK_IN, id, 70_000, "done", 1), listOf("call", "id", "waited", "end", "offline").map(row::get))
                assertFalse("$row", "Ramesh" in "$row" || "Site" in "$row")
            } finally {
                box.forget()
                Session.lock()
            }
        }
    }
}
