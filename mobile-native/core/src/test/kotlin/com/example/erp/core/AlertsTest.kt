package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AlertsTest {
    private fun signal(kind: String, vararg more: Pair<String, String>) = mapOf("kind" to kind, *more)

    /** A mark as the server makes them: 32 hex characters that say nothing. */
    private fun mark(n: Int) = "%032x".format(n)

    private fun approval(n: Int, about: String = "purchase") = signal("approval", "v" to "2", "needs" to "decide", "mark" to mark(n), "about" to about)

    private fun remove(n: Int) = signal("remove", "v" to "2", "mark" to mark(n))

    /** Feeds signals in order and gives the last state and every action. */
    private fun run(vararg signals: Map<String, String>): Pair<AlertState, List<AlertAction>> {
        var state = AlertState()
        val actions = signals.map { signal -> Alerts.handle(signal, state).also { state = it.first }.second }
        return state to actions
    }

    @Test
    fun approvalsRingAndAreCountedOncePerThing() {
        val (state, actions) = run(approval(1), approval(2), approval(1), signal("verify", "v" to "2", "mark" to mark(9), "about" to "attendance"))
        assertEquals(
            listOf("Purchase waiting", "2 approvals waiting", "2 approvals waiting", "3 approvals waiting"),
            actions.map { (it as AlertAction.Show).words },
        )
        assertTrue(actions.all { (it as AlertAction.Show).strength == Strength.RING && it.slot == Slot.DECIDE })
        assertEquals(3, state.deciding.size)
    }

    /** The server's kind for a project manager's own day that HR confirms: it rings, leads to Inbox and is counted once. */
    @Test
    fun aDayForHrRings() {
        val day = signal("hr_confirm", "v" to "2", "needs" to "decide", "mark" to mark(30), "about" to "attendance")
        val (state, actions) = run(day, day, approval(1), remove(1), remove(30))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Attendance waiting", Strength.RING, item = mark(30), about = About.ATTENDANCE), actions[0])
        assertEquals("the same day again is still one", actions[0], actions[1])
        assertEquals(AlertAction.Show(Slot.DECIDE, "2 approvals waiting", Strength.RING), actions[2])
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.QUIET), actions[3])
        assertEquals(AlertAction.Remove(Slot.DECIDE), actions[4])
        assertEquals(AlertState(), state)
        assertEquals(Lead.INBOX, Slot.DECIDE.lead)
        // Without a usable mark it still rings, uncounted, as an approval does.
        assertEquals(AlertState() to AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.RING), Alerts.handle(signal("hr_confirm"), AlertState()))
        // `home_changed` is silent on purpose. `presence` is not taught yet: its records also go to people who may not decide it.
        for (kind in listOf("home_changed", "presence")) {
            assertEquals(kind, AlertState() to AlertAction.Ignore, Alerts.handle(signal(kind, "v" to "2", "mark" to mark(31), "about" to "attendance"), AlertState()))
        }
    }

    @Test
    fun removingTakesOneAwayQuietlyAndTheLastOneRemovesTheAlert() {
        val (state, actions) = run(
            approval(1), approval(2),
            remove(1),
            remove(1), // told twice: nothing happens the second time
            remove(2),
        )
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.QUIET), actions[2])
        assertEquals(AlertAction.Ignore, actions[3])
        assertEquals(AlertAction.Remove(Slot.DECIDE), actions[4])
        assertEquals(AlertState(), state)
    }

    @Test
    fun whatCameBackToMeIsItsOwnQuieterAlert() {
        val back = signal("returned", "v" to "2", "needs" to "decide", "mark" to mark(7), "about" to "attendance")
        val (state, actions) = run(back, approval(1), remove(7))
        // The only one: its tap opens it in Inbox by its mark, with its sort for the words there (b11).
        assertEquals(AlertAction.Show(Slot.REJECTED, "Rejected", Strength.ALERT, item = mark(7), about = About.ATTENDANCE), actions[0])
        assertEquals(AlertAction.Remove(Slot.REJECTED), actions[2])
        assertEquals(1, state.deciding.size) // the approval is untouched
        assertEquals("3 rejected", Alerts.rejectedWords(3))
        // Two came back: the tap leads to the list, and one removed leaves the other counted quietly.
        val two = run(back, signal("returned", "v" to "2", "mark" to mark(8), "about" to "attendance"), remove(8))
        assertEquals(AlertAction.Show(Slot.REJECTED, "2 rejected", Strength.ALERT), two.second[1])
        assertEquals(AlertAction.Show(Slot.REJECTED, "Rejected", Strength.QUIET), two.second[2])
    }

    @Test
    fun workGivenOrOverdueIsATasksAlertWithANormalSoundAndGoesWithItsRemoval() {
        val given = signal("given", "v" to "2", "needs" to "work", "sound" to "normal", "mark" to mark(20), "about" to "task")
        val overdue = signal("overdue", "v" to "2", "needs" to "work", "sound" to "normal", "mark" to mark(21), "about" to "task")
        val (state, actions) = run(given, given, overdue, remove(20), remove(21))
        assertEquals(AlertAction.Show(Slot.WORK, "New task for you", Strength.ALERT), actions[0])
        assertEquals(actions[0], actions[1]) // the same task again is still one
        assertEquals(AlertAction.Show(Slot.WORK, "2 tasks for you", Strength.ALERT), actions[2])
        assertEquals(AlertAction.Show(Slot.WORK, "A task for you", Strength.QUIET), actions[3])
        assertEquals(AlertAction.Remove(Slot.WORK), actions[4])
        assertEquals(AlertState(), state)
        assertEquals(AlertAction.Show(Slot.WORK, "Task overdue", Strength.ALERT), run(overdue).second.single())
        // Work never rings and never leads to Inbox; it does not touch what waits for a decision.
        assertEquals(Lead.TASKS, Slot.WORK.lead)
        assertEquals(setOf(mark(1)), run(approval(1), given).first.deciding)
        // Without a usable mark it still shows, and is counted once.
        assertEquals(AlertAction.Show(Slot.WORK, "New task for you", Strength.ALERT), run(signal("given")).second.single())
    }

    @Test
    fun eachPhoneMakerGetsItsOwnStepsFromItsNameOrItsBrand() {
        assertEquals(Maker.SAMSUNG, Maker.of("samsung", "samsung"))
        assertEquals(Maker.SAMSUNG, Maker.of("Samsung", null))
        for ((maker, brand) in listOf("Xiaomi" to "Redmi", "Xiaomi" to "POCO", "Xiaomi" to "Xiaomi")) assertEquals(Maker.XIAOMI, Maker.of(maker, brand))
        for (maker in listOf("OPPO", "realme", "OnePlus")) assertEquals(maker, Maker.OPPO, Maker.of(maker, maker))
        for (maker in listOf("vivo", "iQOO")) assertEquals(maker, Maker.VIVO, Maker.of(maker, null))
        for (maker in listOf("Google", "motorola", "", null, "samsungs")) assertEquals("$maker", Maker.OTHER, Maker.of(maker, maker))
        // Samsung's own words for the two lists that stop a closed app.
        assertTrue(Maker.SAMSUNG.steps.joinToString().contains("\"Deep sleeping apps\""))
        assertTrue(Maker.XIAOMI.steps.joinToString().contains("Autostart"))
        assertTrue(Maker.OPPO.steps.joinToString().contains("Auto launch"))
        assertTrue(Maker.VIVO.steps.joinToString().contains("Background power consumption"))
        // Every maker has steps, and none promises that alerts will then arrive.
        for (maker in Maker.entries) {
            assertTrue(maker.name, maker.steps.isNotEmpty())
            assertFalse(maker.name, maker.steps.joinToString().contains("will work") || maker.steps.joinToString().contains("guarantee"))
        }
    }

    /** P334: Android's question once on every phone; the card once, on three makers' phones, whatever was answered there. */
    @Test
    fun theBatteryQuestionComesFirstAndTheCardOnlyOnMakersWithTheirOwnSwitch() {
        val carded = setOf(Maker.XIAOMI, Maker.OPPO, Maker.VIVO)
        for (maker in Maker.entries) {
            assertEquals("$maker, never asked", BatteryStep.ASK, batteryStep(maker, batteryFree = false, asked = false, cardDone = false))
            assertEquals("$maker, card answered, never asked", BatteryStep.ASK, batteryStep(maker, batteryFree = false, asked = false, cardDone = true))
            val card = BatteryStep.CARD.takeIf { maker in carded }
            // "Allow" (free) and "Don't allow" lead to the same card; already free, Android's question is not needed.
            assertEquals("$maker, allowed", card, batteryStep(maker, batteryFree = true, asked = true, cardDone = false))
            assertEquals("$maker, refused", card, batteryStep(maker, batteryFree = false, asked = true, cardDone = false))
            assertEquals("$maker, free before", card, batteryStep(maker, batteryFree = true, asked = false, cardDone = false))
            for (free in listOf(true, false)) assertEquals("$maker, both done", null, batteryStep(maker, free, asked = true, cardDone = true))
        }
        assertEquals("Allow the app to run in the background, so approval alerts and check-ins arrive.", BATTERY_ASK)
    }

    @Test
    fun aReminderSaysThatItIsOneAndHowLong() {
        assertEquals("Reminder: an approval has been waiting for 4 hours", Alerts.reminderWords(1, 4))
        assertEquals("Reminder: an approval has been waiting for 1 hour", Alerts.reminderWords(1, 1))
        assertEquals("Reminder: 3 approvals are still waiting, the oldest for 8 hours", Alerts.reminderWords(3, 8))
        assertEquals("Reminder: an approval is still waiting", Alerts.reminderWords(1, null))
        val (state, actions) = run(signal("reminder", "count" to "3", "oldest_hours" to "8"))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: 3 approvals are still waiting, the oldest for 8 hours", Strength.RING), actions.single())
        assertEquals(AlertState(), state) // a reminder counts nothing itself: the server counted
        // A reminder that says nothing waits, or says nonsense, shows nothing.
        for (bad in listOf(signal("reminder"), signal("reminder", "count" to "0"), signal("reminder", "count" to "-2"), signal("reminder", "count" to "many"), signal("reminder", "count" to "99999999999"))) {
            assertEquals(bad.toString(), AlertAction.Ignore, run(bad).second.single())
        }
        assertEquals("Reminder: 999 approvals are still waiting", (run(signal("reminder", "count" to "5000")).second.single() as AlertAction.Show).words)
    }

    @Test
    fun nothingShownIsEverTakenFromTheSignal() {
        val secret = "Payment of 1,50,000.00 to A. Example"
        val loaded = mapOf(
            "kind" to "approval", "mark" to mark(5), "about" to secret, "doctype" to secret, "docname" to secret, "site" to secret, "site_label" to secret,
            "title" to secret, "body" to secret, "message" to secret, "amount" to "150000",
        )
        val (state, action) = Alerts.handle(loaded, AlertState())
        action as AlertAction.Show
        assertEquals("Approval waiting", action.words)
        // What is remembered is the server's mark and nothing else; a "mark" that is not one is not kept at all.
        assertEquals(setOf(mark(5)), state.deciding)
        assertEquals(AlertState(), Alerts.handle(loaded + ("mark" to secret), AlertState()).first)
        assertEquals(AlertState(), Alerts.handle(loaded + ("mark" to mark(171).uppercase()), AlertState()).first) // capitals are not the server's form
        // The opened thing is named by the mark, never by anything else the signal carries.
        assertEquals(mark(5), action.item)
        for (kind in listOf("approval", "verify", "hr_confirm", "returned", "given", "overdue", "reminder", "message", "mail", "notice", "test")) {
            val words = (Alerts.handle(loaded + ("kind" to kind) + ("count" to "2"), AlertState()).second as AlertAction.Show).words
            assertFalse("$kind: $words", words.contains("Example") || words.contains("150000") || words.contains("1,50,000"))
        }
    }

    /** S6 (RV-S4), S7 (BG-S9): the wake-ups carry nothing and are never shown, counted or kept. */
    @Test
    fun theWakeUpsShowNothing() {
        for (kind in listOf(Alerts.SEND_WAKE, Alerts.RECEIVER_WAKE)) {
            val (state, action) = Alerts.handle(signal(kind, "v" to "2"), AlertState())
            assertEquals(kind, AlertAction.Ignore, action)
            assertEquals(AlertState(), state)
        }
    }

    @Test
    fun anUnknownOrBrokenSignalShowsNothingButARealApprovalIsNeverDropped() {
        for (bad in listOf(emptyMap(), signal(""), signal("APPROVAL"), signal("pay-now"), signal("remove"), signal("remove", "mark" to "X"), signal("remove", "doctype" to "Purchase Order", "docname" to "PO-1"))) {
            val (state, action) = Alerts.handle(bad, AlertState())
            assertEquals(bad.toString(), AlertAction.Ignore, action)
            assertEquals(AlertState(), state)
        }
        // An approval without a usable reference still rings; it is just not counted or removable by name.
        val (state, action) = Alerts.handle(signal("approval"), AlertState())
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.RING), action)
        assertEquals(AlertState(), state)
        assertEquals(AlertState(), Alerts.handle(signal("approval", "mark" to "x".repeat(500)), AlertState()).first)
        // The earlier shape (document type and name) is no longer read: it rings, uncounted, and names no kind.
        assertEquals(AlertState() to AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.RING), Alerts.handle(signal("approval", "doctype" to "Payment Entry", "docname" to "PAY-1"), AlertState()))
    }

    @Test
    fun oneWaitingThingSaysItsKindAndCanBeOpenedSeveralCannot() {
        val (_, actions) = run(approval(1, "payment"), approval(2, "leave"), remove(1))
        // The one thing carries its sort, so Inbox can name it when it no longer waits; several carry none.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Payment waiting", Strength.RING, item = mark(1), about = About.PAYMENT), actions[0])
        // Two wait: the alert cannot know which one is meant, so it names neither.
        assertEquals(AlertAction.Show(Slot.DECIDE, "2 approvals waiting", Strength.RING), actions[1])
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.QUIET), actions[2])
        // The sort of thing comes only from the server's short code; a document type is not read, an unknown code not shown.
        assertEquals(About.MACHINERY, Alerts.about(signal("approval", "about" to "machinery")))
        assertEquals(About.TASK, Alerts.about(signal("approval", "about" to "task")))
        assertEquals(null, Alerts.about(signal("verify", "doctype" to "Field Attendance Entry")))
        assertEquals(null, Alerts.about(signal("approval", "about" to "Pay A. Example 1,50,000.00")))
        assertEquals(listOf("Attendance waiting", "Payment waiting", "Purchase waiting", "Leave waiting", "Petty cash waiting", "Store issue waiting", "Task waiting", "Machinery working waiting", "New face waiting"), About.entries.map { it.words })
        // The server has no code for some document types: the phone then says only that an approval waits.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.RING, item = mark(3)), Alerts.handle(signal("approval", "v" to "2", "mark" to mark(3)), AlertState()).second)
        // A kind without a reference is said, but there is nothing to open.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Leave waiting", Strength.RING), Alerts.handle(signal("approval", "about" to "leave"), AlertState()).second)
    }

    @Test
    fun theTwoHourReminderRingsWhileSomethingWaitsAndEndsWhenNothingDoes() {
        val (waiting, _) = run(approval(1), approval(2))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: 2 approvals are still waiting", Strength.RING), Alerts.remind(waiting))
        val (one, _) = run(approval(1))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: an approval is still waiting", Strength.RING), Alerts.remind(one))
        assertEquals(AlertAction.Ignore, Alerts.remind(AlertState()))
        // What came back to me is not a decision of mine: it does not keep the reminder going.
        assertEquals(AlertAction.Ignore, Alerts.remind(AlertState(rejected = setOf("x"))))
        // Asked for inside the app, with nothing known to the phone: it still rings, as for one thing.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: an approval is still waiting", Strength.RING), Alerts.remind(AlertState(), asked = true))
    }

    @Test
    fun chatsAreCountedByChatOpenTheirChatWhenItIsOneAndClearWhenRead() {
        val direct = signal("message", "room" to "!one")
        val team = signal("message", "room" to "!two", "prio" to "normal")
        val (state, actions) = run(direct, direct, team, signal("read", "what" to "chat", "room" to "!one"), signal("read", "what" to "chat"))
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New message", Strength.ALERT, item = "!one"), actions[0])
        assertEquals(actions[0], actions[1]) // more messages in the same chat are still one chat
        // A busy room makes no sound, and with two chats the tap leads to the list.
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New messages in 2 chats", Strength.QUIET), actions[2])
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New message", Strength.QUIET), actions[3])
        assertEquals(AlertAction.Remove(Slot.MESSAGE), actions[4])
        assertEquals(AlertState(), state)
        // What is kept is a fingerprint of the room's number, never the number.
        assertFalse(Alerts.handle(direct, AlertState()).first.chats.single().contains("one"))
    }

    @Test
    fun theChatServersOwnSignalIsReadToo() {
        val (state, actions) = run(mapOf("room_id" to "!abc", "event_id" to "$1", "unread" to "3", "prio" to "high"), mapOf("unread" to "0"))
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New message", Strength.ALERT, item = "!abc"), actions[0])
        assertEquals(AlertAction.Remove(Slot.MESSAGE), actions[1])
        assertEquals(AlertState(), state)
        // The sender's "unread" is the person's total over all rooms; "missed_calls" may ride along and is not read.
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New message", Strength.QUIET, item = "!abc"), Alerts.handle(mapOf("room_id" to "!abc", "event_id" to "$2", "unread" to "5", "prio" to "normal", "missed_calls" to "1"), AlertState()).second)
        // Without a "prio", or with one the app does not know, a message is never silenced.
        val message = mapOf("room_id" to "!abc", "event_id" to "$3")
        for (odd in listOf(message, message + ("prio" to "low"), message + ("prio" to ""))) {
            assertEquals(odd.toString(), Strength.ALERT, (Alerts.handle(odd, AlertState()).second as AlertAction.Show).strength)
        }
        // Whatever else that sender puts in is never shown.
        val loaded = message + mapOf("sender_display_name" to "A. Example", "content_body" to "Pay 1,50,000.00", "room_name" to "Site A")
        assertEquals("New message", (Alerts.handle(loaded, AlertState()).second as AlertAction.Show).words)
    }

    /** P73, chat phase 4: the chat sender's push only in exactly its own shape; it never rings, and "nothing unread" clears. */
    @Test
    fun p73_onlyTheChatSendersExactShapeIsAChatPush() {
        val message = mapOf("room_id" to "!abc:chat.example.com", "event_id" to "$" + "e".repeat(43), "unread" to "2", "prio" to "high")
        assertEquals("message", Alerts.chatPush(message))
        assertEquals("message", Alerts.chatPush(message - "unread" - "prio"))
        assertEquals("read-chat", Alerts.chatPush(mapOf("unread" to "0", "prio" to "high")))
        assertEquals("read meanwhile", "read-chat", Alerts.chatPush(message + ("unread" to "0")))
        val held = Alerts.handle(message, AlertState()).first
        for (bad in listOf(
            emptyMap(), message - "event_id", message - "room_id", message + ("event_id" to ""),
            message + ("room_id" to "abc"), message + ("room_id" to "!a b"), message + ("room_id" to "!a\nb"), message + ("room_id" to "!" + "a".repeat(200)),
            message + ("event_id" to "abc"), message + ("event_id" to "$" + "a".repeat(255)),
            mapOf("room_id" to "!abc", "unread" to "0"), mapOf("unread" to "3"), mapOf("unread" to "00"), mapOf("unread" to ""), mapOf("missed_calls" to "1"),
            message + ("content" to "x".repeat(4096)), message + (1..20).associate { "f$it" to "x" },
        )) {
            assertEquals(bad.toString().take(120), null, Alerts.chatPush(bad))
            assertEquals(bad.toString().take(120), held to AlertAction.Ignore, Alerts.handle(bad, held))
        }
        // A `room` beside the checked IDs is nobody's: the tap gets the room ID, and "nothing unread" still clears all.
        val beside = "room" to "x".repeat(150)
        assertEquals("!abc:chat.example.com", (Alerts.handle(message + beside, AlertState()).second as AlertAction.Show).item)
        assertEquals(Alerts.handle(message, AlertState()), Alerts.handle(message + beside, AlertState()))
        assertEquals(AlertState() to AlertAction.Remove(Slot.MESSAGE), Alerts.handle(mapOf("unread" to "0", beside), held))
        // The same message pushed twice has one repeat key, whatever its counts say by then; a "nothing unread" has none.
        val key = Alerts.repeatKey(message)
        assertTrue(key != null && message.getValue("event_id") !in key && message.getValue("room_id") !in key)
        assertEquals(key, Alerts.repeatKey(message + ("unread" to "3")))
        assertNotEquals(key, Alerts.repeatKey(message + ("event_id" to "\$other")))
        assertEquals(null, Alerts.repeatKey(mapOf("unread" to "0")))
        assertEquals(null, Alerts.repeatKey(message + ("room_id" to "abc")))
        // A signal that names its kind is the ERP's, whatever else it carries.
        assertEquals(null, Alerts.chatPush(message + ("kind" to "approval")))
        assertEquals(null, Alerts.chatPush(message + ("kind" to "")))
    }

    @Test
    fun mailAndNoticesAreCountedAndClearWhenRead() {
        val (state, actions) = run(signal("mail", "mail" to "t4"), signal("mail"), signal("mail", "count" to "7"), signal("read", "what" to "mail"), signal("notice"), signal("notice"), signal("read", "what" to "notice"))
        assertEquals(AlertAction.Show(Slot.MAIL, "New mail", Strength.QUIET, item = "t4"), actions[0])
        assertEquals(AlertAction.Show(Slot.MAIL, "2 new mails", Strength.QUIET), actions[1])
        assertEquals(AlertAction.Show(Slot.MAIL, "7 new mails", Strength.QUIET), actions[2]) // the sender's own count wins
        assertEquals(AlertAction.Remove(Slot.MAIL), actions[3])
        assertEquals(AlertAction.Show(Slot.NOTICE, "2 notices", Strength.QUIET), actions[5])
        assertEquals(AlertAction.Remove(Slot.NOTICE), actions[6])
        assertEquals(AlertState(), state)
        assertEquals(AlertAction.Remove(Slot.MAIL), Alerts.handle(signal("mail", "count" to "0"), AlertState(mails = 4)).second)
        assertEquals(AlertAction.Ignore, Alerts.handle(signal("read", "what" to "everything"), AlertState()).second)
        // Approvals are never cleared by "read": only a decision removes them.
        val waiting = run(approval(1)).first
        assertEquals(waiting, Alerts.handle(signal("read", "what" to "chat"), waiting).first.copy(chats = emptySet()))
    }

    /** P149, row 2.71: the owner's mail shape, `mark` = the mail account, `sound` normal or silent, no count, no `what`. */
    @Test
    fun mailFollowsTheOwnersSoundAndAReadWithoutWhatIsIgnored() {
        val account = "made-up-account-1"
        val (state, actions) = run(
            signal("mail", "v" to "2", "mark" to account, "sound" to "normal"),
            signal("mail", "v" to "2", "mark" to account, "sound" to "silent"),
            signal("mail", "v" to "2", "mark" to account, "sound" to "loud"),
            signal("mail", "v" to "2", "mark" to account),
        )
        assertEquals(AlertAction.Show(Slot.MAIL, "New mail", Strength.ALERT), actions[0])
        assertEquals(AlertAction.Show(Slot.MAIL, "2 new mails", Strength.QUIET), actions[1])
        assertEquals(AlertAction.Show(Slot.MAIL, "3 new mails", Strength.QUIET), actions[2]) // unknown sound: quiet
        assertEquals(AlertAction.Show(Slot.MAIL, "4 new mails", Strength.QUIET), actions[3]) // none: quiet
        // A count that does not go up (the sender's own count, equal or lower) makes no sound, also with `normal`.
        assertEquals(AlertAction.Show(Slot.MAIL, "4 new mails", Strength.QUIET), Alerts.handle(signal("mail", "mark" to account, "sound" to "normal", "count" to "4"), state).second)
        // Today's mail `read` carries no `what` (ML-A1 asked): ignored, the count stays.
        assertEquals(state to AlertAction.Ignore, Alerts.handle(signal("read", "v" to "2", "mark" to account), state))
        assertEquals(AlertAction.Remove(Slot.MAIL), Alerts.handle(signal("read", "v" to "2", "mark" to account, "what" to "mail"), state).second)
    }

    @Test
    fun chatMailAndNoticesHaveTheirOwnWordsAndStrengths() {
        assertEquals(AlertAction.Show(Slot.MESSAGE, "New message", Strength.ALERT), Alerts.handle(signal("message"), AlertState()).second)
        assertEquals(AlertAction.Show(Slot.MAIL, "New mail", Strength.QUIET), Alerts.handle(signal("mail"), AlertState()).second)
        assertEquals(AlertAction.Show(Slot.NOTICE, "Notice", Strength.QUIET), Alerts.handle(signal("notice"), AlertState()).second)
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.TEST_WORDS, Strength.RING, test = true), Alerts.handle(signal("test"), AlertState()).second)
        assertEquals(listOf(Lead.INBOX, Lead.INBOX, Lead.CHAT, Lead.MAIL, Lead.CHAT, Lead.TASKS, null), Slot.entries.map { it.lead })
        assertEquals(Slot.entries.size, Slot.entries.map { it.id }.toSet().size)
    }

    /** P396: the person's own access changed: fixed words, no sound, no place; nothing in the signal is read or kept. */
    @Test
    fun p396_theAccessAlertSaysItsFixedWordsWhateverIsInIt() {
        val state = AlertState(deciding = setOf(mark(1)), several = mark(2))
        val said = AlertAction.Show(Slot.ACCESS, "Your access in the app has changed.", Strength.QUIET)
        assertEquals(state to said, Alerts.handle(signal("access_changed"), state))
        assertEquals(state to said, Alerts.handle(signal("access_changed", "role" to "HR Manager", "site" to "Site A", "about" to "payment", "mark" to mark(1), "count" to "9"), state))
        assertEquals("a repeat of one alert is known", "id:access_changed:ev-1", Alerts.repeatKey(signal("access_changed", "alert_id" to "ev-1")))
        assertEquals("a kind this app does not know shows nothing (so an older app, this one)", AlertAction.Ignore, Alerts.handle(signal("access_changed_2"), state).second)
    }

    /** The owner's S5 (2 Dec): a `remove` lower than the shown alert's `seq` is a late removal of an earlier alert. */
    @Test
    fun aLateRemovalOfAnEarlierAlertIsIgnoredAndEqualOrHigherRemoves() {
        fun decide(seq: String?) = signal("approval", *listOfNotNull("v" to "2", "mark" to mark(1), "about" to "attendance", seq?.let { "seq" to it }).toTypedArray())
        fun gone(seq: String?) = signal("remove", *listOfNotNull("v" to "2", "mark" to mark(1), seq?.let { "seq" to it }).toTypedArray())
        // Shown with seq 2000; the removal of the earlier alert (seq 1000) comes late: ignored.
        val shown = run(decide("2000")).first
        assertEquals(mapOf(mark(1) to 2000L), shown.seqs)
        assertEquals(shown to AlertAction.Ignore, Alerts.handle(gone("1000"), shown))
        // Equal or higher removes, and the seq goes with the alert.
        for (seq in listOf("2000", "2001", "9223372036854775807")) assertEquals(AlertState() to AlertAction.Remove(Slot.DECIDE), Alerts.handle(gone(seq), shown))
        // Compared as numbers, never as text: "999" < "2000" as numbers, though not as text.
        assertEquals(AlertAction.Ignore, Alerts.handle(gone("999"), shown).second)
        assertEquals(AlertAction.Ignore, Alerts.handle(gone("0001999"), shown).second)
        // A removal without seq applies as before, and so does one for an alert shown without seq.
        assertEquals(AlertAction.Remove(Slot.DECIDE), Alerts.handle(gone(null), shown).second)
        val old = run(decide(null)).first
        assertEquals(emptyMap<String, Long>(), old.seqs)
        assertEquals(AlertAction.Remove(Slot.DECIDE), Alerts.handle(gone("1"), old).second)
        // The same for work and for what came back.
        for (kind in listOf("given", "returned")) {
            val s = run(signal(kind, "v" to "2", "mark" to mark(2), "seq" to "50")).first
            assertEquals(AlertAction.Ignore, Alerts.handle(signal("remove", "mark" to mark(2), "seq" to "49"), s).second)
            assertTrue(Alerts.handle(signal("remove", "mark" to mark(2), "seq" to "50"), s).second is AlertAction.Remove)
        }
    }

    /** The owner (2 Dec): the phone never hides a new alert because of an earlier removal; `waiting` corrects the list. */
    @Test
    fun aNewAlertIsShownWhateverWasRemovedBeforeAndADamagedSeqNeverRemoves() {
        fun decide(seq: String) = signal("approval", "v" to "2", "mark" to mark(1), "about" to "attendance", "seq" to seq)
        val removed = run(decide("2000"), signal("remove", "mark" to mark(1), "seq" to "2000")).first
        assertEquals(AlertState(), removed)
        // Even an alert with a lower seq than the removal is shown: the phone keeps no removed seqs.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Attendance waiting", Strength.RING, item = mark(1), about = About.ATTENDANCE), Alerts.handle(decide("1500"), removed).second)
        // Damaged: not digits, signed, too long, too large for 64 bits. A new alert still shows (without a seq kept);
        // a damaged removal removes nothing.
        val shown = run(decide("2000")).first
        for (bad in listOf("", "12a", "-5", "+5", "1.5", " 12", "12345678901234567890", "9223372036854775808")) {
            assertEquals(bad, Alerts.Seq.Damaged, Alerts.seq(mapOf("seq" to bad)))
            val withBad = Alerts.handle(decide(bad), AlertState())
            assertTrue(bad, withBad.second is AlertAction.Show)
            assertEquals(bad, emptyMap<String, Long>(), withBad.first.seqs)
            assertEquals(bad, shown to AlertAction.Ignore, Alerts.handle(signal("remove", "mark" to mark(1), "seq" to bad), shown))
        }
        assertEquals(Alerts.Seq.None, Alerts.seq(emptyMap()))
        assertEquals(Alerts.Seq.Of(9223372036854775807L), Alerts.seq(mapOf("seq" to "9223372036854775807")))
        // A reminder has no mark and no seq, and keeps none.
        assertEquals(emptyMap<String, Long>(), run(signal("reminder", "count" to "2", "seq" to "5")).first.seqs)
        // A newer alert for the same mark replaces the kept seq.
        assertEquals(mapOf(mark(1) to 3000L), run(decide("2000"), decide("3000")).first.seqs)
    }

    /** Second review (5 Dec): an older alert that arrives late, or one without `seq`, never lowers the kept `seq`. */
    @Test
    fun theKeptSeqNeverGoesDownSoALateRemovalNeverTakesAWaitingDecisionsAlert() {
        fun decide(seq: String?) = signal("approval", *listOfNotNull("v" to "2", "mark" to mark(1), "about" to "attendance", seq?.let { "seq" to it }).toTypedArray())
        fun gone(seq: String) = signal("remove", "v" to "2", "mark" to mark(1), "seq" to seq)
        // The older alert (2000) arrives after the newer (3000); between them one without seq, or with a damaged one.
        for (between in listOf(listOf(decide("2000")), listOf(decide(null), decide("2000")), listOf(decide(null)), listOf(decide("x")))) {
            val (state, actions) = run(decide("3000"), *between.toTypedArray(), gone("2000"))
            assertEquals("$between", AlertAction.Ignore, actions.last())
            assertEquals("$between", setOf(mark(1)), state.deciding)
            assertEquals("$between", mapOf(mark(1) to 3000L), state.seqs)
            // Each alert message was still shown as it came.
            assertTrue("$between", actions.dropLast(1).all { it is AlertAction.Show })
            // A removal not lower than the kept maximum still removes.
            for (seq in listOf("3000", "3001")) assertEquals("$between $seq", AlertState() to AlertAction.Remove(Slot.DECIDE), Alerts.handle(gone(seq), state))
        }
    }

    /** P183: `approve_on_phone` rings with fixed words (never the kind, a name or an amount), under the item's mark. */
    @Test
    fun anApprovalSentFromAComputerRingsWithFixedWordsAndIsRemovedByItsMark() {
        val fromComputer = signal("approve_on_phone", "v" to "2", "needs" to "decide", "sound" to "ring", "mark" to mark(7), "about" to "payment", "seq" to "5")
        val (state, actions) = run(fromComputer)
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.FROM_COMPUTER_WORDS, Strength.RING, item = mark(7), about = About.PAYMENT), actions.single())
        assertEquals("An approval was sent to your phone from a computer.", Alerts.FROM_COMPUTER_WORDS)
        assertEquals(setOf(mark(7)), state.deciding)
        // With another approval waiting it counts like any approval; a remove by the same mark takes it away.
        val (_, more) = run(approval(1), fromComputer, remove(7))
        assertEquals("2 approvals waiting", (more[1] as AlertAction.Show).words)
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.QUIET), more[2])
        // Alone after the earlier one went: the fixed words, never "Payment waiting".
        val (_, alone) = run(approval(1), remove(1), fromComputer)
        assertEquals(Alerts.FROM_COMPUTER_WORDS, (alone[2] as AlertAction.Show).words)
    }

    /** P183 (5 Dec): several documents approved together: fixed words, no number, no item; the tap leads to Inbox's list. */
    @Test
    fun severalApprovalsSentTogetherRingOnceWithFixedWordsAndOpenTheList() {
        val first = signal("approve_on_phone", "v" to "2", "needs" to "decide", "sound" to "ring", "mark" to mark(7), "about" to "payment", "seq" to "5")
        val several = signal("approve_on_phone", "v" to "2", "needs" to "decide", "sound" to "ring", "mark" to mark(8), "about" to "approvals", "seq" to "6", "count" to "9")
        val (state, actions) = run(first, several)
        assertEquals(AlertAction.Show(Slot.DECIDE, "Several approvals wait on your phone", Strength.RING), actions[1])
        assertEquals(Lead.INBOX, Slot.DECIDE.lead)
        // Its mark stands for no document: not counted.
        assertEquals(setOf(mark(7)), state.deciding)
        val (_, later) = run(first, several, approval(1))
        // While it is shown, another approval keeps the Several words: never one item, never a number.
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.RING), later[2])
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.RING), run(several, approval(1)).second[1])
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.QUIET), run(first, several, approval(1), remove(7)).second[3])
        // Alone, and with a count in the signal: the same words, never a number from the alert.
        val (none, only) = run(several)
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.RING), only.single())
        assertEquals(emptySet<String>(), none.deciding)
        assertEquals(mark(8), none.several)
    }

    /** Second review (5 Dec): the Several alert stays while the others wait, and goes with its own removal. */
    @Test
    fun theSeveralAlertStaysWhenTheFirstDocumentIsRemoved_andGoesWithItsOwnRemoval() {
        val first = signal("approve_on_phone", "v" to "2", "mark" to mark(7), "about" to "payment")
        val several = signal("approve_on_phone", "v" to "2", "mark" to mark(8), "about" to "approvals")
        val (state, actions) = run(first, several, remove(7))
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.QUIET), actions[2])
        assertEquals(mark(8), state.several)
        // The reminder never says one approval, and never a number.
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: several approvals are still waiting", Strength.RING), Alerts.remind(state))
        assertEquals(Alerts.SEVERAL_REMINDER, (Alerts.remind(run(first, several).first) as AlertAction.Show).words)
        // Its own removal (Inbox's full reading of what waits gives it): the flag clears and the alert goes.
        val (cleared, gone) = run(first, several, remove(7), remove(8))
        assertEquals(AlertAction.Remove(Slot.DECIDE), gone[3])
        assertEquals(null, cleared.several)
        assertEquals(AlertAction.Ignore, Alerts.remind(cleared))
        // With a document still counted, the count is said again.
        val (_, counted) = run(first, several, remove(8))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.QUIET), counted[2])
        // The same alert sent twice rings once; after it went, it rings again.
        assertEquals(AlertAction.Ignore, run(several, several).second[1])
        assertEquals(AlertAction.Show(Slot.DECIDE, Alerts.SEVERAL_WORDS, Strength.RING), run(several, remove(8), several).second[2])
    }

    // b129: "Remind me later" for one thing on its own.

    @Test
    fun b129_aSnoozeIsKeptAsMarkTimeAndSort_andAnUnreadableOneIsDropped() {
        val one = Snooze(mark(1), 1_765_000_000_000, About.ATTENDANCE)
        assertEquals("${mark(1)}=1765000000000=attendance=1", Snoozes.write(one))
        assertEquals(mapOf(mark(1) to one), Snoozes.read(setOf(Snoozes.write(one)), 0))
        // b132: a b129 entry (three parts) is one reminder; the fourth part counts them.
        assertEquals(Snooze(mark(2), 5, null), Snoozes.read(setOf("${mark(2)}=5="), 0).values.single())
        assertEquals(Snooze(mark(2), 5, About.LEAVE, 2), Snoozes.read(setOf("${mark(2)}=5=leave=2"), 0).values.single())
        // Not a server mark, no time, a damaged time, too many parts, a count outside 1..2: dropped (the thing still waits in Inbox).
        assertEquals(emptyMap<String, Snooze>(), Snoozes.read(setOf("sheet:FAE-2=5=", "${mark(3)}==", "${mark(3)}=-5=", "${mark(3)}=99999999999999999999=", "${mark(3)}=5=a=b=c", "${mark(3)}=0=", "${mark(3)}=5==0", "${mark(3)}=5==3", "${mark(3)}=5==x"), 0))
        // More than the most: the soonest are kept.
        val many = (1..Snoozes.MAX + 1).map { Snoozes.write(Snooze(mark(it), it.toLong())) }.toSet()
        assertEquals((1..Snoozes.MAX).map { mark(it) }.toSet(), Snoozes.read(many, 0).keys)
    }

    @Test
    fun b129_addingKeepsEachThingApart_movesTheSameOne_andStopsAtTheMost() {
        val first = Snoozes.add(emptyMap(), mark(1), 10, null, nowMs = 1)!!
        val second = Snoozes.add(first, mark(2), 20, About.LEAVE, nowMs = 1)!!
        assertEquals(setOf(mark(1), mark(2)), second.keys)
        // Moved before it rang: still the first reminder.
        assertEquals(Snooze(mark(1), 30, null, 1), Snoozes.add(second, mark(1), 30, null, nowMs = 1)!![mark(1)])
        assertEquals(null, Snoozes.add(emptyMap(), "not-a-mark", 10, null, nowMs = 1))
        assertEquals(null, Snoozes.add(emptyMap(), null, 10, null, nowMs = 1))
        val full = (1..Snoozes.MAX).associate { mark(it) to Snooze(mark(it), it.toLong() + 100) }
        assertEquals(null, Snoozes.add(full, mark(99), 10, null, nowMs = 1))
        assertEquals(5L, Snoozes.add(full, mark(1), 5, null, nowMs = 1)!![mark(1)]!!.at)
    }

    /** b132 (MD, 18 Dec): two reminders per thing; after the second rang it is overdue and cannot be reminded of again. */
    @Test
    fun b132_atMostTwoRemindersPerThing_thenOverdue() {
        assertEquals(2, Snoozes.MAX_TIMES)
        val one = Snooze(mark(1), 100, About.PAYMENT)
        // Set again after it rang: the second reminder.
        val second = Snoozes.add(mapOf(mark(1) to one), mark(1), 300, About.PAYMENT, nowMs = 200)!![mark(1)]!!
        assertEquals(Snooze(mark(1), 300, About.PAYMENT, 2), second)
        // The alarm's own path: rang once, the next is set as the second; rang twice, none (kept as spent).
        assertEquals(Snooze(mark(1), 300, About.PAYMENT, 2), Snoozes.rang(one, 300))
        assertEquals(null, Snoozes.rang(second, 500))
        // Before the second rang: not overdue, may still be moved; after: overdue, no third.
        assertFalse(Snoozes.spent(second, 250))
        assertTrue(Snoozes.mayRemind(second, 250))
        assertTrue(Snoozes.spent(second, 300))
        assertFalse(Snoozes.mayRemind(second, 300))
        assertEquals(null, Snoozes.add(mapOf(mark(1) to second), mark(1), 900, About.PAYMENT, nowMs = 400))
        assertTrue(Snoozes.mayRemind(null, 1))
        // Its words name nothing.
        assertEquals("Overdue: reminded twice, still waiting", Snoozes.OVERDUE)
    }

    @Test
    fun b129_aRemovalEndsTheThingsReminder_aLateOrDamagedOneDoesNot() {
        val waiting = AlertState(deciding = setOf(mark(1)), seqs = mapOf(mark(1) to 200L))
        fun ended(data: Map<String, String>, before: AlertState = waiting) = Snoozes.endedBy(data, before, Alerts.handle(data, before).first)
        assertEquals(mark(1), ended(remove(1)))
        assertEquals("a late removal", null, ended(remove(1) + ("seq" to "100")))
        assertEquals("a damaged seq", null, ended(remove(1) + ("seq" to "x")))
        assertEquals("a thing the phone had no alert for", mark(2), ended(remove(2)))
        assertEquals(null, ended(remove(2) + ("seq" to "x")))
        assertEquals(null, ended(approval(1)))
    }

    @Test
    fun b129_theReminderOfOneThingRingsWithFixedWordsAndOpensIt() {
        val show = Snoozes.due(Snooze(mark(1), 5, About.PAYMENT))
        assertEquals(AlertAction.Show(Slot.DECIDE, "Reminder: an approval is still waiting", Strength.RING, item = mark(1), about = About.PAYMENT), show)
    }

    @Test
    fun b129_ringsAgainSaysTheTime_andTheDayWhenItIsNotToday() {
        val now = java.time.LocalDateTime.of(2026, 12, 17, 13, 40)
        assertEquals("Rings again at 15:40", Snoozes.ringsAgain(now.plusHours(2), now))
        assertEquals("Rings again on 18-Dec 00:40", Snoozes.ringsAgain(now.plusHours(11), now))
    }

    /** Review of 628e1cdd (3): spent (overdue) reminders do not take up the twenty places: they never push a live thing onto the list's reminder. */
    @Test
    fun b132_spentRemindersDoNotFillTheTwentyPlaces() {
        val now = 1_000_000L
        val spent = (1..Snoozes.MAX).associate { mark(it) to Snooze(mark(it), now - 1, null, Snoozes.MAX_TIMES) }
        assertEquals(Snoozes.MAX + 1, Snoozes.add(spent, mark(99), now + 10, null, now)?.size)
        val live = (1..Snoozes.MAX).associate { mark(it) to Snooze(mark(it), now + 10) }
        assertNull(Snoozes.add(live, mark(99), now + 10, null, now))
        // Round trip (review of 760fd02f): what add accepts, write and read keep: with 20 spent, and with 1 spent + 19 live.
        fun roundTrip(kept: Map<String, Snooze>) = Snoozes.read(Snoozes.add(kept, mark(99), now + 10, null, now)!!.values.map(Snoozes::write).toSet(), now)
        assertEquals(Snoozes.MAX + 1, roundTrip(spent).size)
        assertTrue(mark(99) in roundTrip(spent))
        val mixed = spent.filterKeys { it == mark(1) } + (2..Snoozes.MAX).associate { mark(it) to Snooze(mark(it), now + it) }
        assertEquals(Snoozes.MAX + 1, roundTrip(mixed).size)
        assertTrue(mark(99) in roundTrip(mixed))
        // Only live entries past the twenty are dropped (the soonest kept); spent ones never are.
        val crowd = spent + (21..45).associate { mark(it) to Snooze(mark(it), now + it) }
        val kept = Snoozes.read(crowd.values.map(Snoozes::write).toSet(), now)
        assertEquals(Snoozes.MAX * 2, kept.size)
        assertTrue((1..Snoozes.MAX).all { mark(it) in kept } && (21..40).all { mark(it) in kept } && mark(45) !in kept)
    }

    /** P320 (Opus review): the automatic second reminder keeps 07:00-21:00; outside it, the next 07:00. */
    @Test
    fun p320_anAutomaticReminderWaitsForTheDay() {
        val zone = java.time.ZoneId.of("Asia/Kolkata")
        fun at(text: String) = java.time.LocalDateTime.parse(text).atZone(zone).toInstant().toEpochMilli()
        assertEquals(at("2026-12-22T15:40"), Snoozes.inDay(at("2026-12-22T15:40"), zone))
        assertEquals(at("2026-12-22T07:00"), Snoozes.inDay(at("2026-12-22T07:00"), zone))
        assertEquals(at("2026-12-22T20:59"), Snoozes.inDay(at("2026-12-22T20:59"), zone))
        assertEquals(at("2026-12-23T07:00"), Snoozes.inDay(at("2026-12-22T21:00"), zone))
        assertEquals(at("2026-12-23T07:00"), Snoozes.inDay(at("2026-12-22T23:30"), zone))
        assertEquals(at("2026-12-23T07:00"), Snoozes.inDay(at("2026-12-23T02:10"), zone))
    }

    /** A4: one push sent twice (a server retry after a lost answer) is known by its id, else by kind, mark and seq. */
    @Test
    fun a4_aRepeatIsKnownByItsIdOrByKindMarkAndSeq() {
        assertEquals("id:approval:ev-1", Alerts.repeatKey(approval(1) + ("alert_id" to "ev-1")))
        assertEquals("the same id on another kind is another alert", "id:remove:ev-1", Alerts.repeatKey(signal("remove", "mark" to mark(1), "alert_id" to "ev-1")))
        assertEquals("no kind: never a repeat", null, Alerts.repeatKey(mapOf("alert_id" to "ev-1")))
        assertEquals("approval:${mark(1)}:42", Alerts.repeatKey(approval(1) + ("seq" to "42")))
        // Never a repeat: no seq, no mark, a damaged id, a damaged seq (an alert too many, never one lost).
        assertEquals(null, Alerts.repeatKey(approval(1)))
        assertEquals(null, Alerts.repeatKey(signal("reminder", "count" to "2", "seq" to "1")))
        assertEquals(null, Alerts.repeatKey(approval(1) + ("alert_id" to "a\nb")))
        assertEquals(null, Alerts.repeatKey(approval(1) + ("seq" to "x")))
        val seen = Alerts.firstArrival(emptyList(), "id:ev-1")!!
        assertEquals(null, Alerts.firstArrival(seen, "id:ev-1"))
        assertEquals(listOf("id:ev-1", "id:ev-2"), Alerts.firstArrival(seen, "id:ev-2"))
        val full = (1..Alerts.SEEN_ALERTS).map { "id:$it" }
        assertEquals("the oldest goes", Alerts.SEEN_ALERTS, Alerts.firstArrival(full, "id:new")!!.size)
        assertFalse("id:1" in Alerts.firstArrival(full, "id:new")!!)
    }

    /** A1: the backup alert only for something new that no shown alert stands for; counts only. */
    @Test
    fun a1_onlySomethingNewWithoutAnAlertIsMissed() {
        val two = setOf(mark(1), mark(2))
        assertEquals("2 waiting for you", Alerts.missed(two, AlertState(), emptySet()))
        assertEquals("unchanged since the last reading", null, Alerts.missed(two, AlertState(), two))
        assertEquals("each has its alert", null, Alerts.missed(two, AlertState(deciding = setOf(mark(1)), rejected = setOf(mark(2))), emptySet()))
        assertEquals("one went, nothing new", null, Alerts.missed(setOf(mark(1)), AlertState(), two))
        assertEquals("one went and one came", "2 waiting for you", Alerts.missed(setOf(mark(1), mark(3)), AlertState(), two))
        assertEquals(null, Alerts.missed(emptySet(), AlertState(), emptySet()))
    }

    /** P321: a "Several approvals" alert (P183) names no documents, so a document whose own alert was lost still rings, once. */
    @Test
    fun p321_aLostApprovalBesideASeveralAlertStillRings() {
        val several = signal("approve_on_phone", "v" to "2", "mark" to mark(8), "about" to "approvals")
        val (shown, rang) = Alerts.handle(several, AlertState(deciding = setOf(mark(1))))
        assertEquals(Strength.RING, (rang as AlertAction.Show).strength)
        assertEquals("each has its own alert: no ring", null, Alerts.missed(setOf(mark(1)), shown, emptySet()))
        val both = setOf(mark(1), mark(2))
        assertEquals("the second one's alert was lost", "2 waiting for you", Alerts.missed(both, shown, emptySet()))
        assertEquals("never twice", null, Alerts.missed(both, shown, both))
    }

    /** P321: a late Google alert for something the check or Inbox already counted makes no second sound. */
    @Test
    fun p321_aCountedMarkIsShownQuietly() {
        val ring = AlertAction.Show(Slot.DECIDE, "Approval waiting", Strength.RING, item = mark(1))
        val quiet = ring.copy(strength = Strength.QUIET)
        val listed = mapOf(mark(1) to 1000L)
        val none = AlertState()
        fun data(kind: String, n: Int, vararg more: Pair<String, String>) = mapOf("v" to "2", "kind" to kind, "mark" to mark(n)) + more
        assertEquals(quiet, Alerts.counted(ring, data("approval", 1, "seq" to "1000"), none, listed))
        assertEquals("not counted yet: rings", ring, Alerts.counted(ring, data("approval", 2, "seq" to "1"), none, listed))
        assertEquals("no mark: rings", ring, Alerts.counted(ring, mapOf("v" to "2", "kind" to "approval"), none, listed))
        assertEquals("sent from a computer just now: always rings", ring, Alerts.counted(ring, data("approve_on_phone", 1, "seq" to "1"), none, listed))
        val returned = AlertAction.Show(Slot.REJECTED, "1 rejected", Strength.ALERT)
        assertEquals("no second sound for a returned one either", Strength.QUIET, (Alerts.counted(returned, data("returned", 1, "seq" to "1000"), none, listed) as AlertAction.Show).strength)
        val gone = AlertAction.Remove(Slot.DECIDE)
        assertEquals(gone, Alerts.counted(gone, data("remove", 1), none, listed))
        assertEquals("made after the reading, no alert kept: the next step rings", ring, Alerts.counted(ring, data("approval", 1, "seq" to "1001"), none, listed))
        // The document's next step has the same mark and a higher `seq` than the alert kept for it: a new record.
        val unknown = mapOf<String, Long?>(mark(1) to null)
        val kept = AlertState(deciding = setOf(mark(1)), seqs = mapOf(mark(1) to 1000L))
        assertEquals("the next step rings", ring, Alerts.counted(ring, data("approval", 1, "seq" to "2000"), kept, unknown))
        assertEquals("the same record again", quiet, Alerts.counted(ring, data("approval", 1, "seq" to "1000"), kept, unknown))
        assertEquals("an older one, late", quiet, Alerts.counted(ring, data("approval", 1, "seq" to "999"), kept, unknown))
        assertEquals("the higher of the two counts", quiet, Alerts.counted(ring, data("approval", 1, "seq" to "2000"), kept, mapOf(mark(1) to 3000L)))
        // Nothing to compare: rather one ring too many than a silent approval.
        assertEquals("no `seq`", ring, Alerts.counted(ring, data("approval", 1), kept, listed))
        assertEquals("a list kept by an earlier version", ring, Alerts.counted(ring, data("approval", 1, "seq" to "1"), none, unknown))
    }

    /** P321: `seq` is the site's own wall clock in microseconds (server `rules.sequence`), never UTC; any doubt is "not known". */
    @Test
    fun p321_aReadingsTimeCountsAsTheServersSeq() {
        val nine = java.time.LocalDateTime.of(2026, 12, 2, 9, 0)
        val seq = java.time.Duration.between(java.time.LocalDateTime.of(1970, 1, 1, 0, 0), nine).seconds * 1_000_000
        val utc = java.time.Instant.parse("2026-12-02T03:30:00Z").toEpochMilli()
        val site = java.time.ZoneId.of("Asia/Kolkata")
        assertEquals(seq, Alerts.readAt(utc, 0, utc, site))
        assertEquals("before the call, never after the reading", seq - 2_000_000, Alerts.readAt(utc, 2_000, utc + 60_000, site))
        assertEquals("no `Date`", null, Alerts.readAt(null, 0, utc, site))
        assertEquals("no zone", null, Alerts.readAt(utc, 0, utc, null))
        assertEquals("a `Date` far ahead would silence the next step", null, Alerts.readAt(utc + 3 * 60_000, 0, utc, site))
        assertEquals("far behind", null, Alerts.readAt(utc - 3 * 60_000, 0, utc, site))
        assertEquals("the record Inbox shows, cut to the second: any part of that second", seq + 999_999, Alerts.seqOf(nine))
    }

    /** P321: the first reading that listed a mark stands; a mark a shown alert stands for gets no time from the check. */
    @Test
    fun p321_theListKeepsTheFirstReadingsTime() {
        val held = AlertState(deciding = setOf(mark(3)), rejected = setOf(mark(4)))
        val seen = mapOf(mark(1) to 5L, mark(2) to null, mark(9) to 1L)
        val all = setOf(mark(1), mark(2), mark(3), mark(4), mark(5))
        val kept = Alerts.kept(all, held, seen, 7L)
        assertEquals(mapOf(mark(1) to 5L, mark(2) to null, mark(3) to null, mark(4) to null, mark(5) to 7L), kept)
        assertEquals("the reading's time is not known", mapOf<String, Long?>(mark(5) to null), Alerts.kept(setOf(mark(5)), held, seen, null))
        val gone = Alerts.kept(all - mark(1), held, kept, 8L)
        assertEquals("gone from the list and back: a new first time", 9L, Alerts.kept(all, held, gone, 9L)[mark(1)])
    }

    /** P321: a removal takes its mark off the last list read, unless it is damaged or a late one of a shown alert. */
    @Test
    fun p321_aRemovalUnlistsItsMark() {
        val listed = mapOf(mark(1) to 5L, mark(2) to null)
        val left = mapOf<String, Long?>(mark(2) to null)
        val remove = mapOf("v" to "2", "kind" to "remove", "mark" to mark(1))
        assertEquals("only the check counted it", left, Alerts.unlisted(remove, AlertAction.Ignore, AlertState(), listed))
        val shown = AlertState(deciding = setOf(mark(1)), seqs = mapOf(mark(1) to 5L))
        assertEquals("applied", left, Alerts.unlisted(remove + ("seq" to "5"), AlertAction.Remove(Slot.DECIDE), shown, listed))
        assertEquals("a late removal of a shown alert", null, Alerts.unlisted(remove + ("seq" to "4"), AlertAction.Ignore, shown, listed))
        assertEquals("damaged seq", null, Alerts.unlisted(remove + ("seq" to "x"), AlertAction.Ignore, AlertState(), listed))
        assertEquals("not listed", null, Alerts.unlisted(remove + ("mark" to mark(3)), AlertAction.Ignore, AlertState(), listed))
        assertEquals("not a removal", null, Alerts.unlisted(remove + ("kind" to "approval"), AlertAction.Ignore, AlertState(), listed))
    }

    /** P321: the token's answer carries marks only; anything unreadable is refused whole. */
    @Test
    fun p321_theChecksMarksAreReadAlone() {
        assertEquals(setOf(mark(1), mark(2)), Alerts.listedMarks(listOf(mapOf("mark" to mark(1)), mapOf("mark" to mark(2)))))
        assertEquals(emptySet<String>(), Alerts.listedMarks(emptyList<Any>()))
        assertEquals(null, Alerts.listedMarks(listOf(mapOf("mark" to mark(1)), mapOf("mark" to "x"))))
        assertEquals(null, Alerts.listedMarks(listOf(mapOf("count" to "1"))))
        assertEquals(null, Alerts.listedMarks(null))
    }
}
