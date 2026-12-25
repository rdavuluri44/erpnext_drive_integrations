package com.example.erp.app

import android.Manifest
import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.app.job.JobScheduler
import android.content.Context
import com.example.erp.core.OtherApprovals
import com.example.erp.core.SignedDecision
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

/** b137 (core SignedDecision SD19): the waiting-to-send reminder: a count only, again at a network and before the window ends. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DecisionReminderTest {
    private val app: Application = RuntimeEnvironment.getApplication()
    private val id = "req-0000000000000001"
    private val args = mapOf("doctype" to "Payment Entry", "name" to "ACC-PAY-0042", "action" to "Approve", "request_id" to id)
    private val jobs get() = app.getSystemService(JobScheduler::class.java)

    private fun entry(): Notification? =
        shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.firstOrNull { it.id == DecisionReminder.ENTRY_ID }?.notification

    private fun box() = OutboxStore.of(app).also { it.user = { "a@example.com" } }

    @Before
    fun setUp() {
        OutboxStoreTest.newStore()
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().putString("wrapped", "x").commit()
        Session.open(ByteArray(32) { 7 })
        box().forget()
        DecisionReminder.online = { false }
        // It is noon wherever and whenever the test runs: the entry sounds only by day.
        val noon = java.time.ZoneOffset.ofTotalSeconds((43_200 - (System.currentTimeMillis() / 1000) % 86_400).toInt())
        DecisionReminder.zone = { noon }
    }

    @After
    fun tearDown() {
        box().forget()
        DecisionReminder.cancel(app)
        Session.lock()
        DecisionReminder.online = { true }
        DecisionReminder.started.set(0)
        DecisionReminder.now = System::currentTimeMillis
        DecisionReminder.zone = java.time.ZoneId::systemDefault
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().clear().commit()
    }

    @Test
    fun aKeptDecisionLeavesOnePlainEntryWithNoDetails() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        val shown = entry()!!
        val title = shown.extras.getString(Notification.EXTRA_TITLE)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title)
        // Rule 6: no document, name or amount anywhere in the entry.
        val all = listOfNotNull(title, shown.extras.getCharSequence(Notification.EXTRA_TEXT), shown.extras.getCharSequence(Notification.EXTRA_BIG_TEXT), shown.extras.getCharSequence(Notification.EXTRA_SUB_TEXT), shown.tickerText).joinToString(" ")
        for (secret in listOf("ACC-PAY-0042", "Payment", "Approve", id)) assertFalse(secret, all.contains(secret))
        assertNull("no second line", shown.extras.getCharSequence(Notification.EXTRA_TEXT))
        assertEquals(Notification.VISIBILITY_PUBLIC, shown.visibility)
        assertEquals(DecisionReminder.CHANNEL, shown.channelId)
        assertNotNull("a tap opens the app", shown.contentIntent)
        // Again when a network returns, and 2 hours before the window ends.
        assertNotNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    @Test
    fun nothingWaitingLeavesNoEntry() {
        DecisionReminder.left(app)
        assertNull(entry())
        assertNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        // A check-in waiting is sent by the background job: no reminder for it.
        assertFalse(box().keepDecision(com.example.erp.core.Attendance.CHECK_IN, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertNull(entry())
    }

    /**
     * SD20 (P368): a change the server takes only within its first minutes never "waits to send" here, nor "ran out of
     * time": not as the app is left, not from a job, not locked; beside an ordinary decision the count stays 1.
     */
    @Test
    fun aChangeOfTheFirstMinutesIsNeverCountedOrReminded() {
        val block = com.example.erp.core.AdminLists.BLOCK
        val late = "req-0000000000000002"
        fun keepLate() = assertTrue(box().keepDecision(block, mapOf("user" to "w@example.com", "reason" to "x", "request_id" to late), late, "eyJ1Ijoi.MEUCIQ"))
        keepLate()
        assertNull("kept while away: no entry", entry())
        DecisionReminder.left(app)
        assertNull(entry())
        for (job in listOf(DecisionReminder.NETWORK_ID, DecisionReminder.LATE_ID, DecisionReminder.END_ID)) assertNull(jobs.getPendingJob(job))
        Session.lock()
        DecisionReminder.now = { System.currentTimeMillis() + SignedDecision.RESEND_MS + 60_000 }
        DecisionReminder.remind(app)
        assertNull("nor when its time is over", entry())
        DecisionReminder.now = System::currentTimeMillis
        Session.open(ByteArray(32) { 7 })
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
        // Swiped away, then such a change is kept: the entry does not come back for it.
        box().remove(late)
        app.getSystemService(NotificationManager::class.java).cancel(DecisionReminder.ENTRY_ID)
        keepLate()
        assertNull(entry())
    }

    @Test
    fun theJobsBringItBackOnlyWhileTheAppIsClosedAndAWipeTakesIt() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        DecisionReminder.back(app)
        assertNull("back in front: the entry goes", entry())
        DecisionReminder.remind(app)
        assertNull("the app is in front: it sends itself", entry())
        DecisionReminder.left(app)
        Session.lock()
        DecisionReminder.remind(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        // Locked as it leaves: the count kept at the last open leave stands.
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertNotNull(entry())
        // Past the last window: nothing waits to be sent any more, and that is said, silently (M1).
        DecisionReminder.now = { System.currentTimeMillis() + SignedDecision.RESEND_MS + 60_000 }
        DecisionReminder.remind(app)
        assertEquals("1 decision ran out of time. Open the app to see if you must decide again.", title())
        assertFalse(sounds())
        DecisionReminder.now = System::currentTimeMillis
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.left(app)
        assertNotNull(entry())
        SendSafe.wipe(app)
        assertNull("a wipe takes it", entry())
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        assertNull(jobs.getPendingJob(DecisionReminder.END_ID))
        // S1: only the second safe went, the decisions stay: so does their reminder. The outbox erased: it goes.
        DecisionReminder.left(app)
        SendSafe.wipe(app, outboxStays = true)
        assertNotNull(entry())
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        box().forget()
        assertNull(entry())
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    /**
     * P331, P323: from the tap on "Sign out" (the app may be left while the last phone reports go, at most 5 s) to the end of
     * its wipe (one that hangs runs beside the app) the decision may still be kept: neither a job nor leaving the app says
     * that it waits, and an entry already shown goes. Without either note the same three say it.
     */
    @Test
    fun whileASignOutIsAskedForOrUnfinishedNoReminderComesAndTheShownOneGoes() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        val notes = mapOf("tapped" to (Account.FILE to Account.SIGN_OUT_DUE), "wipe due" to (Account.WIPING to Account.WIPE_STARTED))
        val ways = mapOf<String, () -> Unit>(
            "the app is left" to { DecisionReminder.left(app) },
            "a reminder's job" to { DecisionReminder.started.set(0); Session.lock(); DecisionReminder.remind(app, late = true) },
            "the job at a window's end" to { Session.lock(); DecisionReminder.recount(app) },
        )
        val wrong = mutableListOf<String>()
        for ((due, where) in notes) for ((way, run) in ways) {
            val note = app.getSharedPreferences(where.first, Context.MODE_PRIVATE)
            Session.open(ByteArray(32) { 7 })
            DecisionReminder.left(app)
            assertNotNull("$way: shown before", entry())
            run()
            assertEquals("$way, no sign-out", "1 decision is waiting to send. Open the app to send it.", title())
            Session.open(ByteArray(32) { 7 })
            note.edit().putBoolean(where.second, true).commit()
            try {
                run()
                if (entry() != null) wrong += "$due, $way: shown"
                for (job in listOf(DecisionReminder.NETWORK_ID, DecisionReminder.LATE_ID, DecisionReminder.END_ID)) if (jobs.getPendingJob(job) != null) wrong += "$due, $way: job $job"
            } finally {
                note.edit().remove(where.second).commit()
            }
        }
        assertEquals(emptyList<String>(), wrong)
    }

    /** P319 (M1): a window's end changes the entry shown by itself, silently; after the last one it says so, and never vanishes. */
    @Test
    fun aWindowThatEndsLeavesTheCountOnTheEntryShown() = twoWindows {
        DecisionReminder.left(app)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", title())
        assertEquals("at the first one's end", 4L, endInHours())
        Session.lock()
        hoursOn(4.01)
        DecisionReminder.recount(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
        assertFalse(sounds())
        assertEquals("at the second one's end", 20L, endInHours())
        hoursOn(24.01)
        DecisionReminder.recount(app)
        assertEquals("2 decisions ran out of time. Open the app to see if you must decide again.", title())
        assertFalse(sounds())
        assertNull(jobs.getPendingJob(DecisionReminder.END_ID))
        app.getSystemService(NotificationManager::class.java).cancel(DecisionReminder.ENTRY_ID)
        DecisionReminder.recount(app)
        assertNull("swiped away: no new one", entry())
    }

    /** P319 (S2): a decision kept while the app is in front has its reminder planned at once: a crash there never calls `left`. */
    @Test
    fun aDecisionKeptInFrontIsRemindedOfAfterACrash() {
        DecisionReminder.back(app)
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        assertNull("in front: no entry", entry())
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        // Its job runs while the app is still in front and open: planned again.
        jobs.cancel(DecisionReminder.LATE_ID)
        DecisionReminder.remind(app, late = true)
        assertNull(entry())
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        // The app is stopped without `onStop`: a new process, locked.
        DecisionReminder.started.set(0)
        Session.lock()
        DecisionReminder.remind(app, late = true)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
        assertTrue(sounds())
    }

    /** P319 (S3): the clock set back between the two reminders: the second job marks the second window, never the first again. */
    @Test
    fun aClockSetBackBeforeTheSecondReminderMarksTheSecondWindow() = twoWindows {
        DecisionReminder.left(app)
        Session.lock()
        hoursOn(2.1)
        DecisionReminder.remind(app, late = true)
        assertEquals(20L, lateInHours())
        hoursOn(3.0)
        DecisionReminder.remind(app, late = true)
        assertTrue(sounds())
        assertNull("both reminded of", jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    /** P319 (S4): the person leaving waits for a change of the outbox under way: the count is never of a half-made one. Locked, so only the reminder's own lock can make it wait. */
    @Test
    fun leavingWaitsForAChangeOfTheOutbox() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.back(app)
        assertNull(entry())
        Session.lock()
        val leaving = kotlin.concurrent.thread(start = false) { DecisionReminder.left(app) }
        synchronized(box()) {
            leaving.start()
            leaving.join(500)
            assertTrue("it waits", leaving.isAlive)
            assertNull(entry())
        }
        leaving.join(10_000)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
    }

    /**
     * Opus P319: a job that runs soon after leaving, while the session is still open (inside the lock-away minutes),
     * still brings the sounding entry: it is never planned again, so holding it back would lose it.
     */
    @Test
    fun aJobSoonAfterLeavingStillSoundsWhileTheSessionIsOpen() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertTrue("still open", Session.isOpen)
        DecisionReminder.remind(app)
        val late = entry()!!
        assertEquals("1 decision is waiting to send. Open the app to send it.", late.extras.getString(Notification.EXTRA_TITLE))
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
    }

    /** Owner's review of P319: a decision whose own window ended is left out of the count, not only after the last one. */
    @Test
    fun aDecisionWhoseWindowEndedIsNotCounted() {
        val method = OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("purchases" to 4, "other" to 24), "methods" to mapOf(method to "by_document"),
            "documents" to mapOf("Purchase Order" to "purchases", "Leave Application" to "other"), "by_document" to "by_document",
        ))
        try {
            val second = "req-0000000000000002"
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Purchase Order", "name" to "PO-1", "action" to "Approve", "request_id" to id), id, "eyJ1Ijoi.MEUCIQ"))
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Leave Application", "name" to "LA-1", "action" to "Approve", "request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
            DecisionReminder.left(app)
            assertEquals("2 decisions are waiting to send. Open the app to send them.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
            Session.lock()
            // Five hours on: the purchase's 4 hours have ended, the leave's 24 have not.
            DecisionReminder.now = { System.currentTimeMillis() + 5 * 3_600_000L }
            DecisionReminder.remind(app)
            assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
    }

    /** The planned wait of the next window's reminder, in whole hours (null: none planned). */
    private fun lateInHours(): Long? = jobs.getPendingJob(DecisionReminder.LATE_ID)?.let { Math.round(it.minLatencyMillis / 3_600_000.0) }
    private fun endInHours(): Long? = jobs.getPendingJob(DecisionReminder.END_ID)?.let { Math.round(it.minLatencyMillis / 3_600_000.0) }
    private fun title() = entry()?.extras?.getString(Notification.EXTRA_TITLE)
    private fun sounds() = entry()!!.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY

    /** Two decisions kept at noon: a purchase (4 hours, ends at 16:00) and a leave (24 hours, ends at noon tomorrow). */
    private fun twoWindows(then: () -> Unit) {
        val method = OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("purchases" to 4, "other" to 24), "methods" to mapOf(method to "by_document"),
            "documents" to mapOf("Purchase Order" to "purchases", "Leave Application" to "other"), "by_document" to "by_document",
        ))
        try {
            val second = "req-0000000000000002"
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Purchase Order", "name" to "PO-1", "action" to "Approve", "request_id" to id), id, "eyJ1Ijoi.MEUCIQ"))
            assertTrue(box().keepDecision(method, mapOf("doctype" to "Leave Application", "name" to "LA-1", "action" to "Approve", "request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
            then()
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
    }

    private fun hoursOn(hours: Double) {
        val at = System.currentTimeMillis() + (hours * 3_600_000).toLong()
        DecisionReminder.now = { at }
    }

    /** P319 (Opus review): each run plans the next window's reminder, so the second decision never runs out unsaid; each window once. */
    @Test
    fun aSecondWindowGetsItsOwnReminderAndEachOnlyOne() = twoWindows {
        DecisionReminder.left(app)
        assertEquals("2 hours before the first one ends", 2L, lateInHours())
        Session.lock()
        hoursOn(2.1)
        DecisionReminder.remind(app)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", title())
        assertTrue(sounds())
        assertEquals("planned by that run: 2 hours before the second one ends", 20L, lateInHours())
        // The app opened and left again with both still kept: the first window is not reminded of twice.
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertEquals(20L, lateInHours())
        Session.lock()
        hoursOn(22.1)
        DecisionReminder.remind(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
        assertTrue(sounds())
        assertNull("both reminded of", jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    /** P319: at night a job's entry is silent, and a reminder due then is still owed: it comes at 07:00. */
    @Test
    fun atNightNothingSoundsAndTheReminderIsStillOwed() {
        // It is 04:00 by the phone's clock: the first window ends at 08:00, the second at 04:00 tomorrow.
        val noon = (DecisionReminder.zone() as java.time.ZoneOffset).totalSeconds
        DecisionReminder.zone = { java.time.ZoneOffset.ofTotalSeconds(noon + (if (noon > 0) -8 else 16) * 3600) }
        twoWindows {
            DecisionReminder.left(app)
            assertEquals("at 07:00", 3L, lateInHours())
            Session.lock()
            // A network returns at 05:06: the entry is there, silent, and 07:00 still stands.
            hoursOn(1.1)
            DecisionReminder.remind(app)
            assertEquals("2 decisions are waiting to send. Open the app to send them.", title())
            assertFalse("silent at night", sounds())
            assertEquals(2L, lateInHours())
            hoursOn(3.1)
            DecisionReminder.remind(app)
            assertTrue("it sounds by day", sounds())
            assertEquals("the second one's falls at 02:00, so 20:00 the evening before", 13L, lateInHours())
        }
    }

    /** Opus P319 (B1): the answer was still awaited as the person left: the decision kept then gets its entry and its reminder too. */
    @Test
    fun aDecisionKeptAfterThePersonLeftIsRemindedOfToo() {
        DecisionReminder.back(app)
        DecisionReminder.left(app)
        assertNull("nothing waited yet", entry())
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        assertEquals("1 decision is waiting to send. Open the app to send it.", title())
        assertFalse("silent: the person just left", sounds())
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        assertNotNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertFalse("the app is still away", DecisionReminder.inFront)
        // In front nothing is posted: the app sends it itself.
        DecisionReminder.back(app)
        val second = "req-0000000000000002"
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args + ("request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
        assertNull(entry())
    }

    /** Opus P319 (N5): one of two decisions settles while the app is away: the entry shown follows, and one swiped away does not return. */
    @Test
    fun oneSettledWhileAwayChangesTheCountOnTheEntryShown() {
        val second = "req-0000000000000002"
        val third = "req-0000000000000003"
        for (each in listOf(id, second, third)) assertTrue(box().keepDecision(OtherApprovals.DECIDE, args + ("request_id" to each), each, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertEquals("3 decisions are waiting to send. Open the app to send them.", title())
        box().remove(id)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", title())
        assertFalse("silent", sounds())
        app.getSystemService(NotificationManager::class.java).cancel(DecisionReminder.ENTRY_ID)
        box().remove(second)
        assertNull("swiped away: no new one", entry())
        assertNotNull("its reminder still comes", jobs.getPendingJob(DecisionReminder.LATE_ID))
        box().remove(third)
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }

    /** Opus P319 (N3): a window of 2 hours or less is due from the start: its reminder still never comes as the person leaves. */
    @Test
    fun aShortWindowIsNotRemindedOfAsThePersonLeaves() {
        val method = OtherApprovals.DECIDE
        SettingsInUse.windows = com.example.erp.core.DecisionWindows.parse(mapOf(
            "hours" to mapOf("purchases" to 1, "other" to 24), "methods" to mapOf(method to "by_document"), "documents" to mapOf("Purchase Order" to "purchases"), "by_document" to "by_document",
        ))
        try {
            assertTrue(box().keepDecision(method, args + ("doctype" to "Purchase Order"), id, "eyJ1Ijoi.MEUCIQ"))
            DecisionReminder.left(app)
            assertFalse(sounds())
            val wait = jobs.getPendingJob(DecisionReminder.LATE_ID)!!.minLatencyMillis
            assertTrue("15 minutes on: $wait", wait in 14 * 60_000L..15 * 60_000L)
            hoursOn(0.26)
            DecisionReminder.remind(app, late = true)
            assertTrue(sounds())
            assertNull("only once", jobs.getPendingJob(DecisionReminder.LATE_ID))
        } finally {
            SettingsInUse.windows = TestWindows.ALL
        }
    }

    /** Opus P319: the phone taken to another zone after the reminder was planned: it is night there, so silent, and owed at 07:00. */
    @Test
    fun aReminderPlannedByDayIsSilentWhenThePhoneIsNowInAZoneWhereItIsNight() = twoWindows {
        DecisionReminder.left(app)
        Session.lock()
        // 14:06 where it was planned is 03:06 in the new zone; the first window ends at 05:00 there, the second at 01:00.
        val noon = (DecisionReminder.zone() as java.time.ZoneOffset).totalSeconds
        DecisionReminder.zone = { java.time.ZoneOffset.ofTotalSeconds(noon + (if (noon > -7 * 3600) -11 else 13) * 3600) }
        hoursOn(2.1)
        DecisionReminder.remind(app, late = true)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", title())
        assertFalse("silent at night", sounds())
        assertEquals("the second one's, at 20:00 there; the first one ends before 07:00", 17L, lateInHours())
    }

    /** Opus P319: the phone's clock set back after the reminder was planned: the job is that window's one reminder, never a second. */
    @Test
    fun aClockSetBackNeverBringsAWindowsReminderTwice() = twoWindows {
        DecisionReminder.left(app)
        Session.lock()
        // The job runs 2 hours on; the clock, set back 3 hours meanwhile, says 11:00: the window is not due by it.
        hoursOn(-1.0)
        DecisionReminder.remind(app, late = true)
        assertTrue(sounds())
        assertEquals("next is the second window's", 23L, lateInHours())
    }

    /** Opus P319: a job that runs while the app is in front but locked is not lost: its sounding entry comes. */
    @Test
    fun aJobWhileInFrontButLockedStillReminds() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        DecisionReminder.back(app)
        Session.lock()
        DecisionReminder.remind(app)
        val late = entry()!!
        assertEquals("1 decision is waiting to send. Open the app to send it.", late.extras.getString(Notification.EXTRA_TITLE))
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
        // The person leaves without unlocking: the reminder stays.
        DecisionReminder.left(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
    }

    /** Opus P319: an old copy of the app that stops late never takes "in front" from the new one. */
    @Test
    fun anOldCopyStoppingLateKeepsTheNewOneInFront() {
        DecisionReminder.back(app) // the old copy
        DecisionReminder.back(app) // the new copy starts before the old one stops
        DecisionReminder.left(app) // the old copy stops late
        assertTrue(DecisionReminder.inFront)
        DecisionReminder.left(app)
        assertFalse(DecisionReminder.inFront)
        DecisionReminder.left(app)
        assertFalse("never below zero", DecisionReminder.inFront)
        DecisionReminder.back(app)
        assertTrue(DecisionReminder.inFront)
    }

    /** Opus b137: it sounds once at most; leaving the app posts it silently, only the jobs' entry may sound. */
    @Test
    fun itAlertsOnlyOnceAndLeavingIsSilent() {
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        val left = entry()!!
        assertTrue("only once", left.flags and Notification.FLAG_ONLY_ALERT_ONCE != 0)
        assertEquals("silent as the person leaves", Notification.GROUP_ALERT_SUMMARY, left.groupAlertBehavior)
        Session.lock()
        // Opus b137: a job takes the silent entry first (only-alert-once would hush an update of it): with alerts
        // blocked, nothing new is posted and the silent one is gone.
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        DecisionReminder.remind(app)
        assertNull("the silent entry was taken before posting", entry())
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        DecisionReminder.left(app)
        assertEquals(Notification.GROUP_ALERT_SUMMARY, entry()!!.groupAlertBehavior)
        DecisionReminder.remind(app)
        val late = entry()!!
        assertTrue("only once", late.flags and Notification.FLAG_ONLY_ALERT_ONCE != 0)
        assertTrue("the job's entry may sound", late.groupAlertBehavior != Notification.GROUP_ALERT_SUMMARY)
    }

    /** Opus b137: everything sent while the app is open: no entry at the next leave, none from a job, no stale count. */
    @Test
    fun everythingSentLeavesNoReminderAndNoStaleCount() {
        val second = "req-0000000000000002"
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args + ("request_id" to second), second, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertEquals("2 decisions are waiting to send. Open the app to send them.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        DecisionReminder.back(app)
        // One is answered: the count follows (a job while locked says 1, not 2).
        box().remove(id)
        DecisionReminder.started.set(0) // the app is no longer in front (as at onStop, without its silent entry)
        Session.lock()
        DecisionReminder.remind(app)
        assertEquals("1 decision is waiting to send. Open the app to send it.", entry()?.extras?.getString(Notification.EXTRA_TITLE))
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.back(app)
        // The last one is answered: nothing is said any more, by a leave or by a job.
        box().remove(second)
        assertNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
        DecisionReminder.started.set(0)
        Session.lock()
        DecisionReminder.remind(app)
        assertNull(entry())
        DecisionReminder.left(app)
        assertNull(entry())
        Session.open(ByteArray(32) { 7 })
        DecisionReminder.left(app)
        assertNull(entry())
    }

    @Test
    fun withSignalNoNetworkJobIsPlanned() {
        DecisionReminder.online = { true }
        assertTrue(box().keepDecision(OtherApprovals.DECIDE, args, id, "eyJ1Ijoi.MEUCIQ"))
        DecisionReminder.left(app)
        assertNotNull(entry())
        assertNull(jobs.getPendingJob(DecisionReminder.NETWORK_ID))
        assertNotNull(jobs.getPendingJob(DecisionReminder.LATE_ID))
    }
}
