package com.example.erp.app

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import androidx.core.content.edit
import com.example.erp.core.Approvals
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
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** A1, A2, P321: the background check of "what waits for me" with the send-only token, and its one ring with the count. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class WaitCheckTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val me = "a@example.com"
    private val calls = mutableListOf<String>()
    private var reply: () -> Reply = { listing(1, 2) }
    private var asks: () -> Boolean = { true }

    private fun mark(n: Int) = "%032x".format(n)

    /** `waiting`'s answer under the send-only token (P297): the count and each mark, nothing else. */
    private fun listing(vararg marks: Int) = Reply.Answer(200, fields = mapOf("count" to marks.size.toString(), "items" to marks.joinToString(",", "[", "]") {
        """{"mark":"${mark(it)}"}"""
    }), serverMs = serverAt)

    /** The server's `Date` of the check's answer: 09:30 on the site's clock (UTC+05:30). */
    private var serverAt = java.time.Instant.parse("2026-12-22T04:00:00Z").toEpochMilli()

    /** `seq` as the server makes it (`rules.sequence`): the site's wall clock on 22 December 2026, in microseconds since 1970. */
    private fun siteSeq(time: String) =
        (java.time.Duration.between(java.time.LocalDateTime.of(1970, 1, 1, 0, 0), java.time.LocalDateTime.parse("2026-12-22T$time")).toNanos() / 1000).toString()

    private fun approval(time: String, id: String) = mapOf("v" to "2", "kind" to "approval", "mark" to mark(1), "seq" to siteSeq(time), "alert_id" to id.repeat(24))

    private fun shown(): Map<Int, String?> =
        shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.associate { it.id to it.notification.extras.getString(Notification.EXTRA_TITLE) }

    private fun pending() = app.getSystemService(JobScheduler::class.java).allPendingJobs

    /** The ringing entry of the approvals slot (AlertCenter.ringId) beside the count's entry: P321 rings once. */
    private val ringing = 100 + com.example.erp.core.Slot.DECIDE.id

    private fun rung(words: String) = mapOf(AlertCenter.MISSED_ID to words, ringing to words)

    @Before
    fun setUp() {
        shadowOf(RuntimeEnvironment.getApplication()).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        AlertCenter.prepare(app)
        SendSafe.chip = PlayedChip()
        SendJob.lockKey = { true }
        SendJob.connect = { _, go -> asks = go; Transport { method, _, _ -> calls += method; reply() } }
        WaitCheck.person = { me }
        WaitCheck.hidden = { false }
        WaitCheck.zone = { java.time.ZoneId.of("Asia/Kolkata") }
        WaitCheck.expected = { serverAt }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        Session.lock()
        AlertCenter.clear(app)
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, System.currentTimeMillis())))
    }

    @After
    fun tearDown() {
        SendSafe.wipe(app)
        AlertCenter.clear(app)
        signOutAsked(false)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() }
    }

    /** The mark of a tap on "Sign out" ([Account.signOutDue]). */
    private fun signOutAsked(due: Boolean) = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit(commit = true) { putBoolean(Account.SIGN_OUT_DUE, due) }

    @Test
    fun p331_onceASignOutIsAskedForTheCheckNeitherAsksNorRings() {
        signOutAsked(true)
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
        assertEquals(emptyMap<Int, String?>(), shown())
        // P323: nor while a sign-out's wipe is not finished: its own note, without the mark.
        signOutAsked(false)
        val note = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE)
        note.edit(commit = true) { putBoolean(Account.WIPE_STARTED, true) }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
        assertEquals(emptyMap<Int, String?>(), shown())
        // The same check without either does both.
        note.edit(commit = true) { clear() }
        WaitCheck.runOnce(app)
        assertEquals(rung("2 waiting for you"), shown())
    }

    @Test
    fun p331_aSignOutAskedForDuringTheChecksCallRingsNothing() {
        reply = {
            assertTrue("it may go before the tap", asks())
            signOutAsked(true)
            assertFalse("the connection asks again when its turn comes", asks())
            listing(1, 2)
        }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(listOf(Approvals.WAITING), calls)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** The sign-out ended and the next person signed in while the old check's refusal was on its way. */
    @Test
    fun p331_anOldChecksAnswerLeavesTheNextSignInsTokenAlone() {
        val next = SendToken("N".repeat(43), me, System.currentTimeMillis())
        reply = {
            SendBox.forgetToken(app)
            assertTrue(SendBox.keepToken(app, next))
            Reply.Answer(401, fields = mapOf("code" to "send_token_invalid"))
        }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(next.token, SendBox.token(app)?.token)
    }

    /** The token is matched when the refusal is acted on. */
    @Test
    fun aRefusalIsActedOnOnlyForTheTokenItIsAbout() {
        for ((status, code) in listOf(401 to "send_token_invalid", 403 to "send_only")) {
            assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, System.currentTimeMillis())))
            var changed = false
            reply = {
                val fields = mapOf<String, String?>("code" to code)
                Reply.Answer(status, fields = object : Map<String, String?> by fields {
                    override fun get(key: String): String? {
                        if (key == "code" && !changed) {
                            changed = true
                            SendSafe.wipe(app)
                            assertTrue(SendSafe.ready(app))
                            assertTrue(SendBox.keepToken(app, SendToken("N".repeat(43), "b@example.com", System.currentTimeMillis())))
                            WaitCheck.follow(app, """["waiting"]""")
                        }
                        return fields[key]
                    }
                })
            }
            assertFalse(WaitCheck.runOnce(app))
            assertTrue(code, changed)
            assertEquals(code, "N".repeat(43), SendBox.token(app)?.token)
            assertNotNull(code, app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
        }
    }

    /** The key store does not answer at one of the looks at the token: later; the token and the planned check stay. */
    @Test
    fun aKeyStoreThatDoesNotAnswerIsAskedAgainLater() {
        val chip = SendSafe.chip as PlayedChip
        for (code in listOf("send_token_invalid", "send_only")) for (at in 1..3) {
            WaitCheck.follow(app, """["waiting"]""")
            reply = { Reply.Answer(403, fields = mapOf("code" to code)) }
            var opened = 0
            chip.onUnwrap = { chip.made = ++opened != at }
            try {
                assertTrue("$code, look $at", WaitCheck.runOnce(app))
            } finally {
                chip.onUnwrap = {}
                chip.made = true
            }
            assertEquals("$code: ended at that look", at, opened)
            assertNotNull("$code, look $at", SendBox.token(app))
            assertNotNull("$code, look $at", app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
        }
    }

    @Test
    fun somethingNewWithoutAnAlert_ringsOnceWithTheCountAndOpensInbox() {
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(listOf(Approvals.WAITING), calls)
        assertEquals(rung("2 waiting for you"), shown())
        val all = app.getSystemService(NotificationManager::class.java).activeNotifications
        assertEquals("rings on the approvals' ringing kind", AlertKind.APPROVALS.id, all.single { it.id == ringing }.notification.channelId)
        val entry = all.single { it.id == AlertCenter.MISSED_ID }.notification
        assertEquals(AlertKind.APPROVALS_LIST.id, entry.channelId)
        assertEquals("the tap opens Inbox", com.example.erp.core.Lead.INBOX.name, shadowOf(entry.contentIntent).savedIntent.getStringExtra(AlertCenter.OPEN_PLACE))
    }

    /** P320: the check's ring is for no one thing: "Remind me" on an older page of one thing leaves it ringing. */
    @Test
    fun p320_theChecksRingIsNotStoppedByAnOlderThingsReminder() {
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "mark" to mark(1)))
        WaitCheck.runOnce(app)
        assertEquals("2 waiting for you", shown()[ringing])
        AlertCenter.remindLater(app, com.example.erp.core.Slot.DECIDE, asked = true, item = mark(1))
        assertEquals("2 waiting for you", shown()[ringing])
        assertEquals(setOf(mark(1)), AlertCenter.snoozed(app).keys)
    }

    @Test
    fun countUnchanged_noNotification() {
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(2, calls.size)
        assertEquals(emptyMap<Int, String?>(), shown())
        // One went, one came: something new again.
        reply = { listing(1, 3) }
        WaitCheck.runOnce(app)
        assertEquals(rung("2 waiting for you"), shown())
    }

    @Test
    fun anAlertAlreadyShowing_noSecondOne() {
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "mark" to mark(1)))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "returned", "mark" to mark(2)))
        val before = shown()
        WaitCheck.runOnce(app)
        assertEquals(before, shown())
    }

    @Test
    fun theInboxReadingCountsAsSeen_andTakesTheCountAway() {
        WaitCheck.runOnce(app)
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = listOf(mark(1), mark(2), mark(3)).associateWith { null }))
        // The count goes; the ring's own entry ends by its timeout, as every ring does.
        assertNull(shown()[AlertCenter.MISSED_ID])
        app.getSystemService(NotificationManager::class.java).cancelAll()
        reply = { listing(1, 2, 3) }
        WaitCheck.runOnce(app)
        assertEquals("seen in Inbox already", emptyMap<Int, String?>(), shown())
    }

    @Test
    fun signedOut_noCall() {
        SendSafe.wipe(app) // what every sign-out does
        assertFalse(WaitCheck.runOnce(app))
        WaitCheck.person = { null }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun anotherPersonsToken_noCall() {
        WaitCheck.person = { "b@example.com" }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyList<String>(), calls)
    }

    @Test
    fun lockedOrHidden_noCall() {
        WaitCheck.hidden = { true } // past the offline hours
        assertFalse(WaitCheck.runOnce(app))
        WaitCheck.hidden = { false }
        SendJob.lockKey = { false } // the chip destroyed the lock's key
        assertFalse(WaitCheck.runOnce(app))
        SendJob.lockKey = { null } // the key store did not answer: later
        assertTrue(WaitCheck.runOnce(app))
        SendJob.lockKey = { true }
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { clear() } // no key: nobody
        assertFalse(WaitCheck.runOnce(app))
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit(commit = true) { putString(PhoneLock.WRAPPED, "AAAA") }
        Session.open(ByteArray(32)) // the open app reads Inbox itself
        try {
            assertFalse(WaitCheck.runOnce(app))
        } finally {
            Session.lock()
        }
        assertEquals(emptyList<String>(), calls)
    }

    @Test
    fun busyOrNoAnswer_later_refusedOrDamaged_nothing() {
        reply = { Reply.NoConnection("none") }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(503) }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(429) }
        assertTrue(WaitCheck.runOnce(app))
        reply = { Reply.Answer(403, fields = mapOf("code" to "send_only")) }
        assertFalse(WaitCheck.runOnce(app))
        reply = { Reply.Answer(200, fields = mapOf("items" to "[{\"mark\":\"x\"}]")) }
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(emptyMap<Int, String?>(), shown())
        assertNotNull("the token stays: the send job decides about it", SendBox.token(app))
    }

    @Test
    fun plannedOnlyWhenTheServerLetsTheTokenReadIt() {
        WaitCheck.follow(app, """["self_check_in","request_status"]""")
        assertTrue(pending().isEmpty())
        WaitCheck.now(app)
        assertTrue("not planned: onDeletedMessages calls nothing either", pending().isEmpty())
        WaitCheck.follow(app, """["self_check_in","waiting"]""")
        val job = pending().single()
        assertEquals(WaitCheck.ID, job.id)
        assertTrue(job.isPeriodic && job.isPersisted)
        assertEquals("P321: every 15 minutes", 15 * 60_000L, job.intervalMillis)
        assertEquals(5 * 60_000L, job.flexMillis)
        assertTrue("no person, token or mark in the system's job file", job.extras.isEmpty && job.transientExtras.isEmpty)
        assertTrue(job.requiredNetwork!!.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED))
        WaitCheck.follow(app, """["waiting"]""")
        assertEquals("kept, not planned again", 1, pending().size)
        WaitCheck.follow(app, null)
        assertTrue("a token answer without it: none", pending().isEmpty())
        WaitCheck.follow(app, """["waiting"]""")
        SendSafe.wipe(app)
        assertTrue("a wipe ends it", pending().isEmpty())
    }

    @Test
    fun onDeletedMessages_theCheckRuns() {
        WaitCheck.follow(app, """["waiting"]""")
        Robolectric.setupService(AlertService::class.java).onDeletedMessages()
        assertNotNull("one check once a network is there", app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.NOW_ID))
        assertFalse(WaitCheck.runOnce(app))
        assertEquals(listOf(Approvals.WAITING), calls)
        assertEquals(rung("2 waiting for you"), shown())
    }

    @Test
    fun noTokenAtTheCheck_itEndsItself() {
        WaitCheck.follow(app, """["waiting"]""")
        SendBox.forgetToken(app)
        WaitCheck.follow(app, """["waiting"]""")
        SendSafe.remove(app, SendSafe.TOKEN)
        assertFalse(WaitCheck.runOnce(app))
        assertNull(app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
    }

    /** P321: a Google alert that comes after the check rang for the same thing makes no second sound. */
    @Test
    fun googleAfterTheCheck_noSecondRing() {
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        AlertCenter.receive(app, approval("09:29:00.000000", "a"), once = true)
        assertNull("no ringing entry", shown()[ringing])
        assertNotNull("the entry in the list is kept", shown()[com.example.erp.core.Slot.DECIDE.id])
        // Something the check has not counted still rings.
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "mark" to mark(9), "alert_id" to "b".repeat(24)), once = true)
        assertNotNull(shown()[ringing])
    }

    private val several = mapOf("v" to "2", "kind" to "approve_on_phone", "about" to "approvals", "mark" to mark(800))

    /**
     * P321: the Several alert (P183) names no documents. One whose own alert was lost rings at the first check after it,
     * and no document rings twice from the check, also with the Several alert left shown.
     */
    @Test
    fun aLostApprovalBesideASeveralAlert_ringsOnce() {
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approval", "mark" to mark(1)))
        AlertCenter.receive(app, several)
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.cancelAll()
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        assertEquals("its own alert came: no second ring", emptyMap<Int, String?>(), shown())
        reply = { listing(1, 2) }
        WaitCheck.runOnce(app)
        assertEquals("the second one's alert was lost", rung("2 waiting for you"), shown())
        manager.cancelAll()
        WaitCheck.runOnce(app)
        assertEquals("never twice", emptyMap<Int, String?>(), shown())
    }

    /** P321: Inbox read after a Several alert: what it listed is seen and stays quiet, a lost one that came later rings. */
    @Test
    fun inboxReadAfterASeveralAlert_onlyALaterLostOneRings() {
        AlertCenter.receive(app, several)
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = listOf(mark(1), mark(2)).associateWith { null }))
        app.getSystemService(NotificationManager::class.java).cancelAll()
        WaitCheck.runOnce(app)
        assertEquals("seen in Inbox", emptyMap<Int, String?>(), shown())
        reply = { listing(1, 2, 3) }
        WaitCheck.runOnce(app)
        assertEquals("the first check after it is not quiet for a new one", rung("3 waiting for you"), shown())
    }

    /** P183 and P321: Approve pressed on a computer rings on the phone, also for something the check or Inbox listed. */
    @Test
    fun approveOnPhone_ringsForAListedMark() {
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "approve_on_phone", "about" to "payment", "mark" to mark(1), "alert_id" to "c".repeat(24)), once = true)
        assertEquals(com.example.erp.core.Alerts.FROM_COMPUTER_WORDS, shown()[ringing])
    }

    /** P321: once decided (its removal came), the same document waiting anew rings again; never before. */
    @Test
    fun aRemovalLetsTheSameThingRingAgain() {
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        WaitCheck.runOnce(app)
        assertEquals("same list: no second ring", emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to mark(1)), once = true)
        WaitCheck.runOnce(app)
        assertEquals(rung("2 waiting for you"), shown())
    }

    /** P321: with nothing left in the last list, the count goes with the last removal. */
    @Test
    fun theLastRemovalTakesTheCountAway() {
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        assertNotNull(shown()[AlertCenter.MISSED_ID])
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to mark(1)), once = true)
        assertNull(shown()[AlertCenter.MISSED_ID])
    }

    /** Review of c8c89ccc: an ended token is forgotten (J9), which ends the check; no call 96 times a day. */
    @Test
    fun anEndedToken_isForgottenAndTheCheckEnds() {
        for (ended in listOf(Reply.Answer(401, fields = mapOf("code" to "send_token_invalid")), Reply.Answer(403, fields = mapOf("code" to "phone_only")), Reply.Answer(403, fields = mapOf("code" to "key_suspended")))) {
            assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, System.currentTimeMillis())))
            WaitCheck.follow(app, """["waiting"]""")
            reply = { ended }
            assertFalse(WaitCheck.runOnce(app))
            assertNull("$ended: token forgotten", SendBox.token(app))
            assertTrue("$ended: no check planned", pending().isEmpty())
        }
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** The server took `waiting` off the token's calls: the check stops; the token stays for sending. */
    @Test
    fun sendOnly_theCheckStopsTheTokenStays() {
        WaitCheck.follow(app, """["waiting"]""")
        reply = { Reply.Answer(403, fields = mapOf("code" to "send_only")) }
        assertFalse(WaitCheck.runOnce(app))
        assertNull(app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
        assertNotNull(SendBox.token(app))
    }

    /** Review of c8c89ccc: a list longer than any cap rings once, not at every check. */
    @Test
    fun aLongList_ringsOnceNotEveryCheck() {
        val many = (1..1200).toList().toIntArray()
        reply = { listing(*many) }
        WaitCheck.runOnce(app)
        assertEquals(rung("1200 waiting for you"), shown())
        app.getSystemService(NotificationManager::class.java).cancelAll()
        WaitCheck.runOnce(app)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** Nothing waits any more (its removals lost as well): the count from an earlier check goes. */
    @Test
    fun anEmptyList_takesTheOldCountAway() {
        WaitCheck.runOnce(app)
        reply = { listing() }
        WaitCheck.runOnce(app)
        assertNull(shown()[AlertCenter.MISSED_ID])
    }

    /** The app opened during the call: nothing rings over it, and what Inbox did not read is not lost: the next check rings. */
    @Test
    fun theAppOpenedDuringTheCall_theNextCheckRings() {
        reply = { Session.open(ByteArray(32)); listing(1, 2) }
        try {
            WaitCheck.runOnce(app)
        } finally {
            Session.lock()
        }
        assertEquals(emptyMap<Int, String?>(), shown())
        reply = { listing(1, 2) }
        WaitCheck.runOnce(app)
        assertEquals("Inbox was not read: rings now", rung("2 waiting for you"), shown())
        app.getSystemService(NotificationManager::class.java).cancelAll()
        WaitCheck.runOnce(app)
        assertEquals("once", emptyMap<Int, String?>(), shown())
    }

    /** The app opened during the call and Inbox read a newer list: that reading stands, nothing rings for it later. */
    @Test
    fun inboxReadDuringTheCall_itsReadingStands() {
        reply = {
            Session.open(ByteArray(32))
            AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = listOf(mark(1), mark(2), mark(3)).associateWith { null }))
            listing(1, 2)
        }
        try {
            WaitCheck.runOnce(app)
        } finally {
            Session.lock()
        }
        reply = { listing(1, 2, 3) }
        WaitCheck.runOnce(app)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** The app's alerts are switched off at the check: nothing can ring, and it rings once they are on again. */
    @Test
    fun alertsSwitchedOffAtTheCheck_ringsOnceTheyAreOnAgain() {
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.cancelAll()
        reply = { listing(1, 2) }
        shadowOf(RuntimeEnvironment.getApplication()).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        WaitCheck.runOnce(app)
        shadowOf(RuntimeEnvironment.getApplication()).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        shadowOf(manager).setNotificationsEnabled(false)
        WaitCheck.runOnce(app)
        shadowOf(manager).setNotificationsEnabled(true)
        assertEquals(emptyMap<Int, String?>(), shown())
        WaitCheck.runOnce(app)
        assertEquals(rung("2 waiting for you"), shown())
        manager.cancelAll()
        WaitCheck.runOnce(app)
        assertEquals("once", emptyMap<Int, String?>(), shown())
    }

    /**
     * P321: the document's next step waits for the same person under the same mark while the first step's removal is still
     * on its way (held back by Doze): the new alert rings, its repeat does not, and the late removal changes nothing.
     */
    @Test
    fun theNextStepOfAListedDocument_rings_alsoWithoutTheRemoval() {
        fun approval(seq: Int, id: String) = mapOf("v" to "2", "kind" to "approval", "mark" to mark(1), "seq" to "$seq", "alert_id" to id.repeat(24))
        val manager = app.getSystemService(NotificationManager::class.java)
        reply = { listing(1) }
        AlertCenter.receive(app, approval(1000, "a"), once = true)
        WaitCheck.runOnce(app)
        manager.cancelAll()
        AlertCenter.receive(app, approval(2000, "b"), once = true)
        assertNotNull("the next step rings", shown()[ringing])
        manager.cancelAll()
        AlertCenter.receive(app, approval(2000, "b"), once = true)
        assertEquals("Google's repeat", emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, approval(2000, "c"))
        assertNull("the same record again: quiet", shown()[ringing])
        val before = shown()
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to mark(1), "seq" to "1000"), once = true)
        assertEquals("the late removal changes nothing", before, shown())
        assertTrue(mark(1) in AlertCenter.waitingMarks(app).marks)
        WaitCheck.runOnce(app)
        assertEquals("nor does the check ring again", before, shown())
    }

    /**
     * #473 (owner's review of b069bf63), his four steps: step 1's alert is lost and the check rings for it; step 1 is
     * decided on a computer and its removal is lost too; step 2 of the same document (the same mark) arrives and rings.
     */
    @Test
    fun theNextStepRings_afterTheFirstStepsAlertAndRemovalWereBothLost() {
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        assertEquals(rung("1 waiting for you"), shown())
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.cancelAll()
        AlertCenter.receive(app, approval("09:45:00.000001", "b"), once = true)
        assertEquals("step 2 rings", "Approval waiting", shown()[ringing])
        manager.cancelAll()
        AlertCenter.receive(app, approval("09:45:00.000001", "b"), once = true)
        assertEquals("Google's repeat", emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, approval("09:45:00.000001", "c"), once = true)
        assertNull("the same record again: quiet", shown()[ringing])
    }

    /** A later reading never moves the first one's time: step 2, made between them and pushed late, still rings. */
    @Test
    fun aLaterReadingDoesNotHideTheNextStep() {
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        serverAt += 30 * 60_000 // 10:00 there
        WaitCheck.runOnce(app)
        assertEquals("marks only: the check itself cannot tell", emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, approval("09:45:00.000000", "b"), once = true)
        assertNotNull(shown()[ringing])
    }

    /** Gone from the list and back: a new first time, so what the check rang for stays single and a newer record rings. */
    @Test
    fun aMarkThatComesBack_startsWithANewTime() {
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        reply = { listing() }
        WaitCheck.runOnce(app)
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.cancelAll()
        serverAt += 30 * 60_000 // 10:00 there
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        assertEquals("waits anew: rings", rung("1 waiting for you"), shown())
        manager.cancelAll()
        AlertCenter.receive(app, approval("09:45:00.000000", "b"), once = true)
        assertNull("the one it rang for, late", shown()[ringing])
        AlertCenter.receive(app, approval("10:01:00.000000", "c"), once = true)
        assertNotNull(shown()[ringing])
    }

    /** The same when step 1 was only seen in Inbox: its row's own `waiting_since` counts, so a late alert for it is quiet. */
    @Test
    fun theNextStepRings_afterTheFirstWasOnlySeenInInbox() {
        val seen = com.example.erp.core.Alerts.seqOf(java.time.LocalDateTime.of(2026, 12, 22, 9, 29, 0))
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = mapOf(mark(1) to seen)))
        AlertCenter.receive(app, approval("09:29:00.654321", "a"), once = true)
        assertNull("the one the person saw, late", shown()[ringing])
        AlertCenter.clear(app)
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = emptySet(), listed = mapOf(mark(1) to seen)))
        AlertCenter.receive(app, approval("09:29:01.000000", "b"), once = true)
        assertNotNull("the next step", shown()[ringing])
    }

    /** A record made while the check's call was under way may not be in its answer: it rings. */
    @Test
    fun aRecordMadeDuringTheCall_rings() {
        reply = { listing(1).copy(tookMs = 20_000) }
        WaitCheck.runOnce(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        AlertCenter.receive(app, approval("09:29:50.000000", "b"), once = true)
        assertNotNull(shown()[ringing])
    }

    /** The reading's time is not known (no `Date`, an absurd one, no zone, or another zone since): the alert rings, once. */
    @Test
    fun aReadingWithoutATime_theAlertRingsOnce() {
        val doubts = listOf<Pair<String, () -> Unit>>(
            "no Date" to { reply = { listing(1).copy(serverMs = null) } },
            "an absurd Date" to { reply = { listing(1).copy(serverMs = serverAt + 86_400_000L) } },
            "no zone" to { WaitCheck.zone = { null } },
        )
        for ((why, doubt) in doubts + ("another zone since" to {})) {
            AlertCenter.clear(app)
            reply = { listing(1) }
            WaitCheck.zone = { java.time.ZoneId.of("Asia/Kolkata") }
            doubt()
            WaitCheck.runOnce(app)
            if (why == "another zone since") AlertCenter.forgetTimes(app)
            app.getSystemService(NotificationManager::class.java).cancelAll()
            WaitCheck.runOnce(app)
            assertEquals("$why: the check does not ring again", emptyMap<Int, String?>(), shown())
            AlertCenter.receive(app, approval("09:29:00.000000", "a"), once = true)
            assertNotNull(why, shown()[ringing])
            app.getSystemService(NotificationManager::class.java).cancelAll()
            AlertCenter.receive(app, approval("09:29:00.000000", "c"), once = true)
            assertNull("$why: once", shown()[ringing])
        }
    }

    /** After an update of the app the kept list has marks and no times: the check stays quiet for them, an alert rings once. */
    @Test
    fun aListFromAnEarlierVersion_theAlertRingsOnce() {
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit(commit = true) { putStringSet("listed", setOf(mark(1))) }
        reply = { listing(1) }
        WaitCheck.runOnce(app)
        assertEquals("listed already", emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, approval("09:45:00.000000", "b"), once = true)
        assertNotNull(shown()[ringing])
        app.getSystemService(NotificationManager::class.java).cancelAll()
        AlertCenter.receive(app, approval("09:45:00.000000", "c"), once = true)
        assertNull("once", shown()[ringing])
    }

    /** A removal and a sign-out take the kept time with the mark: nothing is quiet because of it any more. */
    @Test
    fun aRemovalAndASignOut_takeTheKeptTime() {
        val prefs = app.getSharedPreferences("alerts", Context.MODE_PRIVATE)
        val ends = listOf<() -> Unit>(
            { AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to mark(1), "seq" to siteSeq("09:29:00.000000")), once = true) },
            { AlertCenter.clear(app) },
        )
        for (end in ends) {
            AlertCenter.clear(app)
            WaitCheck.runOnce(app)
            assertTrue("a time is kept", prefs.getStringSet("listed", null)!!.all { '=' in it })
            app.getSystemService(NotificationManager::class.java).cancelAll()
            end()
            assertFalse(prefs.getStringSet("listed", null).orEmpty().any { it.startsWith(mark(1)) })
            AlertCenter.receive(app, approval("09:29:30.000000", "a"), once = true)
            assertNotNull("made before the reading, and rings all the same", shown()[ringing])
        }
    }

    /** Recheck of 190015033: a check that ends after a sign-out keeps no list, so the next sign-in still gets its ring. */
    @Test
    fun signedOutDuringTheCall_keepsNoList() {
        reply = { SendBox.forgetToken(app); listing(1, 2) }
        WaitCheck.runOnce(app)
        assertEquals(emptyMap<Int, String?>(), shown())
        assertTrue(SendBox.keepToken(app, SendToken("T".repeat(43), me, System.currentTimeMillis())))
        reply = { listing(1, 2) }
        WaitCheck.runOnce(app)
        assertEquals("not counted as read: rings now", rung("2 waiting for you"), shown())
    }

    /** #473 (owner's review): a gateway without the token's route answers with a redirect to the sign-in; the token stays. */
    @Test
    fun aRedirectOrABare401_keepsTheTokenAndTheCheck() {
        WaitCheck.follow(app, """["waiting"]""")
        for (gateway in listOf(Reply.Answer(302), Reply.Answer(301), Reply.Answer(307), Reply.Answer(401))) {
            reply = { gateway }
            assertFalse(WaitCheck.runOnce(app))
            assertNotNull("$gateway: the token stays", SendBox.token(app))
            assertNotNull("$gateway: the check stays planned", app.getSystemService(JobScheduler::class.java).getPendingJob(WaitCheck.ID))
        }
        assertEquals(emptyMap<Int, String?>(), shown())
        // A real refusal from the ERP still ends it.
        reply = { Reply.Answer(401, fields = mapOf("code" to "send_token_invalid")) }
        WaitCheck.runOnce(app)
        assertNull(SendBox.token(app))
    }
}
