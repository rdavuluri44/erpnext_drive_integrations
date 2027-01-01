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
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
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
        SendSafe.wipe(app)
        key(false)
    }

    /** P382: the phone's own test never takes a real approval's place in the list; its "Stop" stops only the test. */
    @Test
    fun p382_aTestKeepsARealApprovalInTheListAndRinging() {
        AlertCenter.receive(app, mapOf("kind" to "test"))
        AlertCenter.receive(app, payment)
        val both = shown()
        val real = both - setOf(AlertCenter.TEST_ENTRY_ID, AlertCenter.TEST_RING_ID)
        assertEquals("the real one has its own two entries", setOf(Slot.DECIDE.id, 100 + Slot.DECIDE.id), real.keys)
        assertEquals("Test alert. This is how an approval rings.", both[AlertCenter.TEST_RING_ID])
        val ring = shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.single { it.id == AlertCenter.TEST_RING_ID }.notification
        assertEquals("Stop", ring.actions[0].title)
        AlertReceiver().onReceive(app, shadowOf(ring.actions[0].actionIntent).savedIntent)
        assertFalse(AlertCenter.TEST_RING_ID in shown())
        assertEquals("the test left the list, the real one still rings", real, shown())
        // And the real one's own page was not overwritten by the test's.
        val rings = shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.single { it.id == 100 + Slot.DECIDE.id }.notification
        assertFalse(shadowOf(rings.fullScreenIntent).savedIntent.getBooleanExtra(AlertCenter.TEST, false))
    }

    /** P382 (review): the phone has one ringing sound: a test never takes it from a real approval that rings now. */
    @Test
    fun p382_aTestRingsNotWhileARealApprovalRings() {
        AlertCenter.receive(app, payment)
        val real = shown()
        AlertCenter.receive(app, mapOf("kind" to "test"))
        assertEquals("the test's entry only, no ring", real.keys + AlertCenter.TEST_ENTRY_ID, shown().keys)
        assertEquals("the real one stays, in the list and ringing", real, shown() - AlertCenter.TEST_ENTRY_ID)
        // Once the real one stopped ringing, a test rings again.
        AlertCenter.stopRing(app, Slot.DECIDE)
        AlertCenter.receive(app, mapOf("kind" to "test"))
        assertTrue(AlertCenter.TEST_RING_ID in shown())
    }

    /** P382 (review): a test's full page does not use up the minute between two pages: a real approval's still opens. */
    @Test
    fun p382_aTestsPageLeavesTheRealOnesPageDue() {
        org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(true)
        try {
            for (what in listOf(mapOf("kind" to "test") to true, payment to false)) {
                AlertCenter.receive(app, what.first)
                val page = shadowOf(app).nextStartedActivity
                assertEquals(RingActivity::class.java.name, page.component?.className)
                assertEquals(what.second, page.getBooleanExtra(AlertCenter.TEST, false))
            }
        } finally {
            org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(false)
        }
    }

    /** P382 (review): the approval was decided elsewhere: its page goes, the phone's own test's page stays; a lost key closes both. */
    @Test
    fun p382_aDecisionElsewhereLeavesTheTestsPageOpen() {
        fun closes(test: Boolean, slot: Slot?): Boolean {
            val ring = org.robolectric.Robolectric.buildActivity(
                RingActivity::class.java,
                Intent(app, RingActivity::class.java).putExtra(AlertCenter.SLOT, Slot.DECIDE.name).putExtra(AlertCenter.WORDS, "x").putExtra(AlertCenter.TEST, test),
            ).setup()
            RingActivity.close(slot)
            return ring.get().isFinishing.also { ring.pause().stop().destroy() }
        }
        assertFalse(closes(test = true, Slot.DECIDE))
        assertTrue(closes(test = false, Slot.DECIDE))
        assertTrue(closes(test = true, null))
    }

    /** P382: the same on the test's full page: its "Stop" (and Back) leaves a real approval ringing; the real page stops the real one. */
    @Test
    fun p382_theTestsFullPageStopsOnlyTheTest() {
        AlertCenter.receive(app, mapOf("kind" to "test"))
        AlertCenter.receive(app, payment)
        fun page(test: Boolean) = Intent(app, RingActivity::class.java).putExtra(AlertCenter.SLOT, Slot.DECIDE.name).putExtra(AlertCenter.WORDS, "x").putExtra(AlertCenter.TEST, test)
        /** [then]: another alert's page comes while this one is in front. */
        fun back(test: Boolean, then: Boolean? = null) {
            val ring = org.robolectric.Robolectric.buildActivity(RingActivity::class.java, page(test)).setup()
            if (then != null) ring.newIntent(page(then))
            ring.get().onBackPressedDispatcher.onBackPressed()
        }
        val real = setOf(Slot.DECIDE.id, 100 + Slot.DECIDE.id)
        back(test = true)
        assertEquals("only the real approval, in the list and ringing", real, shown().keys)
        // "Open" on the test's page does the same.
        AlertCenter.clear(app)
        AlertCenter.receive(app, mapOf("kind" to "test"))
        AlertCenter.receive(app, payment)
        val opened = org.robolectric.Robolectric.buildActivity(RingActivity::class.java, page(test = true)).setup().get()
        RingActivity::class.java.getDeclaredMethod("open", InboxJump.Start::class.java).apply { isAccessible = true }.invoke(opened, InboxJump.Start.ITEM)
        assertEquals("only the real approval after Open", real, shown().keys)
        back(test = false)
        assertFalse(100 + Slot.DECIDE.id in shown())
        // A test never takes a real approval's page over; a real approval takes the test's.
        for ((first, then) in listOf(false to true, true to false)) {
            AlertCenter.clear(app)
            AlertCenter.receive(app, mapOf("kind" to "test"))
            AlertCenter.receive(app, payment)
            back(first, then)
            assertFalse("$first, $then", 100 + Slot.DECIDE.id in shown())
            assertTrue("$first, $then", AlertCenter.TEST_RING_ID in shown())
        }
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

    /** A4: a push sent twice (a server retry after a lost answer) shows once, by its id or by kind, mark and seq. */
    @Test
    fun aRepeatedPushShowsOnce() {
        val service = org.robolectric.Robolectric.setupService(AlertService::class.java)
        fun push(vararg more: Pair<String, String>) = service.onMessageReceived(
            com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").setData(payment + more.toMap()).build(),
        )
        val manager = app.getSystemService(NotificationManager::class.java)
        push("alert_id" to "ev-1")
        assertEquals("shown at once, from the push alone", "Payment waiting", shown()[Slot.DECIDE.id])
        manager.cancelAll()
        push("alert_id" to "ev-1")
        assertEquals(emptyMap<Int, String?>(), shown())
        push("alert_id" to "ev-2")
        assertEquals("another alert is new", 2, shown().size)
        manager.cancelAll()
        push("seq" to "7")
        manager.cancelAll()
        push("seq" to "7")
        assertEquals("no id yet: kind, mark and seq", emptyMap<Int, String?>(), shown())
        push()
        assertEquals("no id and no seq: never dropped", 2, shown().size)
    }

    /**
     * P396: the app is closed or behind: one quiet entry with fixed words, none of what the signal carries; a tap only opens
     * the app. Open in front: no entry, the app says it itself. The next start answer takes the entry away.
     */
    @Test
    fun p396_theAccessAlertShowsItsWordsOnAClosedAppOnly() {
        pushed(mapOf("v" to "2", "kind" to "access_changed", "alert_id" to "ev-1", "role" to "HR Manager"))
        assertEquals(mapOf(Slot.ACCESS.id to "Your access in the app has changed."), shown())
        val entry = shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.single().notification
        assertEquals(AlertKind.NOTICES.id, entry.channelId)
        assertFalse("HR" in entry.extras.toString())
        val tap = shadowOf(entry.contentIntent).savedIntent
        assertEquals(MainActivity::class.java.name, tap.component?.className)
        assertEquals("no place: the app opens where it opens by itself", null, AlertCenter.placeAsked(app, tap))
        assertEquals(null, AlertCenter.asked(app, tap))
        AlertCenter.accessShown(app)
        assertEquals(emptyMap<Int, String?>(), shown())
        Session.open(ByteArray(32) { 7 })
        val told = mutableListOf<AlertAction.Show>()
        AlertCenter.inApp = { told += it }
        pushed(mapOf("v" to "2", "kind" to "access_changed", "alert_id" to "ev-2"))
        assertEquals(emptyMap<Int, String?>(), shown())
        assertEquals("no line of an arrival: it has no \"Open\"", 0, told.size)
    }

    private fun pushed(data: Map<String, String>) = org.robolectric.Robolectric.setupService(AlertService::class.java)
        .onMessageReceived(com.google.firebase.messaging.RemoteMessage.Builder("x@fcm.googleapis.com").setData(data).build())

    private val message = mapOf("room_id" to "!abc", "event_id" to "$1", "unread" to "1", "prio" to "high")

    /** The names a signed-in person with chat leaves in the safe; their values stay sealed. */
    private fun signedInToChat(erp: Boolean = true, chat: Boolean = true, due: Boolean = false) {
        app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).edit().apply { clear(); if (erp) putString(Account.TOKENS, "x"); if (chat) putString(ChatStore.SESSION, "x") }.commit()
        app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE).edit().putBoolean(Account.SIGN_OUT_DUE, due).commit()
    }

    private fun entry() = shadowOf(app.getSystemService(NotificationManager::class.java)).activeNotifications.single().notification

    /** P73: a chat push is one normal alert with fixed words, also on a locked phone; it never opens the full page. */
    @Test
    fun p73_aChatPushIsOneNormalAlertWithFixedWords() {
        org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(true)
        try {
            signedInToChat()
            val secrets = mapOf("sender_display_name" to "A. Example", "room_name" to "Site A", "content_body" to "Pay 1,50,000.00")
            pushed(message + secrets)
            pushed(message + ("event_id" to "$2"))
            assertEquals(mapOf<Int, String?>(Slot.MESSAGE.id to "New message"), shown())
            val one = entry()
            assertEquals(AlertKind.CHAT.id, one.channelId)
            assertEquals(Notification.VISIBILITY_PUBLIC, one.visibility)
            assertNull("never the full page", one.fullScreenIntent)
            assertNull(shadowOf(app).nextStartedActivity)
            assertNull("no second line", one.extras.getCharSequence(Notification.EXTRA_TEXT))
            assertFalse(one.extras.keySet().any { k -> secrets.values.any { it in one.extras.get(k).toString() } })
            // The tap opens the app at Chat, with this room to look for there once it is unlocked.
            val tap = shadowOf(one.contentIntent).savedIntent
            assertEquals(com.example.erp.core.Lead.CHAT, AlertCenter.placeAsked(app, tap))
            assertEquals("!abc", AlertCenter.asked(app, tap)?.id)
            // Another chat: the same one alert; no single room to open. A busy room makes no sound.
            pushed(message + ("event_id" to "$3") + ("room_id" to "!two") + ("prio" to "normal"))
            assertEquals(mapOf<Int, String?>(Slot.MESSAGE.id to "New messages in 2 chats"), shown())
            assertNull(AlertCenter.asked(app, shadowOf(entry().contentIntent).savedIntent))
            assertEquals("silent", androidx.core.app.NotificationCompat.GROUP_KEY_SILENT, entry().group)
            // Read on another device.
            pushed(mapOf("unread" to "0"))
            assertEquals(emptyMap<Int, String?>(), shown())
        } finally {
            org.robolectric.shadows.ShadowSettings.setCanDrawOverlays(false)
            signedInToChat(erp = false, chat = false)
        }
    }

    /** P73: the same message pushed twice (a sender's retry) shows and sounds once, also after it was swiped away or read. */
    @Test
    fun p73_aRepeatedChatPushShowsOnce() {
        val manager = app.getSystemService(NotificationManager::class.java)
        try {
            signedInToChat()
            pushed(message)
            assertEquals("New message", shown()[Slot.MESSAGE.id])
            manager.cancelAll()
            pushed(message + ("unread" to "2"))
            pushed(mapOf("unread" to "0"))
            pushed(message)
            assertEquals(emptyMap<Int, String?>(), shown())
            pushed(message + ("event_id" to "$2"))
            assertEquals("another message is new", "New message", shown()[Slot.MESSAGE.id])
        } finally {
            signedInToChat(erp = false, chat = false)
        }
    }

    /** C26: nothing for a chat push while signed out (of either), while a sign-out is due, without the key, or in another shape. */
    @Test
    fun c26_aChatPushIsDroppedUnlessSignedInToChat() {
        try {
            for ((why, set) in listOf<Pair<String, () -> Unit>>(
                "signed out" to { signedInToChat(erp = false, chat = false) },
                "signed out of the ERP" to { signedInToChat(erp = false) },
                "not signed in to chat" to { signedInToChat(chat = false) },
                "a sign-out is due" to { signedInToChat(due = true) },
                "a wipe is not finished" to { signedInToChat(); wipeNote(true) },
                "no key" to { signedInToChat(); key(false) },
            )) {
                set()
                pushed(message)
                assertEquals(why, emptyMap<Int, String?>(), shown())
                key(true)
                wipeNote(false)
            }
            signedInToChat()
            pushed(message - "event_id")
            pushed(message + ("content" to "x".repeat(5000)))
            assertEquals("not the chat sender's shape", emptyMap<Int, String?>(), shown())
            // Dropped means not counted either: the next real one is the first.
            pushed(message + ("room_id" to "!two"))
            assertEquals("New message", shown()[Slot.MESSAGE.id])
        } finally {
            wipeNote(false)
            signedInToChat(erp = false, chat = false)
        }
    }

    /** P323: the wipe's own note, as it stands from the wipe's first step to its end. */
    private fun wipeNote(on: Boolean) {
        app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE).edit().putBoolean(Account.WIPE_STARTED, on).commit()
    }

    /** P73: with Chat open on the screen the message is there already; locked, or with the app behind, the alert comes. */
    @Test
    fun p73_noAlertWhileChatIsOnTheScreenAndTheWipeOfChatTakesItAway() {
        try {
            signedInToChat()
            Session.open(ByteArray(32))
            AlertCenter.inApp = {}
            ChatStore.inFront = true
            pushed(message)
            assertEquals(emptyMap<Int, String?>(), shown())
            AlertCenter.inApp = null // the app went behind
            pushed(message)
            assertEquals("New message", shown()[Slot.MESSAGE.id])
            AlertCenter.clear(app)
            AlertCenter.inApp = {}
            Session.lock()
            pushed(message)
            assertEquals("New message", shown()[Slot.MESSAGE.id])
            // Chat ended on this phone: its alert goes, the ERP's stay.
            AlertCenter.receive(app, payment)
            ChatStore.forget(app)
            assertEquals(setOf(Slot.DECIDE.id, 100 + Slot.DECIDE.id), shown().keys)
        } finally {
            ChatStore.inFront = false
            signedInToChat(erp = false, chat = false)
        }
    }

    /** A4 (review of a9aad8e3): a push is remembered only once handled, so one refused (no key) shows when it comes again. */
    @Test
    fun aRefusedPushIsNotARepeat() {
        key(false)
        pushed(payment + ("alert_id" to "ev-9"))
        assertEquals(emptyMap<Int, String?>(), shown())
        key(true)
        pushed(payment + ("alert_id" to "ev-9"))
        assertEquals("Payment waiting", shown()[Slot.DECIDE.id])
    }

    /** The check keeps and shows anything only while the person's send-only token is held (P321: not after a sign-out). */
    private fun holdToken() {
        SendSafe.chip = PlayedChip()
        assertTrue(SendSafe.ready(app))
        assertTrue(SendBox.keepToken(app, com.example.erp.core.SendToken("T".repeat(43), "a@example.com", System.currentTimeMillis())))
    }

    /** A1 (review of a9aad8e3): the last decision's removal takes the background check's count away too. */
    @Test
    fun theLastRemovalTakesTheMissedCountAway() {
        holdToken()
        AlertCenter.checked(app, setOf("%032x".format(77)))
        assertEquals("1 waiting for you", shown()[AlertCenter.MISSED_ID])
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, decided)
        assertEquals(null, shown()[AlertCenter.MISSED_ID])
    }

    /** #473: "Remind" on the backup ring is not dead: the phone holds no alert for what waits, so it rings once more and ends. */
    @Test
    fun remindOnTheBackupRing_ringsOnceMore() {
        holdToken()
        AlertCenter.checked(app, setOf("%032x".format(77)))
        val ring = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.id == 101 }.notification
        val button = ring.actions.single { it.title == AlertCenter.remindShort() }
        AlertReceiver().onReceive(app, shadowOf(button.actionIntent).savedIntent)
        assertEquals("the ringing stops", null, shown()[101])
        assertEquals(1, reminders())
        AlertReceiver().onReceive(app, android.content.Intent(AlertCenter.ACTION_REMIND_DUE))
        assertEquals("Reminder: an approval is still waiting", shown()[101])
        assertEquals("once: the phone cannot learn when it is decided", 0, reminders())
    }

    /** Sign-out (and a lost key) forgets the pushes seen and the last list read. */
    @Test
    fun clearForgetsArrivalsAndTheLastList() {
        holdToken()
        pushed(payment + ("alert_id" to "ev-1"))
        AlertCenter.checked(app, setOf("%032x".format(77)))
        val prefs = app.getSharedPreferences("alerts", Context.MODE_PRIVATE)
        assertTrue(prefs.contains("arrived") && prefs.contains("listed"))
        AlertCenter.clear(app)
        assertFalse(prefs.contains("arrived") || prefs.contains("listed"))
        pushed(payment + ("alert_id" to "ev-1"))
        assertEquals("not a repeat after a sign-out", "Payment waiting", shown()[Slot.DECIDE.id])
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

    /** P323: a sign-out that is not finished: the lock's record may still be there, but nobody is, so nothing shows or rings again. */
    @Test
    fun whileASignOutIsUnfinishedNoAlertAndNoReminderComes() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        assertEquals(1, reminders())
        app.getSystemService(NotificationManager::class.java).cancelAll()
        val note = app.getSharedPreferences(Account.WIPING, Context.MODE_PRIVATE)
        note.edit().putBoolean(Account.WIPE_STARTED, true).commit()
        try {
            AlertCenter.remindDue(app)
            assertEquals(0, reminders())
            AlertCenter.receive(app, approval("b".repeat(STAND_IN_PAYMENT.length), "payment"))
            assertEquals(emptyMap<Int, String?>(), shown())
        } finally {
            note.edit().clear().commit()
        }
    }

    /** P331 with P323 (Opus review of 9cd367587): between the tap on "Sign out" and the wipe nothing shows or rings either. */
    @Test
    fun onceASignOutIsAskedForNoAlertComes() {
        val account = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        account.edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
        try {
            AlertCenter.receive(app, payment)
            assertEquals(emptyMap<Int, String?>(), shown())
        } finally {
            account.edit().remove(Account.SIGN_OUT_DUE).commit()
        }
        AlertCenter.receive(app, payment)
        assertEquals("without the mark it comes", 2, shown().size)
    }

    /** P331 with P323: a reminder that comes due in those seconds rings nothing either, and none is set again. */
    @Test
    fun onceASignOutIsAskedForNoReminderRings() {
        val account = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        account.edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
        try {
            AlertCenter.remindDue(app)
            assertEquals("nothing new was rung", mapOf(1 to "Payment waiting"), shown())
            assertEquals(0, reminders())
        } finally {
            account.edit().remove(Account.SIGN_OUT_DUE).commit()
        }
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
        assertEquals("b132 (review): the second reminder was the last for the same waiting things", 0, reminders())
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

    // b129: "Remind me later" for one thing on its own.

    private fun alarms(action: String) = shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.filter { shadowOf(it.operation).savedIntent.action == action }

    /** The marks of the things reminded of on their own, as their alarms carry them. */
    private fun snoozeAlarms() = alarms(AlertCenter.ACTION_SNOOZE_DUE).map { shadowOf(it.operation).savedIntent.data?.schemeSpecificPart }.toSet()

    @Test
    fun b129_oneThingThatRangIsRemindedOfOnItsOwnItsReminderOpensItAndEndsWhenDecided() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT, about = com.example.erp.core.About.PAYMENT)
        assertEquals("the ringing stops, the quiet entry stays", mapOf(1 to "Payment waiting"), shown())
        assertEquals("no list reminder", 0, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        assertEquals(setOf(STAND_IN_PAYMENT), snoozeAlarms())
        assertEquals(setOf(STAND_IN_PAYMENT), AlertCenter.snoozed(app).keys)
        // Its time comes (the alarm reaches the receiver): it rings for that thing, and a tap opens that thing.
        val due = shadowOf(alarms(AlertCenter.ACTION_SNOOZE_DUE).single().operation).savedIntent
        AlertReceiver().onReceive(app, due)
        assertEquals("Reminder: an approval is still waiting", shown()[101])
        assertEquals(STAND_IN_PAYMENT, tapOf(1).second?.id)
        assertEquals(com.example.erp.core.About.PAYMENT, tapOf(1).second?.about)
        assertEquals("set again while it waits", setOf(STAND_IN_PAYMENT), snoozeAlarms())
        // Decided elsewhere: its reminder goes with it.
        AlertCenter.receive(app, decided)
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
        assertEquals(emptySet<String?>(), snoozeAlarms())
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertEquals(emptyMap<Int, String?>(), shown())
    }

    @Test
    fun b129_theRingingBannersRemindCarriesTheOneThing_severalKeepTheListReminder() {
        AlertCenter.receive(app, payment)
        val remind = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.id == 101 }.notification.actions.single { it.title.toString() == AlertCenter.remindShort() }
        val tap = shadowOf(remind.actionIntent).savedIntent
        assertEquals(STAND_IN_PAYMENT, tap.getStringExtra(AlertCenter.ITEM))
        AlertReceiver().onReceive(app, tap)
        assertEquals(setOf(STAND_IN_PAYMENT), AlertCenter.snoozed(app).keys)
        // Several ring together: the page cannot know which is meant: the list's one reminder, as before.
        AlertCenter.clear(app)
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        val several = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.id == 101 }.notification.actions.single { it.title.toString() == AlertCenter.remindShort() }
        assertNull(shadowOf(several.actionIntent).savedIntent.getStringExtra(AlertCenter.ITEM))
        AlertReceiver().onReceive(app, shadowOf(several.actionIntent).savedIntent)
        assertEquals(1, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
    }

    @Test
    fun b129_eachThingHasItsOwnAlarm_aSecondNeverOverwritesTheFirst_pastTheMostTheListReminder() {
        val marks = (1..com.example.erp.core.Snoozes.MAX).map { "%032x".format(it) }
        assertEquals(true, AlertCenter.snooze(app, marks[0], null))
        assertEquals(true, AlertCenter.snooze(app, marks[1], com.example.erp.core.About.LEAVE))
        assertEquals(setOf(marks[0], marks[1]), snoozeAlarms())
        AlertCenter.unsnooze(app, marks[0])
        assertEquals(setOf(marks[1]), snoozeAlarms())
        assertEquals(com.example.erp.core.About.LEAVE, AlertCenter.snoozed(app)[marks[1]]?.about)
        for (mark in marks) AlertCenter.snooze(app, mark, null)
        assertEquals(marks.size, snoozeAlarms().size)
        // One more: not kept on its own; the list's reminder instead, so it is not lost.
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = "f".repeat(32))
        assertEquals(marks.size, AlertCenter.snoozed(app).size)
        assertEquals(1, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        // Not a server mark: never kept on its own.
        assertEquals(false, AlertCenter.snooze(app, "sheet:FAE-2", null))
    }

    @Test
    fun b129_aRestartSetsEachReminderAgain_signOutTakesThemAll() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null)
        shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.clear() // the phone forgot it
        AlertCenter.afterRestart(app)
        assertEquals(setOf(STAND_IN_PAYMENT), snoozeAlarms())
        AlertCenter.clear(app)
        assertEquals(emptySet<String?>(), snoozeAlarms())
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
        AlertCenter.afterRestart(app)
        assertEquals(0, reminders())
    }

    @Test
    fun b129_aWholeListWithoutTheThingEndsItsReminder_unlessSetAgainSinceTheReadingBegan() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null)
        AlertCenter.snooze(app, STAND_IN_LEAVE, null)
        val before = AlertCenter.snoozed(app)
        // The leave's reminder was set again after the reading began (another time): it stays.
        AlertCenter.keepSnoozedOnly(app, before + (STAND_IN_LEAVE to before.getValue(STAND_IN_LEAVE).copy(at = 1L)), listed = emptySet())
        assertEquals(setOf(STAND_IN_LEAVE), AlertCenter.snoozed(app).keys)
        assertEquals(setOf(STAND_IN_LEAVE), snoozeAlarms())
        AlertCenter.keepSnoozedOnly(app, AlertCenter.snoozed(app), listed = setOf(STAND_IN_LEAVE))
        assertEquals(setOf(STAND_IN_LEAVE), AlertCenter.snoozed(app).keys)
    }

    @Test
    fun b129_aPhoneWithoutItsKeyRingsNoReminderAndDropsIt() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null)
        key(false)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertEquals(emptyMap<Int, String?>(), shown())
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
        assertEquals(emptySet<String?>(), snoozeAlarms())
    }

    /** P320 with P323 and P331: once a sign-out is asked for, a thing's own reminder rings nothing and goes, as the list's does. */
    @Test
    fun p320_aReminderOfOneThingNeverRingsOnceASignOutIsAskedFor() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null)
        val mark = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        mark.edit().putBoolean(Account.SIGN_OUT_DUE, true).commit()
        try {
            AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
            assertEquals(emptyMap<Int, String?>(), shown())
            assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
            assertEquals(emptySet<String?>(), snoozeAlarms())
        } finally {
            mark.edit().remove(Account.SIGN_OUT_DUE).commit()
        }
    }

    @Test
    fun b129_aRealBuildKeepsNoReminderOfOneThing() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null) // an older (test) build set one
        try {
            AlertCenter.offerRemind = false
            AlertCenter.prepare(app)
            assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
            assertEquals(emptySet<String?>(), snoozeAlarms())
            AlertCenter.receive(app, payment)
            AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT)
            assertEquals(false, AlertCenter.snooze(app, STAND_IN_PAYMENT, null))
            assertEquals(0, reminders())
        } finally {
            AlertCenter.offerRemind = true
        }
    }

    /** b132 (MD, 18 Dec): two reminders per thing. After the second rang it is kept as overdue: no third alarm, no reminder offered; a decision ends it. */
    @Test
    fun b132_aThingIsRemindedOfTwiceAtMost_thenKeptAsOverdue() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT, about = com.example.erp.core.About.PAYMENT)
        assertEquals(1, AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT).times)
        assertTrue(AlertCenter.mayRemind(app, STAND_IN_PAYMENT))
        // The first rang: the second is set by itself.
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertEquals(2, AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT).times)
        assertEquals(setOf(STAND_IN_PAYMENT), snoozeAlarms())
        assertTrue("still to ring: it may be moved", AlertCenter.mayRemind(app, STAND_IN_PAYMENT))
        // The second rang: kept as rung now (overdue), no third alarm, no reminder offered, the list's reminder not set either.
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        val kept = AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT)
        assertEquals(2, kept.times)
        assertTrue(com.example.erp.core.Snoozes.spent(kept, System.currentTimeMillis()))
        assertEquals(emptySet<String?>(), snoozeAlarms())
        assertFalse(AlertCenter.mayRemind(app, STAND_IN_PAYMENT))
        assertEquals(false, AlertCenter.snooze(app, STAND_IN_PAYMENT, null))
        assertEquals(0, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        // Decided: it goes with its alert.
        AlertCenter.receive(app, decided)
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
    }

    /** Review of #552: a thing the phone has no alert for (all that waited before a sign-in) has at most two reminders too, and its decision ends them. */
    @Test
    fun p320_aThingThePhoneHasNoAlertForIsRemindedOfTwiceAtMostToo() {
        AlertCenter.snooze(app, STAND_IN_PAYMENT, null)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertEquals("Reminder: an approval is still waiting", shown()[101])
        assertEquals(2, AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT).times)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertTrue("overdue", com.example.erp.core.Snoozes.spent(AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT), System.currentTimeMillis()))
        assertFalse(AlertCenter.mayRemind(app, STAND_IN_PAYMENT))
        assertEquals(false, AlertCenter.snooze(app, STAND_IN_PAYMENT, null))
        assertEquals(emptySet<String?>(), snoozeAlarms())
        AlertCenter.receive(app, decided)
        assertEquals(emptySet<String>(), AlertCenter.snoozed(app).keys)
    }

    /** b129 (review): reminding of one thing stops only its own ringing: a newer alert ringing now keeps ringing. */
    @Test
    fun b129_remindingOfOneThingLeavesANewerRingRinging() {
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave")) // now the ring is for both
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT) // the older page's Remind
        assertEquals("2 approvals waiting", shown()[101])
        assertEquals(setOf(STAND_IN_PAYMENT), AlertCenter.snoozed(app).keys)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true) // several: the ring stops
        assertNull(shown()[101])
    }

    /**
     * Review of 628e1cdd (1, 2): a thing whose two reminders rang is spent: the banner offers "Stop", its "Remind" (an
     * older banner, a tap in flight) sets nothing, and neither a restart nor a stray alarm rings it a third time.
     */
    @Test
    fun b132_aSpentThingGetsNoThirdReminderFromTheBannerARestartOrAStrayAlarm() {
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT, about = com.example.erp.core.About.PAYMENT)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT) // the second rang: spent
        assertEquals(emptySet<String?>(), snoozeAlarms())
        // Its alert comes again (a re-send): the banner offers Stop, never a third Remind.
        AlertCenter.receive(app, payment)
        val choices = app.getSystemService(NotificationManager::class.java).activeNotifications.flatMap { it.notification.actions.orEmpty().map { a -> a.title.toString() } }
        assertTrue("$choices", "Stop" in choices && choices.none { it.startsWith("Remind") })
        // The banner's "Remind" all the same: only the ringing stops; no alarm of either kind, no list reminder in its place.
        AlertReceiver().onReceive(app, Intent(AlertCenter.ACTION_REMIND).putExtra(AlertCenter.SLOT, Slot.DECIDE.name).putExtra(AlertCenter.ITEM, STAND_IN_PAYMENT).putExtra(AlertCenter.ABOUT, "payment"))
        assertNull(shown()[101])
        assertEquals(0, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        assertEquals(emptySet<String?>(), snoozeAlarms())
        AlertCenter.afterRestart(app)
        assertEquals(emptySet<String?>(), snoozeAlarms())
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT) // a stray alarm
        assertNull(shown()[101])
        assertEquals(2, AlertCenter.snoozed(app).getValue(STAND_IN_PAYMENT).times)
    }

    /**
     * Review of 628e1cdd (3): the list's reminder has the same cap: at most twice for the same waiting things, so a lost
     * removal cannot ring for ever. A new thing waiting starts the count again.
     */
    @Test
    fun b132_theListsReminderRingsAtMostTwice_andStartsAgainForANewSetOfThings() {
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true) // two rang together: the list's reminder
        assertEquals(1, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        AlertCenter.remindDue(app) // the first
        assertEquals("the second is set by itself", 1, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        AlertCenter.remindDue(app) // the second: the last
        assertTrue("the second rang", shown()[101] != null)
        assertEquals(0, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        // Review of 760fd02f: its banner offers Stop, not a third Remind; nothing can be set.
        val choices = app.getSystemService(NotificationManager::class.java).activeNotifications.flatMap { it.notification.actions.orEmpty().map { a -> a.title.toString() } }
        assertTrue("$choices", "Stop" in choices && choices.none { it.startsWith("Remind") })
        assertFalse(AlertCenter.listMayRemind(app))
        assertEquals(false, AlertCenter.remindLater(app, Slot.DECIDE, asked = true))
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true) // "Remind" on the second ring: only the ringing stops
        assertNull(shown()[101])
        assertEquals(0, alarms(AlertCenter.ACTION_REMIND_DUE).size)
        AlertCenter.remindDue(app) // a stray alarm rings nothing
        assertNull(shown()[101])
        // A third thing waits: a new set, two reminders again.
        AlertCenter.receive(app, approval("%032x".format(3), "task"))
        AlertCenter.stopRing(app, Slot.DECIDE)
        assertTrue(AlertCenter.listMayRemind(app))
        assertEquals(true, AlertCenter.remindLater(app, Slot.DECIDE, asked = true))
        assertEquals(1, alarms(AlertCenter.ACTION_REMIND_DUE).size)
    }

    /** P320: the phone's own time zone moved so that it is 22:30 there now; put back after [body]. */
    private fun atNight(body: (java.time.ZoneId) -> Unit) {
        val before = java.util.TimeZone.getDefault()
        val utc = java.time.LocalTime.now(java.time.ZoneOffset.UTC)
        var minutes = 22 * 60 + 30 - (utc.hour * 60 + utc.minute)
        if (minutes > 14 * 60) minutes -= 24 * 60
        if (minutes < -12 * 60) minutes += 24 * 60
        val zone = java.time.ZoneOffset.ofTotalSeconds(minutes * 60)
        java.util.TimeZone.setDefault(java.util.TimeZone.getTimeZone(zone))
        try {
            body(zone)
        } finally {
            java.util.TimeZone.setDefault(before)
        }
    }

    private fun nextMorning(zone: java.time.ZoneId) = java.time.LocalDate.now(zone).plusDays(1).atTime(7, 0).atZone(zone).toInstant().toEpochMilli()

    /** P320 (Opus recheck): the list's automatic second reminder, set at night, rings at the next 07:00. */
    @Test
    fun p320_theListsSecondReminderWaitsForTheMorning() = atNight { zone ->
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true) // asked for: rings when asked
        AlertCenter.remindDue(app) // the first rang; the second is set by itself
        assertEquals(nextMorning(zone), alarms(AlertCenter.ACTION_REMIND_DUE).single().triggerAtMs)
    }

    /** P320 (Opus recheck): one thing's automatic second reminder, set at night, rings at the next 07:00. */
    @Test
    fun p320_aThingsSecondReminderWaitsForTheMorning() = atNight { zone ->
        AlertCenter.receive(app, payment)
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true, item = STAND_IN_PAYMENT, about = com.example.erp.core.About.PAYMENT)
        AlertCenter.snoozeDue(app, STAND_IN_PAYMENT)
        assertEquals(nextMorning(zone), alarms(AlertCenter.ACTION_SNOOZE_DUE).single().triggerAtMs)
    }

    /** P320 (Opus recheck): a restart at night whose automatic reminder time passed while the phone was off: the next 07:00. */
    @Test
    fun p320_aRestartAtNightKeepsTheAutomaticReminderForTheMorning() = atNight { zone ->
        AlertCenter.receive(app, payment)
        AlertCenter.receive(app, approval(STAND_IN_LEAVE, "leave"))
        AlertCenter.remindLater(app, Slot.DECIDE, asked = true)
        AlertCenter.remindDue(app)
        // The phone was off past the time it had kept; it forgot the alarm.
        app.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putLong("remind-at", System.currentTimeMillis() - 60_000L).commit()
        shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms.clear()
        AlertCenter.afterRestart(app)
        assertEquals(nextMorning(zone), alarms(AlertCenter.ACTION_REMIND_DUE).single().triggerAtMs)
    }
}
