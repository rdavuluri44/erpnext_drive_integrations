package com.example.erp.app

import android.Manifest
import android.app.AlarmManager
import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import com.example.erp.core.AlertAction
import com.example.erp.core.Slot
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** What the phone really shows, rings and schedules for a signal: the part between the rules and the person. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AlertCenterTest {
    private val app: Application = RuntimeEnvironment.getApplication()
    private fun approval(mark: String, about: String) = mapOf("v" to "2", "kind" to "approval", "needs" to "decide", "mark" to mark, "about" to about)
    private val payment = approval(STAND_IN_PAYMENT, "payment")
    private val decided = mapOf("v" to "2", "kind" to "remove", "mark" to STAND_IN_PAYMENT)

    /** The alerts in the phone's list, by the phone's number for each. */
    private fun shown(): Map<Int, String?> =
        shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.associate { it.id to it.notification.extras.getString(Notification.EXTRA_TITLE) }

    /** Inbox's reading, begun now, did not list these marks. */
    private fun notListed(vararg marks: String) = AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = marks.toSet()))

    private fun reminders() = shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.size

    private fun key(present: Boolean) {
        app.getSharedPreferences("lock", Context.MODE_PRIVATE).edit().apply { if (present) putString("wrapped", "x") else clear() }.commit()
    }

    @Before
    fun setUp() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        AlertCenter.prepare(app)
        key(true)
        AlertCenter.clear(app)
    }

    @After
    fun tearDown() {
        AlertCenter.inApp = null
        AlertCenter.inAppGone = null
        Session.lock()
        AlertCenter.clear(app)
        key(false)
    }

    /** S7 (BG-S9): `send_wake` runs the sending and shows nothing; `receiver_wake` (no receiver module here) does neither. */
    @Test
    fun theWakeUpsShowNothing_andSendWakeRunsTheSending() {
        var woken = 0
        AlertCenter.sendWake = { woken++ }
        try {
            // A wake-up reaches nothing that shows; BG-1: the service's context only plans the background job (SendJobTest).
            val service = org.robolectric.Robolectric.setupService(AlertService::class.java)
            service.onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("v", "2").addData("kind", "send_wake").build())
            service.onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").addData("v", "2").addData("kind", "receiver_wake").build())
            assertEquals(1, woken)
            assertEquals(emptyMap<Int, String?>(), shown())
        } finally {
            AlertCenter.sendWake = null
        }
    }

    /** S7 (BG-S9, recheck 6): a send already waiting after a wake is kept; more wakes never restart its wait. */
    @Test
    fun wakesInARow_keepTheWaitingSend() {
        val posted = mutableListOf<Pair<Runnable, Long>>()
        var sent = 0
        var delays = 0L
        val wake = WakeSend({ run, ms -> posted += run to ms }, { run -> posted.removeAll { it.first === run } }, { delays += 10_000; delays }) { sent++ }
        wake.ask()
        wake.ask()
        wake.ask()
        assertEquals(listOf(10_000L), posted.map { it.second })
        posted.removeAt(0).first.run()
        assertEquals(1, sent)
        wake.ask()
        assertEquals("after it ran, the next wake waits anew", 1, posted.size)
        wake.cancel()
        assertEquals(0, posted.size)
        wake.ask()
        assertEquals("after a cancel a wake is taken again", 1, posted.size)
    }

    @Test
    fun anApprovalIsAQuietEntryAndARingingOneAndGoesWhenItIsDecided() {
        AlertCenter.receive(app, payment)
        assertEquals(mapOf(1 to "Payment waiting", 101 to "Payment waiting"), shown())
        AlertCenter.receive(app, decided)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun anOldShortMarkFromAnEarlierTestBuildIsNotCountedAndCannotRingForEver() {
        // Before signal shape v 2 a waiting approval was stored by a 16-character fingerprint; no signal can remove it.
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putStringSet("deciding", setOf("0123456789abcdef")).commit()
        AlertCenter.receive(app, payment)
        assertEquals("only the real approval counts", mapOf(1 to "Payment waiting", 101 to "Payment waiting"), shown())
        AlertCenter.receive(app, decided)
        assertEquals("nothing is left waiting", emptyMap<Int, String?>(), shown())
    }

    @Test
    fun aPhoneWithoutItsKeyShowsNothingAndRemindsOfNothing() {
        key(false)
        AlertCenter.receive(app, payment)
        assertEquals(emptyMap<Int, String?>(), shown())
        key(true)
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        key(false)
        AlertCenter.remindDue(app)
        assertEquals(0, reminders())
        assertEquals(mapOf(1 to "Payment waiting"), shown()) // nothing new was rung
    }

    @Test
    fun remindMeStopsTheRingingComesBackAgainAndAgainAndEndsWhenItIsDecided() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        assertEquals("the ringing stops, the quiet entry stays", mapOf(1 to "Payment waiting"), shown())
        assertEquals(1, reminders())
        AlertCenter.remindDue(app)
        assertEquals(mapOf(1 to "Reminder: an approval is still waiting", 101 to "Reminder: an approval is still waiting"), shown())
        assertEquals("the next one is set without another tap", 1, reminders())
        AlertCenter.receive(app, decided)
        assertEquals(0, reminders())
        AlertCenter.remindDue(app)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun aReminderAskedForWithNothingKnownToThePhoneRingsOnceAndNotAgain() {
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        AlertCenter.remindDue(app)
        assertEquals("Reminder: an approval is still waiting", shown()[101])
        assertEquals(0, reminders())
        // Not asked for and nothing waiting: nothing rings.
        AlertCenter.clear(app)
        AlertCenter.remindLater(app, Slot.DECIDE)
        AlertCenter.remindDue(app)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun aRestartSetsARunningReminderAgainAndClearingTakesEverything() {
        AlertCenter.afterRestart(app)
        assertEquals("no reminder was running", 0, reminders())
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.clear() // the phone forgot it
        AlertCenter.afterRestart(app)
        assertEquals(1, reminders())
        AlertCenter.clear(app)
        assertEquals(0, reminders())
        assertEquals(emptyMap<Int, String?>(), shown())
        AlertCenter.afterRestart(app)
        assertEquals(0, reminders())
    }

    @Test
    fun whileTheAppIsOpenAndUnlockedNothingIsPutOverItAndTheAppIsTold() {
        val told = mutableListOf<AlertAction.Show>()
        AlertCenter.inApp = { told += it }
        // Open on the screen but locked: the alert comes as always.
        AlertCenter.receive(app, payment)
        assertEquals(setOf(1, 101), shown().keys)
        assertEquals(0, told.size)
        AlertCenter.clear(app)
        Session.open(ByteArray(32))
        AlertCenter.receive(app, payment)
        assertEquals("only the quiet entry, no ringing one", setOf(1), shown().keys)
        assertEquals(listOf("Payment waiting"), told.map { it.words })
        // A chat message only changes its number: the app is not told, nothing rings.
        AlertCenter.receive(app, mapOf("kind" to "message", "room" to "r"))
        assertEquals(1, told.size)
        assertEquals(setOf(1, 3), shown().keys)
        // Without the phone's permission for alerts the line in the app still comes.
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        assertEquals(2, told.size)
        // P183: every `approve_on_phone` alert tells the app (Inbox then reads its list and `phone_pending` again):
        // one document's, and the one for several, which names no item.
        AlertCenter.receive(app, mapOf("kind" to "approve_on_phone", "v" to "2", "mark" to "7".repeat(32), "about" to "payment", "seq" to "5"))
        AlertCenter.receive(app, mapOf("kind" to "approve_on_phone", "v" to "2", "mark" to "8".repeat(32), "about" to "approvals", "seq" to "6"))
        assertEquals(4, told.size)
        assertEquals(AlertAction.Show(com.example.erp.core.Slot.DECIDE, com.example.erp.core.Alerts.SEVERAL_WORDS, com.example.erp.core.Strength.RING), told[3])
    }

    @Test
    fun onAPhoneInUseTheFullPageOpensOnlyWhereThePersonAllowedItOverOtherApps() {
        // Not allowed: the banner only; the app opens nothing by itself.
        org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(false)
        AlertCenter.receive(app, payment)
        assertNull(shadowOf(app).nextStartedActivity)
        AlertCenter.clear(app)
        org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(true)
        AlertCenter.receive(app, payment)
        val page = shadowOf(app).nextStartedActivity
        assertEquals(RingActivity::class.java.name, page.component?.className)
        assertEquals("Payment waiting", page.getStringExtra(AlertCenter.WORDS))
        // A second new approval right after the first does not throw the page again within the minute.
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        assertNull(shadowOf(app).nextStartedActivity)
        // After the minute: an approval told again, and the server's own reminder, ring the banner and open nothing...
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(61))
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, mapOf("kind" to "reminder", "count" to "2"))
        assertNull(shadowOf(app).nextStartedActivity)
        // ...and one the phone did not know yet opens the page again.
        AlertCenter.receive(app, approval("000000000000000000000000000000e5", "purchase"))
        assertEquals("3 approvals waiting", shadowOf(app).nextStartedActivity.getStringExtra(AlertCenter.WORDS))
        // Never during a call.
        AlertCenter.clear(app)
        app.getSystemService(android.media.AudioManager::class.java).mode = android.media.AudioManager.MODE_IN_CALL
        AlertCenter.receive(app, payment)
        assertNull(shadowOf(app).nextStartedActivity)
        app.getSystemService(android.media.AudioManager::class.java).mode = android.media.AudioManager.MODE_NORMAL
        // Nor over the app itself while it is open and unlocked: there the alert is a line.
        AlertCenter.clear(app)
        AlertCenter.inApp = {}
        Session.open(ByteArray(32))
        AlertCenter.receive(app, payment)
        assertNull(shadowOf(app).nextStartedActivity)
        Session.lock()
        AlertCenter.inApp = null
        // What does not ring opens nothing, allowed or not.
        AlertCenter.receive(app, mapOf("kind" to "message", "room" to "r"))
        AlertCenter.receive(app, mapOf("kind" to "mail"))
        assertNull(shadowOf(app).nextStartedActivity)
        // A phone with little memory has no such setting.
        assertEquals(true, AlertCenter.onTop(app))
        shadowOf(app.getSystemService(android.app.ActivityManager::class.java)).setIsLowRamDevice(true)
        assertNull(AlertCenter.onTop(app))
        AlertCenter.clear(app)
        AlertCenter.receive(app, payment)
        assertNull(shadowOf(app).nextStartedActivity)
        shadowOf(app.getSystemService(android.app.ActivityManager::class.java)).setIsLowRamDevice(false)
        org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(false)
    }

    @Test
    fun onlyThisAppsOwnAlertCanAskForOneThingAndAScreen() {
        val own = AlertCenter.openApp(app, Slot.DECIDE, "payment", InboxJump.Start.REJECT)
        assertEquals(InboxJump("payment", InboxJump.Start.REJECT), AlertCenter.asked(app, own))
        // The same wish from another app: it knows the names of the fields, not this app's word.
        val forged = Intent().putExtra(AlertCenter.OPEN_ITEM, "payment").putExtra(AlertCenter.OPEN_START, "REJECT")
        assertNull(AlertCenter.asked(app, forged))
        assertNull(AlertCenter.asked(app, Intent(forged).putExtra("open-token", "guess")))
        // Reopened from the list of recent apps, Android hands the old wish over again: it is not followed twice.
        assertNull(AlertCenter.asked(app, Intent(own).addFlags(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)))
        // After the alerts were cleared an old alert's wish no longer counts.
        AlertCenter.clear(app)
        assertNull(AlertCenter.asked(app, own))
        assertNull(AlertCenter.asked(app, AlertCenter.openApp(app, Slot.DECIDE)))
    }

    @Test
    fun remindLaterWaitsTheSetHoursAndItsButtonSaysSo() {
        val before = SettingsInUse.now
        try {
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.REMIND_HOURS, 3)!!
            AlertCenter.receive(app, payment)
            val choices = app.getSystemService(NotificationManager::class.java).activeNotifications.flatMap { it.notification.actions.orEmpty().map { a -> a.title.toString() } }
            // A test build waits minutes, and its button says so (walk F8).
            assertEquals(true, "Remind in 3 minutes (test)" in choices)
            assertEquals(false, choices.any { it.startsWith("Remind in 2") })
            val start = System.currentTimeMillis()
            AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
            val waited = shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.single().triggerAtMs - start
            // Test builds wait the set number of minutes instead of hours.
            assertEquals(true, waited in 3 * 60_000L..3 * 60_000L + 2_000L)
        } finally {
            SettingsInUse.now = before
        }
    }

    /** b11: the place and the one thing a shown alert's tap asks for, as the app reads it from the phone's entry. */
    private fun tapOf(id: Int): Pair<String?, InboxJump?> {
        val entry = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.id == id }.notification
        val intent = shadowOf(entry.contentIntent).savedIntent
        return intent.getStringExtra(AlertCenter.OPEN_PLACE) to AlertCenter.asked(app, intent)
    }

    @Test
    fun whatCameBackToMeOpensThatOneInInboxAndWorkIsATasksAlertThatNeverRings() {
        val back = "000000000000000000000000000000c3"
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "returned", "needs" to "decide", "mark" to back, "about" to "attendance"))
        assertEquals(mapOf(2 to "Rejected"), shown())
        assertEquals(com.example.erp.core.Lead.INBOX.name to InboxJump(back, about = com.example.erp.core.About.ATTENDANCE), tapOf(2))
        val task = "000000000000000000000000000000e5"
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "given", "needs" to "work", "sound" to "normal", "mark" to task, "about" to "task"))
        assertEquals(mapOf(2 to "Rejected", 6 to "New task for you"), shown())
        // Its own kind in the phone's settings, with a normal sound; it leads to Tasks.
        val entry = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.id == 6 }.notification
        assertEquals(AlertKind.WORK.id, entry.channelId)
        assertEquals(NotificationManager.IMPORTANCE_DEFAULT, app.getSystemService(NotificationManager::class.java).getNotificationChannel(AlertKind.WORK.id).importance)
        assertEquals(com.example.erp.core.Lead.TASKS.name to null, tapOf(6))
        // The server's removals take each away.
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to task))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to back))
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** P149, row 2.71: mail has a kind that can sound; the sender's `silent` shows it without a sound; the old kind goes. */
    @Test
    fun mailSoundsOnlyWhenTheSenderSaysNormal() {
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(android.app.NotificationChannel(AlertCenter.OLD_MAIL_KIND, "Mail", NotificationManager.IMPORTANCE_LOW))
        AlertCenter.prepare(app)
        assertNull("the old mail kind that could never sound goes", manager.getNotificationChannel(AlertCenter.OLD_MAIL_KIND))
        assertEquals(NotificationManager.IMPORTANCE_DEFAULT, manager.getNotificationChannel(AlertKind.MAIL.id).importance)
        fun entry() = manager.activeNotifications.single { it.id == Slot.MAIL.id }.notification
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "mail", "mark" to "made-up-account-1", "sound" to "normal"))
        assertEquals(AlertKind.MAIL.id, entry().channelId)
        assertEquals("normal: it sounds", Notification.GROUP_ALERT_ALL, entry().groupAlertBehavior)
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "mail", "mark" to "made-up-account-1", "sound" to "silent"))
        assertEquals(mapOf(4 to "2 new mails"), shown())
        assertEquals("silent: no sound", Notification.GROUP_ALERT_SUMMARY, entry().groupAlertBehavior)
    }

    /** Review of e31c8bc9: the person switched the old mail kind off; the new one starts off too. */
    @Test
    fun mailSwitchedOffStaysOffOnTheNewKind() {
        val manager = app.getSystemService(NotificationManager::class.java)
        manager.deleteNotificationChannel(AlertKind.MAIL.id)
        manager.createNotificationChannel(android.app.NotificationChannel(AlertCenter.OLD_MAIL_KIND, "Mail", NotificationManager.IMPORTANCE_NONE))
        AlertCenter.prepare(app)
        assertNull(manager.getNotificationChannel(AlertCenter.OLD_MAIL_KIND))
        assertEquals(NotificationManager.IMPORTANCE_NONE, manager.getNotificationChannel(AlertKind.MAIL.id).importance)
    }

    @Test
    fun whatInboxNoLongerListsGoesAsIfItsRemovalHadCome() {
        val leave = approval(STAND_IN_LEAVE, "leave")
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, leave)
        assertEquals(setOf(STAND_IN_PAYMENT, STAND_IN_LEAVE), AlertCenter.waitingMarks(app).marks)
        assertEquals("2 approvals waiting", shown()[1])
        // Inbox read the list: the payment was decided elsewhere and its removal was lost.
        notListed(STAND_IN_PAYMENT)
        assertEquals(setOf(STAND_IN_LEAVE), AlertCenter.waitingMarks(app).marks)
        assertEquals("Approval waiting", shown()[1])
        notListed(STAND_IN_LEAVE)
        assertEquals(emptyMap<Int, String?>(), shown())
        // Work is not in "what waits for me", so Inbox never takes it away.
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "given", "mark" to "000000000000000000000000000000e5"))
        assertEquals(emptySet<String>(), AlertCenter.waitingMarks(app).marks)
    }

    /** N30 (the owner, 5 Dec): `waiting` holds only `decide` records; a work alert with a decision's mark (N29) stays. */
    @Test
    fun aFullReadingTakesAwayOnlyDecideAlerts_neverAWorkAlertWithTheSameMark() {
        val mark = "000000000000000000000000000000e6"
        AlertCenter.receive(app, approval(mark, "payment"))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "given", "mark" to mark))
        // The reading begins with the decision known; the decision's own removal arrives while it runs.
        val known = AlertCenter.waitingMarks(app)
        assertEquals(setOf(mark), known.marks)
        AlertCenter.receive(app, decided + ("mark" to mark))
        assertEquals(setOf(Slot.WORK.id), shown().keys)
        // The list did not have the mark: only a decide alert could go, and none is left; the work alert stays.
        AlertCenter.noLongerWaiting(app, known)
        assertEquals(setOf(Slot.WORK.id), shown().keys)
        // A decide alert missing from the list still goes.
        AlertCenter.receive(app, payment)
        notListed(STAND_IN_PAYMENT)
        assertEquals(setOf(Slot.WORK.id), shown().keys)
    }

    /** Second review (5 Dec): an alert that arrives again for a known mark during Inbox's reading is newer than the list. */
    @Test
    fun anAlertThatArrivesAgainForAKnownMarkDuringInboxsReadingIsKeptAndStillRingsAndReminds() {
        val leave = approval(STAND_IN_LEAVE, "leave")
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, leave)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        assertEquals(mapOf(1 to "2 approvals waiting"), shown())
        // The reading begins; a new alert for the payment arrives; the reading ends with neither in its list.
        val known = AlertCenter.waitingMarks(app)
        AlertCenter.receive(app, payment)
        assertEquals(mapOf(1 to "2 approvals waiting", 101 to "2 approvals waiting"), shown())
        AlertCenter.noLongerWaiting(app, known)
        // The leave, unchanged since the reading began, goes; the payment's alert is still shown, rings and reminds.
        assertEquals(setOf(STAND_IN_PAYMENT), AlertCenter.waitingMarks(app).marks)
        assertEquals(setOf(1, 101), shown().keys)
        assertEquals(1, reminders())
        AlertCenter.remindDue(app)
        assertEquals(mapOf(1 to "Reminder: an approval is still waiting", 101 to "Reminder: an approval is still waiting"), shown())
        assertEquals(1, reminders())
        // The next reading, begun after that arrival, does take it away when the list does not have it.
        notListed(STAND_IN_PAYMENT)
        assertEquals(emptyMap<Int, String?>(), shown())
        assertEquals(0, reminders())
        // The made-up removal carries the seq kept when the reading began: a newer alert's higher seq outranks it.
        AlertCenter.receive(app, payment + ("seq" to "3000"))
        AlertCenter.noLongerWaiting(app, KnownAlerts(setOf(STAND_IN_PAYMENT), Long.MAX_VALUE, mapOf(STAND_IN_PAYMENT to 2000L)))
        assertEquals(setOf(1, 101), shown().keys)
        AlertCenter.noLongerWaiting(app, KnownAlerts(setOf(STAND_IN_PAYMENT), Long.MAX_VALUE, mapOf(STAND_IN_PAYMENT to 3000L)))
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun signOutsWipeTakesEveryAlertAndWhatTheyRemembered() {
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "returned", "mark" to "000000000000000000000000000000c3"))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "given", "mark" to "000000000000000000000000000000e5"))
        AlertCenter.receive(app, mapOf("kind" to "mail", "count" to "2"))
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        assertEquals(setOf(1, 2, 4, 6), shown().keys)
        // Account.signOut wipes the key through PhoneLock.forget, which clears the alerts.
        PhoneLock(app).forget()
        assertEquals(emptyMap<Int, String?>(), shown())
        assertEquals(0, reminders())
        assertEquals(emptyMap<String, Any?>(), app.getSharedPreferences("alerts", Context.MODE_PRIVATE).all)
        // And a signal that still comes shows nothing: there is no key.
        AlertCenter.receive(app, payment)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** b11: a removal reaches the open app with no words and no sound, so its Inbox number is read again. */
    @Test
    fun aRemovalWhileTheAppIsOpenIsToldQuietlySoTheNumberIsReadAgain() {
        var gone = 0
        val told = mutableListOf<AlertAction.Show>()
        AlertCenter.inApp = { told += it }
        AlertCenter.inAppGone = { gone++ }
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, decided)
        assertEquals("locked: not told", 0, gone)
        Session.open(ByteArray(32))
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        val toldBefore = told.size
        AlertCenter.receive(app, decided) // one of two goes: the count goes down
        assertEquals(1, gone)
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to STAND_IN_LEAVE)) // the last goes
        assertEquals(2, gone)
        assertEquals("no line, no words", toldBefore, told.size)
        // A removal of something the phone had no alert for, work, or Inbox's own reading: not told.
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to STAND_IN_LEAVE))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "given", "mark" to "000000000000000000000000000000e5"))
        AlertCenter.receive(app, mapOf("v" to "2", "kind" to "remove", "mark" to "000000000000000000000000000000e5"))
        AlertCenter.receive(app, payment)
        notListed(STAND_IN_PAYMENT)
        assertEquals(2, gone)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** Second review of b87ff11: a real build keeps no reminder, also one an older build left behind. */
    @Test
    fun aRealBuildDropsAReminderLeftByAnOlderBuildAndSetsNoneItself() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true) // an older (test) build set one
        assertEquals(1, reminders())
        try {
            AlertCenter.offerRemind = false
            // The app starts: it is dropped, with its time.
            AlertCenter.prepare(app)
            assertEquals(0, reminders())
            assertEquals(0L, app.getSharedPreferences("alerts", Context.MODE_PRIVATE).getLong("remind-at", 0L))
            // Its alarm came anyway, or the phone restarted: nothing rings and nothing is set again.
            AlertCenter.stopRing(app, Slot.DECIDE)
            AlertCenter.remindDue(app)
            assertEquals(mapOf(1 to "Payment waiting"), shown())
            AlertCenter.afterRestart(app)
            assertEquals(0, reminders())
            // And asking for one sets none: the ringing only stops.
            AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
            AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
            assertEquals(0, reminders())
            assertEquals(mapOf(1 to "2 approvals waiting"), shown())
        } finally {
            AlertCenter.offerRemind = true
        }
    }

    /** The settings pages are tried in order; a missing or refused page is skipped; none: false. */
    @Test
    fun theFirstSettingsPageThatOpensIsUsedAndNoneSaysSo() {
        val pages = batteryPages(app.packageName)
        assertEquals(listOf(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS, android.provider.Settings.ACTION_SETTINGS), pages.map { it.action })
        assertEquals("package:${app.packageName}", pages[0].dataString)
        val tried = mutableListOf<String?>()
        val opened = AlertCenter.openFirst(pages) { page ->
            tried += page.action
            when (page.action) {
                android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS -> throw android.content.ActivityNotFoundException()
                android.provider.Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS -> throw SecurityException()
                else -> Unit
            }
        }
        assertEquals(true, opened)
        assertEquals(pages.map { it.action }, tried)
        assertEquals(true, AlertCenter.openFirst(pages) {})
        assertEquals(false, AlertCenter.openFirst(pages) { throw android.content.ActivityNotFoundException() })
    }

    /** A place counts only from this app's own alert, like a shortcut (second review of b87ff11). */
    @Test
    fun onlyThisAppsOwnAlertCanAskForAPlace() {
        val own = AlertCenter.openApp(app, Slot.WORK)
        assertEquals(com.example.erp.core.Lead.TASKS, AlertCenter.placeAsked(app, own))
        assertNull(AlertCenter.placeAsked(app, Intent().putExtra(AlertCenter.OPEN_PLACE, "INBOX")))
        assertNull(AlertCenter.placeAsked(app, Intent(own).putExtra("open-token", "guess")))
        assertNull(AlertCenter.placeAsked(app, Intent(own).addFlags(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)))
        assertNull(AlertCenter.placeAsked(app, Intent(own).putExtra(AlertCenter.OPEN_PLACE, "NOWHERE")))
        assertNull(AlertCenter.placeAsked(app, null))
    }

    /** The owner's S5: the shown alert's seq is kept on the phone, so a late removal after a restart is still ignored. */
    @Test
    fun aLateRemovalIsIgnoredAlsoAfterTheAppWasClosedAndSignOutTakesTheSeqs() {
        AlertCenter.receive(app, payment + ("seq" to "2000"))
        assertEquals(setOf("$STAND_IN_PAYMENT=2000"), app.getSharedPreferences("alerts", Context.MODE_PRIVATE).getStringSet("seqs", null))
        AlertCenter.receive(app, decided + ("seq" to "1000"))
        assertEquals("the late removal of the earlier alert is ignored", mapOf(1 to "Payment waiting", 101 to "Payment waiting"), shown())
        AlertCenter.receive(app, decided + ("seq" to "x"))
        assertEquals("a damaged seq removes nothing", setOf(1, 101), shown().keys)
        AlertCenter.receive(app, decided + ("seq" to "2000"))
        assertEquals(emptyMap<Int, String?>(), shown())
        assertEquals(emptySet<String>(), app.getSharedPreferences("alerts", Context.MODE_PRIVATE).getStringSet("seqs", null))
        // A damaged kept entry is no entry: its removal applies.
        AlertCenter.receive(app, payment)
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putStringSet("seqs", setOf("$STAND_IN_PAYMENT=abc")).commit()
        AlertCenter.receive(app, decided + ("seq" to "1"))
        assertEquals(emptyMap<Int, String?>(), shown())
        AlertCenter.receive(app, payment + ("seq" to "5"))
        PhoneLock(app).forget()
        assertEquals(emptyMap<String, Any?>(), app.getSharedPreferences("alerts", Context.MODE_PRIVATE).all)
    }

    /** The Several alert stays when the documents are removed; it goes when Inbox read `phone_pending` empty. */
    @Test
    fun theSeveralAlertStaysAfterTheFirstRemoval_andGoesWhenNothingFromAComputerWaits() {
        val first = "7".repeat(32)
        val several = "8".repeat(32)
        AlertCenter.receive(app, mapOf("kind" to "approve_on_phone", "v" to "2", "mark" to first, "about" to "payment"))
        AlertCenter.receive(app, mapOf("kind" to "approve_on_phone", "v" to "2", "mark" to several, "about" to "approvals"))
        AlertCenter.receive(app, mapOf("kind" to "remove", "mark" to first))
        assertEquals(com.example.erp.core.Alerts.SEVERAL_WORDS, shown()[1])
        // A full reading of what waits does not take it away by itself: its mark is not among the list's marks.
        val known = AlertCenter.waitingMarks(app)
        assertEquals(emptySet<String>(), known.marks)
        assertEquals(several, known.several)
        AlertCenter.noLongerWaiting(app, known)
        assertEquals(com.example.erp.core.Alerts.SEVERAL_WORDS, shown()[1])
        // `phone_pending` read empty: Inbox gives its removal.
        AlertCenter.noLongerWaiting(app, known.copy(marks = setOf(several)))
        assertEquals(false, 1 in shown().keys)
        assertEquals(emptySet<String>(), AlertCenter.waitingMarks(app).marks)
    }

    /** The reminder goes on while only the Several alert is left (nothing counted): its next one is set, never stopped. */
    @Test
    fun theReminderGoesOnWhileOnlyTheSeveralAlertIsLeft_andEndsWhenItGoes() {
        val several = "8".repeat(32)
        AlertCenter.receive(app, mapOf("kind" to "approve_on_phone", "v" to "2", "mark" to several, "about" to "approvals"))
        assertEquals(emptySet<String>(), AlertCenter.waitingMarks(app).marks)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        AlertCenter.remindDue(app)
        assertEquals("Reminder: several approvals are still waiting", shown()[1])
        assertEquals("the next one is set while the Several alert is shown", 1, reminders())
        AlertCenter.remindDue(app)
        assertEquals(1, reminders())
        AlertCenter.receive(app, mapOf("kind" to "remove", "mark" to several))
        assertEquals(0, reminders())
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    /** A Several alert without a usable mark that arrives during Inbox's reading is newer than that reading: it stays. */
    @Test
    fun aSeveralAlertWithoutAMarkThatArrivesDuringAReadingIsKept() {
        val signal = mapOf("kind" to "approve_on_phone", "v" to "2", "about" to "approvals")
        AlertCenter.receive(app, signal)
        val before = AlertCenter.waitingMarks(app)
        val mark = before.several!!
        // It arrives again while the reading is under way; the reading then finds `phone_pending` empty.
        AlertCenter.receive(app, signal)
        AlertCenter.noLongerWaiting(app, before.copy(marks = setOf(mark)))
        assertEquals(com.example.erp.core.Alerts.SEVERAL_WORDS, shown()[1])
        // A reading that began after it takes it away.
        AlertCenter.noLongerWaiting(app, AlertCenter.waitingMarks(app).copy(marks = setOf(mark)))
        assertEquals(false, 1 in shown().keys)
        assertEquals(null, AlertCenter.waitingMarks(app).several)
    }
}
