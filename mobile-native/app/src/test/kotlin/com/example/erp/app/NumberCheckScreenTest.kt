package com.example.erp.app

import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.NumberCheck
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Verify my number (P184) against a pretend server: every look, the start under one request ID and the messaging app
 * opened with the server's exact number and text, the time left on the steady clock, a lost answer tried again with
 * the same ID (no second try used), each state's fixed sentence, tries left, the three refusals, the manager's list
 * only when the server lists someone, a confirmation signed and sent once with its reason and request ID, a short
 * reason or a missed fingerprint sends nothing, refusals, no connection, a damaged answer.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class NumberCheckScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val TO = "+919999999999"
        const val TEXT = "erp 7K3M-p2qx"
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val opened = CopyOnWriteArrayList<Pair<String, String>>()

    @Volatile
    private var fingerprint = true

    @Volatile
    private var messagingApp = true

    @Volatile
    private var clockMs = 1_000_000L

    private fun status(state: String = "none", verified: Boolean = false, how: String? = null, tries: String? = "5", inPerson: Boolean = false) = Reply.Answer(
        200, fields = mapOf("state" to state, "number_verified" to "$verified", "how" to how, "expires_at" to null, "tries_left" to tries, "in_person" to "$inPerson"),
    )

    private val started = Reply.Answer(200, fields = mapOf("check" to "PNC-1", "state" to "waiting", "to" to TO, "code" to "7K3MP2QX", "text" to TEXT, "expires_at" to "2026-12-05T06:10:00Z", "expires_in_s" to "300"))

    @Volatile
    private var statusReply: Reply = status()

    @Volatile
    private var pendingReply: Reply = Reply.Answer(200, fields = mapOf("items" to "[]"))

    private val someone = Reply.Answer(200, fields = mapOf("items" to """[{"user": "worker@example.com", "employee": "EMP-1", "person_name": "Worker One", "number": "+919999999999", "check": "PNC-7"},
        {"user": "other@example.com", "employee": "EMP-2", "person_name": null, "number": null, "check": "PNC-8"}]"""))

    private val statusReads = java.util.concurrent.atomic.AtomicInteger()
    private val pendingReads = java.util.concurrent.atomic.AtomicInteger()

    /** b80: set, the status read (and the list's, with [hangList]) waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null

    @Volatile
    private var hangList = false
    private val reader = Transport { method, _, _ ->
        if (method == NumberCheck.PENDING) {
            pendingReply.also { pendingReads.incrementAndGet(); if (hangList) hang?.await(20, java.util.concurrent.TimeUnit.SECONDS) }
        } else {
            statusReply.also { statusReads.incrementAndGet(); hang?.await(20, java.util.concurrent.TimeUnit.SECONDS) }
        }
    }
    /** Set: the answer to a confirmation waits until the test lets it go. */
    @Volatile
    private var gate: java.util.concurrent.CountDownLatch? = null
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        gate?.await(20, java.util.concurrent.TimeUnit.SECONDS)
        answers.poll() ?: if (method == NumberCheck.START) started else Reply.Answer(200, fields = mapOf("code" to "done", "check" to "PNC-7", "user" to "worker@example.com", "state" to "matched", "how" to "in_person"))
    }
    private val server = ServerNumberCheck(reader, writer, Tracer()) { to, text -> opened += to to text; messagingApp }

    @Before
    fun forget() = NumberCheckIds.clear()

    @After
    fun forgetAgain() = NumberCheckIds.clear()

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) { NumberCheckScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}, clock = { clockMs }) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        // b62: the button itself, not only its words (the words can be there before the button is).
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText(label, substring = true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun reason(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)

    private fun walk(palette: Palette) {
        pendingReply = someone
        show(palette)
        shown("Your number is not verified yet.")
        shown("5 tries left today")
        tap("Verify my number")
        shown(NumberCheck.SMS_OPENS)
        shown("5 min 0 s left")
        shown("Open the message again")
        shown("Check again")
        // The manager's list, and a person without a name by the Employee ID, never the mail address.
        shown("Number checks waiting")
        shown("EMP-2")
        absent("@example.com")
        tap("Worker One")
        shown("Number on record: +919999999999")
        shown("Checked in person with your fingerprint")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun onATablet() = walk(Palettes.DARK)

    @Test
    fun nc7_theStartGoesOnceWithItsRequestId_andTheMessagingAppGetsTheServersExactNumberAndText() {
        show()
        tap("Verify my number")
        shown(NumberCheck.SMS_OPENS)
        val one = sent.single()
        assertEquals(NumberCheck.START, one.method)
        assertEquals(mapOf("request_id" to one.id), one.args)
        // The SMS is exactly the server's: nothing trimmed, upper-cased or added. The app itself sends nothing.
        assertEquals(listOf(TO to TEXT), opened.toList())
        // Neither the code nor the person's own number is on the screen.
        absent("7K3MP2QX")
        absent("+91")
        assertEquals(0, signed.size)
        // While the code has time left no new code is offered (a tap would spend a try and end the waiting code): only
        // the message again and Check again.
        assertEquals(0, compose.onAllNodes(hasText("Verify my number") and hasClickAction()).fetchSemanticsNodes().size)
        tap("Open the message again")
        tap("Check again")
        shown(NumberCheck.SMS_OPENS)
        assertEquals(2, opened.size)
        assertEquals(1, sent.size)
    }

    /** N31 (round 6): `to` can differ from one check to the next; every message uses the newest answer's `to`, never a kept one. */
    @Test
    fun nc7_eachCheckUsesTheNumberOfItsOwnAnswer_neverAnOlderOne() {
        show()
        tap("Verify my number")
        shown(NumberCheck.SMS_OPENS)
        clockMs += 400_000
        compose.mainClock.advanceTimeBy(1_100)
        absent("Open the message again")
        val other = "+918888888888"
        answers += Reply.Answer(200, fields = started.fields + ("check" to "PNC-2") + ("to" to other))
        tap("Verify my number")
        shown("5 min 0 s left")
        tap("Open the message again")
        compose.waitUntil(WAIT_MS) { opened.size == 3 }
        assertEquals(listOf(TO to TEXT, other to TEXT, other to TEXT), opened.toList())
    }

    @Test
    fun nc6_theTimeLeftFollowsTheSteadyClock_andTheMessageIsNotOfferedAfterItEnded() {
        show()
        tap("Verify my number")
        shown("5 min 0 s left")
        clockMs += 61_000
        compose.mainClock.advanceTimeBy(1_100)
        shown("3 min 59 s left")
        clockMs += 400_000
        compose.mainClock.advanceTimeBy(1_100)
        shown("0 s left")
        absent("Open the message again")
        // Over its time the main button is back.
        tap("Verify my number")
        shown("5 min 0 s left")
        assertEquals(2, sent.size)
    }

    @Test
    fun pollingStopsAfterTheTimeIsOver() {
        show()
        tap("Verify my number")
        shown("5 min 0 s left")
        val before = statusReads.get()
        // Every 20 s (+-20 %, b57) while the code lives the status is read again.
        compose.mainClock.advanceTimeBy(25_000)
        compose.waitUntil(WAIT_MS) { statusReads.get() > before }
        // Over its time: the loop ends, and nothing is read again however long the screen stays open.
        clockMs += 400_000
        compose.mainClock.advanceTimeBy(2_000)
        shown("0 s left")
        val after = statusReads.get()
        compose.mainClock.advanceTimeBy(120_000)
        compose.waitForIdle()
        assertEquals(after, statusReads.get())
    }

    @Test
    fun expiredOrWrongNumberClearsTheLiveCode() {
        show()
        tap("Verify my number")
        shown(NumberCheck.SMS_OPENS)
        statusReply = status("expired", tries = "4")
        tap("Check again")
        shown("The code ran out. Ask for a new one.")
        compose.waitUntil(WAIT_MS) { NumberCheckIds.live == null }
        absent(NumberCheck.SMS_OPENS)
        absent("Open the message again")
        shown("4 tries left today")
        // A new code can be asked for.
        statusReply = status()
        tap("Verify my number")
        shown(NumberCheck.SMS_OPENS)
        assertEquals(2, sent.size)
    }

    @Test
    fun aDamagedNumberNeverReachesTheMessagingApp() {
        answers += Reply.Answer(200, fields = started.fields + ("to" to "smsto:abc"))
        show()
        tap("Verify my number")
        shown(NumberCheck.BAD_NUMBER)
        assertTrue(opened.isEmpty())
        absent(NumberCheck.SMS_OPENS)
    }

    @Test
    fun aLostAnswerIsTriedAgainUnderTheSameRequestId_soNoSecondTryIsUsed() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Verify my number")
        shown("No answer came back")
        assertTrue(opened.isEmpty())
        tap("Try again")
        shown(NumberCheck.SMS_OPENS)
        assertEquals(2, sent.size)
        assertEquals(sent[0].id, sent[1].id)
        assertEquals(sent[0].args, sent[1].args)
    }

    @Test
    fun nc3_everyStateHasItsFixedSentence_andTheManagerSentenceComesFirst() {
        statusReply = status("matched", verified = true, how = "sms")
        show()
        shown("Your number is verified.")
        shown("Checked by your text message.")
        absent("Verify my number.")
        assertEquals(0, compose.onAllNodes(hasText("Verify my number") and hasClickAction()).fetchSemanticsNodes().size)
        statusReply = status("expired", tries = "1")
        tap("Check again")
        shown("The code ran out. Ask for a new one.")
        shown("1 try left today")
        statusReply = status("wrong_number", tries = "0")
        tap("Check again")
        shown("The message came from a different number. Use the SIM of the number on your record.")
        shown("No tries left today")
        assertEquals(0, compose.onAllNodes(hasText("Verify my number") and hasClickAction()).fetchSemanticsNodes().size)
        statusReply = status("expired", tries = "0", inPerson = true)
        tap("Check again")
        shown("Your manager will call you to check your number.")
        absent("The code ran out.")
        assertTrue(sent.isEmpty())
    }

    @Test
    fun nc4_theRefusalsOfAStartSayWhy() {
        show()
        for ((code, words) in listOf(
            "number_check_not_configured" to "Number checks are not switched on yet.",
            "no_number_on_record" to "There is no mobile number on your record. Ask HR.",
            "number_check_tries_exceeded" to "Today's tries are used up. Your manager will call you.",
        )) {
            answers += Reply.Answer(417, fields = mapOf("code" to code))
            tap("Verify my number")
            shown(words)
        }
        assertTrue(opened.isEmpty())
        // A refusal spends the ID: the next start is a new request.
        assertEquals(3, sent.map { it.id }.toSet().size)
    }

    @Test
    fun aRepeatAfterTheCodeEnded_hasNoText_andSaysTheCodeRanOut() {
        answers += Reply.Answer(200, fields = mapOf("check" to "PNC-1", "state" to "expired", "to" to TO, "repeated" to "true"))
        show()
        tap("Verify my number")
        shown("The code ran out. Ask for a new one.")
        assertTrue(opened.isEmpty())
        absent(NumberCheck.SMS_OPENS)
    }

    @Test
    fun noMessagingAppSaysSo() {
        messagingApp = false
        show()
        tap("Verify my number")
        shown(NumberCheck.NO_MESSAGING)
    }

    @Test
    fun theManagersListShowsOnlyWhenTheServerListsSomeone() {
        show()
        shown("Your number is not verified yet.")
        absent("Number checks waiting")
        pendingReply = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        tap("Check again")
        shown("Your number is not verified yet.")
        absent("Number checks waiting")
        pendingReply = someone
        tap("Check again")
        shown("Number checks waiting")
        shown("Worker One")
    }

    @Test
    fun aConfirmationIsSignedAndSentOnceWithItsReasonAndRequestId() {
        pendingReply = someone
        show()
        tap("Worker One")
        reason("Called at the site office, the phone rang.")
        tap("Checked in person")
        shown(NumberCheck.DONE_IN_PERSON)
        val one = sent.single()
        assertEquals(NumberCheck.IN_PERSON, one.method)
        assertEquals("worker@example.com", one.args["user"])
        assertEquals("Called at the site office, the phone rang.", one.args["reason"])
        assertEquals(one.id, one.args["request_id"])
        assertEquals("Number checked in person: Worker One. Reason: Called at the site office, the phone rang.", signed.single())
        // Back after a send reads the list again.
        pendingReply = Reply.Answer(200, fields = mapOf("items" to "[]"))
        tap("Back to the list")
        shown("Your number is not verified yet.")
        absent("Number checks waiting")
    }

    @Test
    fun aLostConfirmationIsTriedAgainWithTheSameFieldsAndId() {
        answers += Reply.NoConnection("timeout", sent = true)
        pendingReply = someone
        show()
        tap("Worker One")
        reason("Called at the site office, the phone rang.")
        tap("Checked in person")
        shown("Reason: Called at the site office, the phone rang.")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        tap("Try again")
        shown(NumberCheck.DONE_IN_PERSON)
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
        assertEquals(2, signed.size)
    }

    @Test
    fun aShortReasonOrAMissedFingerprintSendsNothing_andLeavesNoRequestId() {
        pendingReply = someone
        show()
        tap("Worker One")
        reason("Rang")
        tap("Checked in person")
        shown("Give the reason in at least 5 characters.")
        assertEquals(0, signed.size)
        fingerprint = false
        reason(" twice.")
        tap("Checked in person")
        shown("Not recognised.")
        assertTrue(sent.isEmpty())
        assertTrue(NumberCheckIds.isEmpty())
    }

    @Test
    fun nc11_refusalsSayWhy_andAStaleRowOffersOnlyTheList() {
        answers += Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        pendingReply = someone
        show()
        tap("Worker One")
        reason("Called at the site office, the phone rang.")
        tap("Checked in person")
        shown("Only the person's project manager or the admin checks this.")
        shown("Checked in person with your fingerprint")
        answers += Reply.Answer(417, fields = mapOf("code" to "already_verified"))
        tap("Checked in person")
        shown("This number is verified already. Refresh the list.")
        absent("with your fingerprint")
        assertNotEquals(sent[0].id, sent[1].id)
        tap("Refresh the list")
        waitFor("Your number is not verified yet.")
        reach(compose.onNode(hasText("Verify my number") and !hasClickAction())).assertIsDisplayed()
    }

    /** A code waits and the messaging app opened, then the status was asked to wait: "Didn't work." would be taken for the check. */
    @Test
    fun aStatusThatMustWaitNeverReadsAsAFailedCheck() {
        show()
        shown("5 tries left today")
        statusReply = Reply.Answer(429)
        tap("Verify my number")
        shown("Please try again later.")
        absent("Didn't work.")
        assertEquals(1, opened.size)
    }

    @Test
    fun noConnectionAndADamagedAnswer() {
        statusReply = Reply.NoConnection("timeout")
        show()
        shown(Why.NO_CONNECTION.sentence)
        statusReply = Reply.Answer(200, fields = mapOf("number_verified" to "true"))
        passNow()
        shown(Why.UNREADABLE.sentence)
        absent("Your number is verified.")
    }

    @Test
    fun theRequestIdsAndTheLiveCodeGoAtSignOut() {
        val id = NumberCheckIds.startId()
        assertEquals(id, NumberCheckIds.startId())
        forgetAttendanceDrafts()
        assertNotEquals(id, NumberCheckIds.startId())
        assertEquals(null, NumberCheckIds.live)
    }

    /** b80 (cleanup 3.44b a): the status read that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_aStatusReadThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            hang = java.util.concurrent.CountDownLatch(1)
            show()
            shown(Why.NO_CONNECTION.sentence)
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** b80 review: with both reads hanging, the list is not tried once the status had no connection: one limit, not two. */
    @Test
    fun b80_bothReadsHangingWaitOneLimitNotTwo() {
        OfflineReads.limitMs = 500
        try {
            hang = java.util.concurrent.CountDownLatch(1)
            hangList = true
            show()
            shown(Why.NO_CONNECTION.sentence)
            // b82: a list read started late would show only after its own limit: wait a little past it first.
            Thread.sleep(OfflineReads.limitMs + 300)
            compose.waitForIdle()
            assertEquals("the list is not read after the status had no connection", 0, pendingReads.get())
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** SD13, SD22 (B1): while the outbox keeps this person's confirmation, the page has no button; then the list is read again. */
    @Test
    fun aHeldConfirmation_leavesNoButton() {
        pendingReply = someone
        whileHeld(NumberCheck.IN_PERSON, mapOf("user" to "worker@example.com", "reason" to "seen")) { end ->
            show()
            tap("Worker One")
            shown(com.example.erp.core.SignedDecision.noAnswer())
            absent("with your fingerprint")
            end()
            tap("Worker One")
            shown("Checked in person with your fingerprint")
        }
    }

    /** SD22: the outbox finishes a kept confirmation while its page still sends it: the page stays and reads its own answer. */
    @Test
    fun theOutboxFinishesAConfirmationWhileItsPageSends_theAnswerIsStillRead() {
        val answer = java.util.concurrent.CountDownLatch(1).also { gate = it }
        pendingReply = someone
        show()
        finishedWhileSending(NumberCheck.IN_PERSON, mapOf("user" to "worker@example.com", "reason" to "seen"), answer, compose::waitForIdle) {
            tap("Worker One")
            reason("Called at the site office, the phone rang.")
            tap("Checked in person")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
        }
        shown(NumberCheck.DONE_IN_PERSON)
    }
}
