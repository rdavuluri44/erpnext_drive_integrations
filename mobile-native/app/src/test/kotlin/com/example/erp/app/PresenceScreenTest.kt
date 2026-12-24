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
import com.example.erp.core.Presence
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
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
 * Away-day incidents (P173) against a pretend server: the list, a decision signed with the fingerprint and sent once
 * through the Saver with one request ID, "Try again" after a lost answer (the same fields and ID, the reason locked),
 * Back waiting while it is sent, the list read again after anything was sent, never for the person it concerns,
 * refusals by their code, no connection, every look.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class PresenceScreenTest {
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

    /** Set: the server's answer to a decision waits until the test lets it go. */
    @Volatile
    private var gate: CountDownLatch? = null

    /** Set: a reading of the list waits (after it is counted) until the test lets it go. */
    @Volatile
    private var listGate: CountDownLatch? = null

    @Volatile
    private var fingerprint = true

    @Volatile
    private var me = "hr@example.com"

    // PI-1 has a name and a site label; PI-3 has neither (as the server sends them today): the Employee ID and the site.
    private fun rows(version: String = "v1", state: String = "Open") = Reply.Answer(
        200,
        fields = mapOf(
            "value" to """[{"name": "PI-1", "user": "worker@example.com", "employee": "EMP-1", "employee_name": "Worker One", "site": "SITE-A", "site_label": "Site A", "day": "2026-12-02", "why": "absent",
                "state": "$state", "suspended": 0, "actions": 2, "decided_by": null, "decided_at": null, "decision_reason": null, "version": "$version"},
                {"name": "PI-2", "user": "hr@example.com", "employee": "EMP-2", "employee_name": "HR One", "site": "Office", "day": "2026-12-02", "why": "on_leave",
                "state": "Open", "suspended": 0, "actions": 1, "decided_by": null, "decided_at": null, "decision_reason": null, "version": "v1"},
                {"name": "PI-3", "user": "other@example.com", "employee": "EMP-3", "site": "Site A", "day": "2026-12-01", "why": "absent",
                "state": "Suspended", "suspended": 1, "actions": 4, "decided_by": "hr@example.com", "decided_at": "2026-12-01 12:00:00", "decision_reason": "Signed in while absent.", "version": "v2"}]""",
        ),
    )

    @Volatile
    private var list: Reply = rows()

    private val reader = Transport { method, _, _ ->
        if (method == ServerAttendance.BOOTSTRAP) Reply.Answer(200, fields = mapOf("user" to me)) else list.also { listReads.incrementAndGet(); listGate?.await(20, TimeUnit.SECONDS) }
    }
    /** What the outbox does with a send before the page gets its answer ([BusyFirst]). */
    @Volatile
    private var beforeAnswer: (String, Map<String, String?>) -> Unit = { _, _ -> }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        beforeAnswer(method, args)
        gate?.await(20, TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to "PI-1", "state" to "Cleared", "version" to "v3"))
    }
    private val server = ServerPresence(reader, writer, Tracer())
    private var visible by mutableStateOf(true)

    @Before
    fun forget() = PresenceIds.clear()

    @After
    fun letGo() {
        gate?.countDown()
        listGate?.countDown()
    }

    private fun show(palette: Palette = Palettes.LIGHT, open: String? = null) = compose.setContent {
        ErpTheme(palette) {
            if (visible) PresenceScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}, open = open)
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun reason(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)
    private fun back() {
        compose.onNodeWithContentDescription("Back").performClick()
        compose.waitForIdle()
    }

    private fun walk(palette: Palette) {
        show(palette)
        shown("Worker One")
        // S4: the incident's day, never "today"; the site's label; the Employee ID where no name came, never the mail address.
        shown("Absent on 02-Dec-26, Site A.")
        shown("EMP-3")
        absent("@example.com")
        absent("today")
        absent("SITE-A")
        shown("Key suspended")
        tap("Worker One")
        shown("Suspend the key with your fingerprint")
        shown("Clear the incident with your fingerprint")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test
    fun aDecisionIsSignedAndSentOnceWithItsReasonVersionAndRequestId() {
        show()
        tap("Worker One")
        reason("Worked from home, agreed by phone.")
        tap("Clear the incident")
        shown("Cleared. The rest of the day passes.")
        val one = sent.single()
        assertEquals(Presence.DECIDE, one.method)
        assertEquals("PI-1", one.args["name"])
        assertEquals("Clear", one.args["decision"])
        assertEquals("Worked from home, agreed by phone.", one.args["reason"])
        assertEquals("v1", one.args["version"])
        // The request ID is also the tracking number (X-Request-ID): one value (P157).
        assertEquals(one.id, one.args["request_id"])
        // The fingerprint question names the person and the day, never "today".
        assertEquals("Clear: Worker One, Absent on 02-Dec-26. Reason: Worked from home, agreed by phone.", signed.single())
    }

    @Test
    fun s3_aLostAnswerOffersTryAgain_theSameFieldsAndId_andTheReasonIsLockedMeanwhile() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Reason: Signed in while absent.")
        absent("The key is suspended.")
        // Locked: no field to type in, no other decision.
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        absent("with your fingerprint")
        tap("Try again")
        shown("The key is suspended.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
        // The fingerprint is asked again, for the same words.
        assertEquals(2, signed.size)
        assertEquals(signed[0], signed[1])
    }

    @Test
    fun s1_backWaitsWhileADecisionIsSent_andOpeningItAgainOffersNoSecondDecision() {
        gate = CountDownLatch(1)
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Sending. Wait for the answer.")
        absent("with your fingerprint")
        back()
        shown("Sending. Wait for the answer.")
        absent("Away-day incidents")
        // The tool is left and opened again while the first decision is still on its way.
        visible = false
        compose.waitForIdle()
        visible = true
        tap("Worker One")
        shown("Sending. Wait for the answer.")
        absent("with your fingerprint")
        assertEquals(2, listReads.get())
        // SF2: the decision lands. What this page read is from before it, so the list is read again before any button shows.
        list = rows(version = "v3", state = "Suspended")
        listGate = CountDownLatch(1)
        gate!!.countDown()
        compose.waitUntil(WAIT_MS) { listReads.get() == 3 }
        compose.waitForIdle()
        absent("with your fingerprint")
        listGate!!.countDown()
        waitFor("with your fingerprint")
        // The buttons are those of the list as read after the decision landed.
        shown("Lift the suspension with your fingerprint")
        absent("Suspend the key")
        assertEquals(3, listReads.get())
        assertEquals(1, sent.size)
    }

    @Test
    fun sf1_stillBeingCarriedOutOffersTryAgain_underTheSameRequestId() {
        answers += Reply.Answer(409, fields = mapOf("code" to "in_progress"))
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("it is the same request, so it happens once.")
        shown("Reason: Signed in while absent.")
        // Locked like a lost answer: no field to type in, no other decision.
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        absent("with your fingerprint")
        tap("Try again")
        shown("The key is suspended.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
        assertEquals(sent[0].id, sent[1].args["request_id"])
    }

    @Test
    fun nit1_aReasonNeverSentLeavesNoRequestIdBehind() {
        fingerprint = false
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        shown("Not recognised.")
        assertTrue(PresenceIds.isEmpty())
    }

    @Test
    fun s2_afterChanged_theButtonReadsTheListAgain_andTheNewVersionIsDecided() {
        answers += Reply.Answer(417, fields = mapOf("code" to "changed"))
        show()
        tap("Worker One")
        reason("Worked from home, agreed by phone.")
        tap("Clear the incident")
        shown("This incident changed after you opened it.")
        absent("with your fingerprint")
        list = rows(version = "v9")
        tap("Refresh the list")
        compose.waitUntil(WAIT_MS) { listReads.get() == 2 }
        shown("Away-day incidents")
        tap("Worker One")
        reason("Looked again, agreed by phone.")
        tap("Clear the incident")
        shown("Cleared. The rest of the day passes.")
        assertEquals(listOf("v1", "v9"), sent.map { it.args["version"] })
        assertNotEquals(sent[0].id, sent[1].id)
    }

    @Test
    fun s2_afterASuccess_backShowsTheFreshList() {
        show()
        tap("Worker One")
        reason("Worked from home, agreed by phone.")
        tap("Clear the incident")
        shown("Cleared. The rest of the day passes.")
        list = rows(version = "v3", state = "Cleared")
        back()
        compose.waitUntil(WAIT_MS) { listReads.get() == 2 }
        shown("Away-day incidents")
        shown("Cleared")
        // Nothing sent: Back shows the list as it was, without another reading.
        tap("HR One")
        back()
        shown("Away-day incidents")
        assertEquals(2, listReads.get())
    }

    @Test
    fun aShortReasonOrAMissedFingerprintSendsNothing() {
        show()
        tap("Worker One")
        reason("ok")
        tap("Clear the incident")
        shown("Give a reason of at least five characters, not counting spaces.")
        assertEquals(0, signed.size)
        // N19: spaces and zero-width characters do not make a reason: still the one sentence, nothing signed.
        reason(" \u200B \u200B ")
        tap("Clear the incident")
        shown("Give a reason of at least five characters, not counting spaces.")
        assertEquals(0, signed.size)
        fingerprint = false
        reason(" and more")
        tap("Clear the incident")
        shown("Not recognised.")
        assertTrue(sent.isEmpty())
    }

    /** N19: the server's `reason_needed` says the same sentence as the field, and the decision stays open. */
    @Test
    fun theServersReasonRefusalSaysTheSameSentence() {
        answers += Reply.Answer(417, fields = mapOf("code" to "reason_needed"))
        show()
        tap("Worker One")
        reason("Agreed by phone.")
        tap("Clear the incident")
        shown("Give a reason of at least five characters, not counting spaces.")
        shown("Clear the incident with your fingerprint")
        assertEquals(1, sent.size)
    }

    @Test
    fun neverForThePersonItConcerns() {
        show()
        tap("HR One")
        shown("This is about you. HR or the admin decides it.")
        absent("with your fingerprint")
    }

    @Test
    fun aSuspensionIsLiftedAndRefusalsSayWhy() {
        answers += Reply.Answer(417, fields = mapOf("code" to "decided"))
        show()
        tap("EMP-3")
        shown("Reason given: Signed in while absent.")
        absent("Suspend the key")
        reason("HR confirmed it was a mistake.")
        tap("Lift the suspension")
        shown("This incident is already decided. Refresh the list.")
        // Out of date: only reading the list again is offered.
        absent("with your fingerprint")
        tap("Refresh the list")
        tap("EMP-3")
        // Another refusal leaves the decision open.
        answers += Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        reason("HR confirmed it was a mistake.")
        tap("Lift the suspension")
        shown("Decide this on your key phone.")
        shown("Lift the suspension with your fingerprint")
    }

    @Test
    fun s5_opensOnTheIncidentAskedFor() {
        show(open = "PI-3")
        shown("Reason given: Signed in while absent.")
        back()
        shown("Away-day incidents")
    }

    @Test
    fun s5_anIncidentNoLongerListedShowsTheList() {
        show(open = "PI-404")
        shown("Away-day incidents")
        shown("Worker One")
    }

    @Test
    fun n3_theRequestIdsGoWithTheDraftsAtSignOut() {
        val id = PresenceIds.of("PI-1\nv1\nClear\nAgreed.")
        assertEquals(id, PresenceIds.of("PI-1\nv1\nClear\nAgreed."))
        forgetAttendanceDrafts()
        assertNotEquals(id, PresenceIds.of("PI-1\nv1\nClear\nAgreed."))
    }

    @Test
    fun noConnectionAndADamagedList() {
        list = Reply.NoConnection("timeout")
        show()
        shown(Why.NO_CONNECTION.sentence)
        list = Reply.Answer(200, fields = mapOf("value" to """[{"name": "PI-9"}]"""))
        passNow()
        shown(Why.UNREADABLE.sentence)
        absent("No incidents")
    }

    @Test
    fun n4_anEmptyListSaysSo() {
        list = Reply.Answer(200, fields = mapOf("value" to "[]"))
        show()
        shown("No incidents for you to decide.")
    }

    /** b80 (cleanup 3.44b a): a list read that hangs ends after the read limit with the no-connection words, never "Reading ..." for ever. */
    @Test
    fun b80_aListReadThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            listGate = CountDownLatch(1)
            show()
            shown(Why.NO_CONNECTION.sentence)
            absent("Reading the incidents.")
            absent("Worker One")
        } finally {
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** SD13 (cleanup 3.62 a): opened again while the outbox keeps its signed decision: said so, no button. */
    @Test
    fun sd13_anIncidentWhoseDecisionTheOutboxKeepsOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(Presence.DECIDE, mapOf("name" to "PI-1", "decision" to "Clear", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            show()
            tap("Worker One")
            shown(com.example.erp.core.SignedDecision.KEPT)
            absent("with your fingerprint")
            assertEquals(0, sent.size)
            // Opus review 4: the outbox finished it while the page is open: the list is read again.
            val before = listReads.get()
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Away-day").fetchSemanticsNodes(); listReads.get() > before } // the fetch lets the screen run
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Opus recheck 3: this page sent it, the outbox kept it, the outbox finished it while the page is open: the list, read again. */
    @Test
    fun sd13_aDecisionThisPageSentAndTheOutboxFinishedLeadsBackToAFreshList() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            beforeAnswer = { method, args -> assertTrue(box.keepDecision(method, args, args["request_id"]!!, "eyJ1Ijoi.MEUCIQ")) } // in the outbox before the page has its answer, as Account does
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            show()
            tap("Worker One")
            reason("Signed in while absent.")
            tap("Suspend the key")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            absent("with your fingerprint")
            val before = listReads.get()
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Away-day").fetchSemanticsNodes(); listReads.get() > before }
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
            assertEquals("never sent again from the page", 1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** The page's own decision, held by the outbox for a moment after a `busy`: its result stays on the page until Back. */
    @Test
    fun aDecisionAnsweredBusyFirstStillSaysItsResult() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Clear the incident")
        busy.finish()
        shown("Cleared. The rest of the day passes.")
        shown("Back to the list")
        assertEquals(1, sent.size)
        // A later hold that ends still reads the list again.
        val before = listReads.get()
        busy.laterHold(sent[0].method, sent[0].args)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Away-day").fetchSemanticsNodes(); listReads.get() > before }
        waitFor("Away-day incidents")
        absent("Cleared. The rest of the day passes.")
    }

    /** The same for a refusal, also when the page sees the hold end before its answer comes: the words, and the buttons again. */
    @Test
    fun aDecisionAnsweredBusyFirstStillSaysItsRefusal() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        answers += Reply.Answer(417, fields = mapOf("code" to "signin_service_error"))
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        busy.finish(seen = true)
        shown("The login service could not do it. Nothing was changed. Try again later.")
        shown("Suspend the key with your fingerprint")
        assertEquals(1, sent.size)
        val before = listReads.get()
        busy.laterHold(sent[0].method, sent[0].args)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Away-day").fetchSemanticsNodes(); listReads.get() > before }
        waitFor("Away-day incidents")
    }

    /** The page's own answer is "kept", but the outbox finished it before the page was drawn with the hold: the list, read again. */
    @Test
    fun aKeptDecisionTheOutboxFinishedUnseenLeadsBackToAFreshList() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        answers += Reply.NoConnection("timeout", sent = true, kept = true)
        show()
        tap("Worker One")
        reason("Signed in while absent.")
        tap("Suspend the key")
        val before = listReads.get()
        busy.finish()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Away-day").fetchSemanticsNodes(); listReads.get() > before }
        waitFor("Away-day incidents")
        absent(com.example.erp.core.SignedDecision.KEPT)
        compose.waitForIdle()
        assertEquals("read again once", before + 1, listReads.get())
        assertEquals(1, sent.size)
    }
}
