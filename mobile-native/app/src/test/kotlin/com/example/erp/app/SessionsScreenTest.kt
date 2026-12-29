package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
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
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Sessions
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The kill switch (P183) against a pretend server: the sessions by device in fixed words (never the server's), the one
 * button signed with the fingerprint and sent once with one request ID, the answer's sentences (ended, cancelled
 * requests, not_ended codes), Try again with the same ID after a lost answer or `in_progress`, refusals, the admin's
 * "Allow a tablet again" with its reason, no connection, every look, double font, tablet width.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class SessionsScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val listReads = AtomicInteger()

    @Volatile
    private var gate: CountDownLatch? = null

    @Volatile
    private var fingerprint = true

    /** Set: the fingerprint question stays open; its answer is given later through [late]. */
    @Volatile
    private var holdSign = false

    @Volatile
    private var late: ((Boolean, String?) -> Unit)? = null

    /** Whether the screen is on (leaving and coming back). */
    private var on by mutableStateOf(true)

    private fun rows() = Reply.Answer(
        200,
        fields = mapOf(
            "sessions" to """[{"id": "abcdefghijkl", "device": "qr", "started": "2026-12-05T06:10:00Z", "last_used": "2026-12-05T06:40:00Z"},
                {"id": "mnopqrstuvwx", "device": "tablet", "started": "2026-12-04T03:00:00Z", "last_used": null},
                {"id": "yz0123456789", "device": "laptop <b>Office PC</b>", "started": "2026-12-05T07:00:00Z", "last_used": null}]""",
            "count" to "3",
        ),
    )

    @Volatile
    private var list: Reply = rows()

    private val reader = Transport { _, _, _ -> list.also { listReads.incrementAndGet() } }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        gate?.await(20, TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("ended" to """[{"id": "abcdefghijkl"}, {"id": "mnopqrstuvwx"}]""", "not_ended" to """["tablet_block"]""", "tablet_blocked" to "false", "cancelled_requests" to "2"))
    }
    private val server = ServerSessions(reader, writer, Tracer())

    @Before
    fun forget() {
        InboxIds.clear()
        // The network state another test left behind changes the words of a failed reading.
        Recover.reset()
    }

    @After
    fun letGo() {
        gate?.countDown()
    }

    private fun show(palette: Palette = Palettes.LIGHT, admin: Boolean = false) {
        compose.setContent {
            ErpTheme(palette) {
                if (on) SessionsScreen(server, { what, done -> signed += what; if (holdSign) late = done else done(fingerprint, if (fingerprint) null else "Not recognised.") }, admin = admin, onLeave = {}, now = { LocalDateTime.of(2026, 12, 5, 12, 0) }, zone = ZoneOffset.UTC)
            }
        }
        listIn()
    }

    /** b62: the list is in before anything is tapped or looked at: rows arriving later move the button down and away. */
    private fun listIn() = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Reading your other sign-ins.").fetchSemanticsNodes().isEmpty() }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    /** Never while the list is being read: after a done answer it is read again, and its rows push the button away between the scroll and the click. */
    private fun tap(label: String) {
        listIn()
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    }
    /**
     * b76: scrolled to and on screen, tried again until both hold: after a done answer the list is read again, and its
     * rows coming back move the answer down between the scroll and the look (a test race, the screen is right).
     */
    private fun shown(text: String) = compose.waitUntil(WAIT_MS) {
        compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() &&
            runCatching { reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed() }.isSuccess
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    private fun walk(palette: Palette) {
        show(palette, admin = true)
        shown("Sign out other devices")
        // KS2: fixed words by device; an unknown device is "Another sign-in", never the server's text.
        shown("A computer signed in by this phone's QR code")
        shown("A tablet")
        shown("Another sign-in")
        absent("Office PC")
        absent("abcdefghijkl")
        // KS1: on the phone's clock, in the app's words.
        shown("Started today, 06:10, last used today, 06:40.")
        shown("Started yesterday, 03:00.")
        shown("End other sessions with your fingerprint")
        shown("Allow a tablet again")
        shown("Allow the tablet with your fingerprint")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w840dp-h600dp") fun atTabletWidth() = walk(Palettes.LIGHT)

    @Test
    fun ks3_ks4_endIsSignedAndSentOnceWithItsRequestId_andTheAnswerIsSaidInFixedSentences() {
        show()
        tap("End other sessions")
        shown("2 other sign-ins were ended. This phone stays signed in. 2 approvals sent to this phone were cancelled. The tablet's key could not be blocked. The admin has been told.")
        val one = sent.single()
        assertEquals(Sessions.END, one.method)
        assertEquals(mapOf("request_id" to one.id), one.args)
        assertEquals(listOf(Sessions.END_QUESTION), signed)
        // Done: the list is read again.
        compose.waitUntil(WAIT_MS) { listReads.get() == 2 }
    }

    @Test
    fun ks5_aLostAnswerAndInProgressOfferTryAgainUnderTheSameId_aRefusalSpendsIt() {
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(409, fields = mapOf("code" to "in_progress"))
        answers += Reply.Answer(200, fields = mapOf("ended" to "[]", "not_ended" to "[]", "tablet_blocked" to "false", "cancelled_requests" to "0"))
        show()
        tap("End other sessions")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("No answer came back")
        absent("End other sessions with your fingerprint")
        // Two taps within two seconds are one tap (RetryGap): the first Try again right after the lost answer is swallowed.
        tap("Try again")
        compose.waitForIdle()
        assertEquals(1, sent.size)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("Try again")
        compose.waitUntil(WAIT_MS) { sent.size == 2 }
        shown("still being carried out")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("Try again")
        compose.waitUntil(WAIT_MS) { sent.size == 3 }
        shown("No other sign-in was open. Nothing was ended.")
        assertEquals(1, sent.map { it.id }.toSet().size)
        assertEquals(3, signed.size)
        // A refusal by code: its fixed sentence, and the ID is spent (a new one next time).
        answers += Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("End other sessions")
        compose.waitUntil(WAIT_MS) { sent.size == 4 }
        shown(Sessions.PHONE_ONLY)
        absent("Try again")
        answers += Reply.Answer(409, message = "<b>Server words</b>", fields = mapOf("code" to "strange"))
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("End other sessions")
        compose.waitUntil(WAIT_MS) { sent.size == 5 }
        shown(Sessions.REFUSED)
        absent("Server words")
        assertEquals(sent[3].id != sent[4].id, true)
    }

    @Test
    fun aMissedFingerprintSendsNothing_andBackWaitsWhileSending() {
        fingerprint = false
        show()
        tap("End other sessions")
        shown("Not recognised.")
        assertEquals(0, sent.size)
        fingerprint = true
        gate = CountDownLatch(1)
        tap("End other sessions")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Sending. Wait for the answer.")
        absent("with your fingerprint")
        gate!!.countDown()
        shown("were ended")
    }

    /** The devices were ended, then the list was asked to wait: "Didn't work." would be taken for the ending. */
    @Test
    fun aListThatMustWaitNeverReadsAsAFailedEnding() {
        show()
        list = Reply.Answer(429)
        tap("End other sessions")
        shown("2 other sign-ins were ended.")
        shown("Please try again later.")
        absent("Didn't work.")
    }

    @Test
    fun noConnectionOffersTryAgain_andAnEmptyListSaysSo() {
        list = Reply.NoConnection("timeout")
        show()
        shown("No connection.")
        list = Reply.Answer(200, fields = mapOf("sessions" to "[]", "count" to "0"))
        passNow()
        shown(Sessions.NONE_OPEN)
        shown("End other sessions with your fingerprint")
    }

    @Test
    fun theKillSwitchIsOfferedAlsoWhenTheListCannotBeRead_butNotWhenNotAllowedOrSignedOut() {
        // A damaged list is unreadable, never shorter; the button is there all the same.
        list = Reply.Answer(200, fields = mapOf("sessions" to """[{"device": "qr"}]"""))
        show()
        shown("The answer could not be read, so nothing is shown.")
        absent("A computer signed in")
        shown("End other sessions with your fingerprint")
        list = Reply.Answer(500, message = "<b>Server words</b>")
        tap("Try again")
        shown("Didn't work.")
        absent("The company system could not answer just now.")
        shown("End other sessions with your fingerprint")
        list = Reply.NoConnection("timeout")
        passNow()
        shown("No connection.")
        // Ended without the list: sent, and said.
        tap("End other sessions")
        shown("2 other sign-ins were ended.")
        assertEquals(Sessions.END, sent.single().method)
        // Not allowed, not the key phone, signed out: no button.
        list = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        listIn() // read again after the done answer: a pass during that reading starts none
        passNow()
        shown("Not available for your account.")
        absent("End other sessions with your fingerprint")
        // Not the key phone, whatever the status: no button.
        list = Reply.Answer(409, fields = mapOf("code" to "phone_only"))
        tap("Try again")
        shown(Sessions.PHONE_ONLY)
        absent("End other sessions with your fingerprint")
        list = Reply.Answer(403, message = "<b>Server words</b>", fields = mapOf("code" to "phone_only"))
        tap("Try again")
        shown(Sessions.PHONE_ONLY)
        absent("Server words")
        absent("End other sessions with your fingerprint")
        list = Reply.Answer(401)
        tap("Try again")
        shown("You are signed out.")
        absent("End other sessions with your fingerprint")
    }

    @Test
    fun ks5_aKeptRequestIsOfferedAgainAfterLeavingAndComingBack_andARepeatIsSaidSo() {
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(200, fields = mapOf("repeated" to "true", "ended" to """[{"id": "abcdefghijkl"}]""", "not_ended" to "[]", "tablet_blocked" to "false", "cancelled_requests" to "0"))
        show()
        shown("A tablet") // the list is in: the tap never lands while the page is still moving (timed out once, 5 Dec)
        tap("End other sessions")
        shown("No answer came back")
        // Left and opened again: the earlier request is offered, never a new one beside it.
        on = false
        compose.waitForIdle()
        absent("Sign out other devices")
        on = true
        listIn()
        shown(Sessions.EARLIER_UNANSWERED)
        shown("Try again (the earlier request)")
        absent("End other sessions with your fingerprint")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("Try again (the earlier request)")
        shown("This was your earlier request. 1 other sign-in was ended. This phone stays signed in.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].id, sent[1].id)
        // Then a fresh end, under a new request ID.
        absent("Try again (the earlier request)")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("End other sessions")
        shown("2 other sign-ins were ended.")
        assertEquals(3, sent.size)
        assertTrue(sent[2].id != sent[0].id)
    }

    @Test
    fun aFingerprintAnswerThatComesAfterLeavingSendsNothing() {
        holdSign = true
        show()
        tap("End other sessions")
        compose.waitForIdle()
        assertEquals(1, signed.size)
        on = false
        compose.waitForIdle()
        compose.runOnUiThread { late!!(true, null) }
        compose.waitForIdle()
        assertEquals(0, sent.size)
        // No request ID was made either: coming back offers the plain button.
        on = true
        listIn()
        shown("End other sessions with your fingerprint")
        absent("Try again (the earlier request)")
    }

    @Test
    fun ks6_ks7_theAdminAllowsATabletWithAReason_refusalsInFixedWords() {
        show(admin = true)
        waitFor("User ID of the person")
        // Nothing typed: the button says what is missing and sends nothing.
        tap("Allow the tablet")
        shown("Give the person's user ID, without spaces.")
        assertEquals(0, sent.size)
        compose.onAllNodes(hasSetTextAction())[0].performTextInput("person@example.com")
        compose.onAllNodes(hasSetTextAction())[1].performTextInput("Back")
        shown(com.example.erp.core.Presence.REASON_SHORT)
        compose.onAllNodes(hasSetTextAction())[1].performTextInput(" from repair.")
        answers += Reply.Answer(409, fields = mapOf("code" to "own_request"))
        tap("Allow the tablet")
        shown("You cannot allow your own tablet. Ask another admin. Nothing was changed.")
        val one = sent.single()
        assertEquals(Sessions.TABLET_ALLOW, one.method)
        assertEquals(mapOf("user" to "person@example.com", "reason" to "Back from repair.", "request_id" to one.id), one.args)
        assertEquals("Allow the tablet of person@example.com again. Reason: Back from repair.", signed.single())
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "user" to "person@example.com", "tablet_blocked" to "false"))
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("Allow the tablet")
        shown(Sessions.TABLET_DONE)
        assertEquals(2, sent.size)
        assertEquals(sent[0].id != sent[1].id, true)
        // A 2xx answer that does not say `done` is never said as done.
        answers += Reply.Answer(200, fields = mapOf("user" to "person@example.com"))
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap (the steady clock does not move with a sleep)
        tap("Allow the tablet")
        shown(Sessions.TABLET_UNREAD)
        assertEquals(3, sent.size)
        // Not known: Try again is the same request.
        answers += Reply.Answer(200, fields = mapOf("code" to "done"))
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        val asked = signed.size
        tap("Try again")
        shown(Sessions.TABLET_DONE)
        assertEquals(sent[2].id, sent[3].id)
        assertEquals(sent[2].args, sent[3].args)
        assertEquals("the fingerprint is asked again", asked + 1, signed.size)
        assertEquals(signed[asked - 1], signed[asked])
    }

    @Test
    fun withoutTheAdminFactThereIsNoTabletSection() {
        show(admin = false)
        shown("End other sessions with your fingerprint")
        absent("Allow a tablet again")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
    }

    /** SD13, SD22 (B1): while the outbox keeps an "Allow a tablet", there is no form for another. */
    @Test
    fun aHeldTablet_leavesNoButton() = whileHeld(Sessions.TABLET_ALLOW, mapOf("user" to "w@example.com", "reason" to "found again")) { end ->
        show(admin = true)
        shown(com.example.erp.core.SignedDecision.noAnswer())
        absent("Allow the tablet with your fingerprint")
        end()
        shown("Allow the tablet with your fingerprint")
    }
}
