package com.example.erp.face

import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.app.FaceRegistrar
import com.example.erp.core.Agreement
import com.example.erp.core.EnrolShot
import com.example.erp.core.Enrolled
import com.example.erp.core.FacePerson
import com.example.erp.core.FaceRegistration
import com.example.erp.core.People
import com.example.erp.core.Unanswered
import com.example.erp.core.Unread
import com.example.erp.core.Why
import com.example.erp.core.WorkerFace
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * Registering, re-registering and removing faces through the server (FaceRegister's ServerFaceRegister), against a
 * stand-in server and a stand-in capture: the consent for one named worker, one request ID per request and the same
 * one only for "Send again", never one's own face, and the server's answers on the screen. Synthetic data only.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ServerFaceRegisterTest {
    @get:Rule
    val compose = createComposeRule()

    private class Saved(val method: String, val args: Map<String, String?>)

    private val saved = mutableListOf<Saved>()
    private val answers = ArrayDeque<Enrolled>()
    private val unanswered = mutableStateMapOf<String, Unanswered>()
    private val five = listOf(1.0 to 2.0, 3.0 to 2.0, 2.0 to 3.0, 1.0 to 4.0, 3.0 to 4.0)
    private var people = People(listOf(
        FacePerson("EMP-1", "Worker One", WorkerFace.NOT_REGISTERED, true),
        FacePerson("EMP-2", "Worker Two", WorkerFace.WAITING_FOR_PM, true),
        FacePerson("EMP-3", "Worker Three", WorkerFace.REGISTERED, true),
        FacePerson("EMP-SUP", "The Supervisor", WorkerFace.NOT_REGISTERED, true),
    ))
    private var agreementLoads = 0
    private var currentAgreement = Agreement("v1", "The agreement for the test.")
    private val registrar = FaceRegistrar(
        agreement = { done -> agreementLoads++; done(currentAgreement, null) },
        people = { done -> done(people) },
        save = { method, args, done -> saved += Saved(method, args); done(answers.removeFirst()) },
    )

    private fun show(hrOrAdmin: Boolean = false) = compose.setContent {
        ServerFaceRegister(true, {}, "EMP-SUP", registrar, hrOrAdmin, status = null, broken = null, unanswered = unanswered,
            capture = { _, done -> done(EnrolCapture((1..3).map { EnrolShot("data:image/jpeg;base64,A$it==", five) }, listOf("blink"), true)) })
    }

    private fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    private fun ticks() = compose.onAllNodes(isToggleable()).fetchSemanticsNodes()
    private fun tick(i: Int) = compose.onAllNodes(isToggleable())[i].performScrollTo().performClick()
    private fun take(name: String) = compose.onNode(hasText("Take the face of $name") and hasClickAction()).also { it.performScrollTo() }
    private fun shown(text: String) = compose.onNodeWithText(text, substring = true).assertExists()
    private fun registerOne() { tap("Register Worker One"); tick(0); tick(1); take("Worker One").performClick() }

    @Test
    fun anOutdatedAgreementIsShownAgainAndAcceptedAnew() {
        answers += Enrolled.Refused("agreement_outdated", FaceRegistration.refusal("agreement_outdated", null))
        answers += Enrolled.Done(waiting = true, kind = "first")
        show()
        compose.waitForIdle()
        assertEquals(1, agreementLoads)
        // The server's agreement is now version 4: after the refusal the screen reads it again and the ticks are gone.
        currentAgreement = Agreement("4", "The new agreement, version 4.")
        registerOne()
        shown(FaceRegistration.AGREEMENT_CHANGED)
        assertEquals(2, agreementLoads)
        assertEquals(0, ticks().size)
        tap("Register Worker One")
        shown("The new agreement, version 4.")
        tick(0); tick(1)
        take("Worker One").performClick()
        assertEquals("4", saved.last().args["consent"]!!.let { Regex("\"agreement_version\":\"([^\"]*)\"").find(it)!!.groupValues[1] })
    }

    @Test
    fun neverOnesOwnFace() {
        show()
        shown("Worker One · not registered")
        assertEquals(0, compose.onAllNodesWithText("The Supervisor", substring = true).fetchSemanticsNodes().size)
    }

    @Test
    fun theConsentBelongsToOneNamedWorker_bothTicksNeeded_clearedForTheNext() {
        answers += Enrolled.Done(waiting = true, kind = "first")
        show()
        tap("Register Worker One")
        shown("The agreement for the test.")
        take("Worker One").assertIsNotEnabled()
        tick(0)
        take("Worker One").assertIsNotEnabled()
        tick(1)
        take("Worker One").assertIsEnabled()
        // Another worker started: the ticks are not carried over.
        tap("Register Worker Two")
        assertEquals(2, ticks().size)
        take("Worker Two").assertIsNotEnabled()
        tick(0); tick(1)
        take("Worker Two").performClick()
        val sent = saved.single()
        assertEquals(FaceRegistration.ENROL, sent.method)
        assertEquals("EMP-2", sent.args["employee"])
        assertEquals("true", sent.args["straight_on"])
        shown("Sent. Waiting for the project manager.")
        // After the registration the consent is gone.
        assertEquals(0, ticks().size)
    }

    @Test
    fun sendAgainIsTheSameRequest_aFinalAnswerEndsIt_aNewRegistrationIsANewRequest() {
        answers += Enrolled.TryAgain("The company system is still working on it. Try again in a moment: it is the same request.")
        answers += Enrolled.Done(waiting = false, kind = null)
        answers += Enrolled.Refused("hr_identity_check_needed", FaceRegistration.AFTER_DELETION)
        show()
        registerOne()
        shown("The company system is still working on it.")
        tap("Send again")
        assertEquals(saved[0].args, saved[1].args)
        shown("Registered.")
        assertTrue("nothing is left to send again", unanswered.isEmpty())
        registerOne()
        assertNotEquals(saved[0].args["request_id"], saved[2].args["request_id"])
        // R8: the server's refusal after a delete, said on the screen.
        shown("Only HR or the admin can register it again.")
    }

    @Test
    fun aNewCaptureAfterAnUnansweredSend_isANewRequest() {
        answers += Enrolled.TryAgain("No answer came.")
        answers += Enrolled.Done(waiting = true, kind = "first")
        show()
        registerOne()
        shown("No answer came.")
        // Not "Send again": the worker is captured again (the consent stays ticked for this worker until a final
        // answer), so it is a new request with a new ID.
        take("Worker One").assertIsEnabled().performClick()
        assertNotEquals(saved[0].args["request_id"], saved[1].args["request_id"])
        assertTrue("the older one is given up", unanswered.isEmpty())
        assertEquals(0, compose.onAllNodes(hasText("Send again") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun aReRegistrationIsAskedWithAReason_sendAgainUnderTheSameKey() {
        answers += Enrolled.TryAgain("No answer came.")
        answers += Enrolled.Done(waiting = false, kind = null)
        answers += Enrolled.Done(waiting = false, kind = null)
        show()
        tap("Ask for re-registration")
        compose.onNode(hasSetTextAction()).performTextInput("too short")
        compose.onNode(hasText("Send the request") and hasClickAction()).assertIsNotEnabled()
        compose.onNode(hasSetTextAction()).performTextInput(": the face changed")
        tap("Send the request")
        assertEquals(FaceRegistration.REREGISTRATION, saved[0].method)
        assertEquals("too short: the face changed", saved[0].args["reason"])
        assertEquals(setOf(FaceRegistration.key(FaceRegistration.REREGISTRATION, "EMP-3")), unanswered.keys)
        tap("Send again")
        assertEquals(saved[0].args["request_id"], saved[1].args["request_id"])
        assertTrue("no ID is left behind to replay later", unanswered.isEmpty())
        tap("Ask for re-registration")
        compose.onNode(hasSetTextAction()).performTextInput("The face changed after an injury.")
        tap("Send the request")
        assertNotEquals(saved[0].args["request_id"], saved[2].args["request_id"])
    }

    /** P159: nobody removes a face, HR and the admin included; a replaced and a removed face are said with their date. */
    @Test
    fun noFaceIsRemovedByHand_aReplacedAndARemovedFaceAreSaid() {
        people = People(listOf(
            FacePerson("EMP-3", "Worker Three", WorkerFace.REGISTERED, true, FaceRegistration.REPLACED, java.time.LocalDate.of(2026, 11, 30)),
            FacePerson("EMP-9", "Worker Nine", WorkerFace.NOT_REGISTERED, false, FaceRegistration.REMOVED, java.time.LocalDate.of(2026, 11, 28)),
        ))
        show(hrOrAdmin = true)
        shown("Worker Three · face replaced on 30-Nov-26")
        shown("Worker Nine · face removed on 28-Nov-26: the worker left the company")
        assertEquals(0, compose.onAllNodesWithText("Remove", substring = true).fetchSemanticsNodes().size)
        assertEquals("a removed face is not registered again here", 0, compose.onAllNodesWithText("Register Worker Nine").fetchSemanticsNodes().size)
        assertEquals(0, saved.size)
    }

    @Test
    fun anOlderServersRetiredFaceOff_isSaidWithoutTryAgain() {
        // #218 c27242c1: no face switch; an older server's `face_off` reads plainly, and "Try again" would change nothing.
        people = People(null, off = true)
        show()
        shown(FaceRegistration.FACE_OFF)
        assertEquals(0, compose.onAllNodesWithText("didn't load", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun aListThatCannotBeRead_offersTryAgain_andARefusalIsNeverReadAgainByItself() {
        val clock = com.example.erp.app.Recover.clock
        com.example.erp.app.Recover.reset()
        try {
            people = People(null)
            show()
            shown("Workers didn't load.")
            assertEquals(1, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
            people = People(listOf(FacePerson("EMP-1", "Worker One", WorkerFace.NOT_REGISTERED, true)))
            com.example.erp.app.passNow()
            compose.waitForIdle()
            compose.onAllNodes(hasText("Register Worker One")).fetchSemanticsNodes().let { assertEquals("not read again by a pass", 0, it.size) }
        } finally {
            com.example.erp.app.Recover.reset()
            com.example.erp.app.Recover.clock = clock
        }
    }

    @Test
    fun aListThatCannotBeRead_isReadAgainByItself() {
        val clock = com.example.erp.app.Recover.clock
        com.example.erp.app.Recover.reset()
        try {
            people = People(null, unread = Unread(Why.NO_CONNECTION, retry = true))
            show()
            shown("Workers didn't load.")
            // b42: no tap; the quiet "Try again" shows only after the automatic tries gave up.
            assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
            people = People(listOf(FacePerson("EMP-1", "Worker One", WorkerFace.NOT_REGISTERED, true)))
            com.example.erp.app.passNow()
            compose.waitForIdle()
            shown("Register Worker One")
        } finally {
            com.example.erp.app.Recover.reset()
            com.example.erp.app.Recover.clock = clock
        }
    }

    /**
     * P2 D5: Faces of the team against a server whose start answer is [first], then (after passes) [then]; answers how often
     * it was asked before and after. The face files cannot be inside a computer test, so the page itself says so.
     */
    private fun teamReads(first: com.example.erp.core.Reply, then: com.example.erp.core.Reply): Pair<Int, Int> {
        val clock = com.example.erp.app.Recover.clock
        com.example.erp.app.Recover.reset()
        val asked = java.util.concurrent.atomic.AtomicInteger()
        val reply = java.util.concurrent.atomic.AtomicReference(first)
        val none = com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }
        val server = com.example.erp.app.ServerAttendance(com.example.erp.core.Transport { method, _, _ ->
            if (method == com.example.erp.app.ServerAttendance.BOOTSTRAP) { asked.incrementAndGet(); reply.get() } else com.example.erp.core.Reply.NoConnection("test")
        }, none, com.example.erp.core.Tracer())
        try {
            compose.setContent { com.example.erp.app.FacesScreen(server, everywhere = true, onLeave = {}) }
            compose.waitUntil(30_000) { compose.onAllNodesWithText(FaceKit.NOT_HERE).fetchSemanticsNodes().isNotEmpty() }
            val before = asked.get()
            reply.set(then)
            repeat(3) { com.example.erp.app.passNow(); compose.waitForIdle(); Thread.sleep(200); compose.waitForIdle() }
            return before to asked.get()
        } finally {
            com.example.erp.app.Recover.reset()
            com.example.erp.app.Recover.clock = clock
        }
    }

    private val startAnswer = com.example.erp.core.Reply.Answer(200, fields = mapOf("user" to "hr@example.com", "employee" to "EMP-HR", "sites" to "[]"))

    @Test
    fun theTeamIsReadAgainWhenTheConnectionReturns_andThenNoMore() =
        assertEquals(1 to 2, teamReads(com.example.erp.core.Reply.NoConnection("no signal"), startAnswer))

    @Test
    fun aTeamThatWasReadIsNotReadAgain() = assertEquals(1 to 1, teamReads(startAnswer, startAnswer))

    @Test
    fun aRefusedTeamIsNotReadByItself() =
        assertEquals(1 to 1, teamReads(com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "not_allowed")), startAnswer))

    private val calls = java.util.concurrent.CopyOnWriteArrayList<String>()
    private val written = java.util.concurrent.CopyOnWriteArrayList<String>()
    @Volatile private var agreementRead: com.example.erp.core.Reply = com.example.erp.core.Reply.NoConnection("test")
    /** Set: the agreement's answer waits until the test lets it go. */
    @Volatile private var agreementHang: java.util.concurrent.CountDownLatch? = null
    private val start = java.util.concurrent.atomic.AtomicReference<com.example.erp.core.Reply>()

    /** Faces of the team with the real reading of the team and the real page, only without the face files; `face_sites` and `face_people` always answer. */
    private fun faces(test: () -> Unit) {
        val clock = com.example.erp.app.Recover.clock
        com.example.erp.app.Recover.reset()
        val server = com.example.erp.app.ServerAttendance(com.example.erp.core.Transport { method, _, _ ->
            calls += method
            when (method) {
                com.example.erp.app.ServerAttendance.BOOTSTRAP -> start.get()
                FaceRegistration.AGREEMENT -> { agreementHang?.await(30, java.util.concurrent.TimeUnit.SECONDS); agreementRead }
                FaceRegistration.SITES -> com.example.erp.core.Reply.Answer(200, fields = mapOf("sites" to """[{"name": "S1"}, {"name": "S2"}]"""))
                FaceRegistration.PEOPLE -> com.example.erp.core.Reply.Answer(200, fields = mapOf("workers" to
                    """[{"employee": "EMP-1", "employee_name": "Worker One", "face_state": "none", "may_enrol": true}, {"employee": "EMP-HR", "employee_name": "Own Row", "face_state": "none", "may_enrol": true}]"""))
                else -> com.example.erp.core.Reply.NoConnection("test")
            }
        }, com.example.erp.core.Transport { method, _, _ -> written += method; com.example.erp.core.Reply.NoConnection("test") }, com.example.erp.core.Tracer())
        try {
            compose.setContent {
                com.example.erp.app.FacesScreen(server, everywhere = true, onLeave = {}, page = { online, me, registrar ->
                    ServerFaceRegister(online, {}, me, registrar, true, status = null, broken = null, unanswered = unanswered, capture = { employee, _ -> written += "capture $employee" })
                })
            }
            test()
        } finally {
            com.example.erp.app.Recover.reset()
            com.example.erp.app.Recover.clock = clock
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun gone(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun asked(method: String) = calls.count { it == method }
    private val teamRead = com.example.erp.core.Reply.Answer(200, fields = mapOf("user" to "hr@example.com", "employee" to "EMP-HR",
        "sites" to """[{"name": "S1", "label": "Site One", "may_register": true, "assets": [], "shifts": []}]"""))

    /** P2 D5: a team that was not read is said as such, never as an empty list; no worker is asked for, taken, saved or sent. Read by itself later, each site is asked once. */
    @Test
    fun whileTheTeamIsUnreadNobodyIsListedAndNothingCanBeSent() {
        start.set(com.example.erp.core.Reply.NoConnection("no signal"))
        // A save without a final answer from before: "Send again" stands at its worker's row only.
        unanswered[FaceRegistration.key(FaceRegistration.ENROL, "EMP-1")] = Unanswered(FaceRegistration.ENROL, "EMP-1", emptyMap())
        faces {
            waitFor(FaceRegistration.NO_WORKERS)
            repeat(2) { com.example.erp.app.passNow(); compose.waitForIdle(); Thread.sleep(200); compose.waitForIdle() }
            waitFor(FaceRegistration.NO_WORKERS)
            for (text in listOf("Nobody is on the list", "Worker One", "Own Row", "Register ", "Take the face", "Send again", "Send the request")) gone(text)
            assertEquals(listOf(0, 0), listOf(asked(FaceRegistration.SITES), asked(FaceRegistration.PEOPLE)))
            assertTrue(written.isEmpty())
            start.set(teamRead)
            com.example.erp.app.passNow()
            waitFor("Register Worker One")
            waitFor("Send again")
            gone("Own Row")
            assertEquals("one site, asked once", listOf(0, 1), listOf(asked(FaceRegistration.SITES), asked(FaceRegistration.PEOPLE)))
        }
    }

    /** The sentences of the page, one below the other. */
    private fun page(): String = compose.onAllNodes(androidx.compose.ui.test.SemanticsMatcher.keyIsDefined(androidx.compose.ui.semantics.SemanticsProperties.Text)).fetchSemanticsNodes()
        .joinToString("\n") { node -> node.config[androidx.compose.ui.semantics.SemanticsProperties.Text].joinToString(" ") { it.text } }
    private fun times(text: String) = page().split(text).size - 1

    /** The owner's agent, 28 Dec 2026: without a connection the reason stands once, for the workers and the agreement together. */
    @Test
    fun withoutAConnectionTheReasonStandsOnce() {
        start.set(com.example.erp.core.Reply.NoConnection("no signal"))
        faces {
            waitFor("Workers didn't load. Agreement didn't load. Check your connection.")
            for (text in listOf(FaceRegistration.NO_WORKERS, FaceRegistration.NO_AGREEMENT, "Check your connection.", "onnection"))
                assertEquals(text, 1, times(text))
            assertEquals("the app reads it again by itself", 0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
            fun reads() = listOf(asked(com.example.erp.app.ServerAttendance.BOOTSTRAP), asked(FaceRegistration.AGREEMENT))
            assertEquals(listOf(1, 1), reads())
            com.example.erp.app.passNow()
            compose.waitUntil(30_000) { reads().all { it >= 2 } }
            repeat(3) { compose.waitForIdle(); Thread.sleep(100) } // time for a reading too many
            assertEquals("each once for one pass", listOf(2, 2), reads())
        }
    }

    /** The same day: a refusal and a fault of the server say their own reason, never that a connection is needed; only the fault is read again by itself. */
    @Test
    fun aRefusedOrFailedTeamSaysItsOwnReason() {
        agreementRead = com.example.erp.core.Reply.Answer(200, fields = mapOf("version" to "v1", "texts" to """{"English": "The agreement."}"""))
        start.set(com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "not_allowed")))
        faces {
            waitFor("${FaceRegistration.NO_WORKERS} ${Why.NOT_ALLOWED.sentence}")
            for (text in listOf("onnection", "with signal", "Trying...")) assertEquals(text, 0, times(text))
            repeat(2) { com.example.erp.app.passNow(); compose.waitForIdle(); Thread.sleep(200); compose.waitForIdle() }
            assertEquals("a refusal is not read by itself", 1, asked(com.example.erp.app.ServerAttendance.BOOTSTRAP))
            start.set(com.example.erp.core.Reply.Answer(500))
            tap("Try again")
            waitFor("Workers didn't load. Trying...")
            assertEquals(0, times("onnection"))
            assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
            // A minute of failing: the app's own tries slowed down. Locked meanwhile, so nothing is read by it.
            compose.runOnIdle {
                val from = com.example.erp.app.Recover.clock()
                for (after in listOf(0L, 30_000L, 60_000L)) {
                    com.example.erp.app.Recover.clock = { from + after }
                    com.example.erp.app.Recover.tick(open = false)
                }
                androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
            }
            waitFor("Try again")
            assertEquals("the app's own tries slowed down", 0, times("Trying..."))
            assertEquals(1, times(FaceRegistration.NO_WORKERS))
            start.set(teamRead)
            com.example.erp.app.passNow()
            waitFor("Register Worker One")
        }
    }

    /** A refused agreement beside workers that were read: its own reason, without the advice about signal. */
    @Test
    fun aRefusedAgreementSaysItsOwnReason() {
        agreementRead = com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "face_part_not_granted"))
        start.set(teamRead)
        faces {
            waitFor("Register Worker One")
            waitFor("${FaceRegistration.NO_AGREEMENT} ${Why.NOT_ALLOWED.sentence}")
            for (text in listOf("onnection", "with signal", "Trying...")) assertEquals(text, 0, times(text))
            agreementRead = com.example.erp.core.Reply.Answer(200, fields = mapOf("version" to "v1", "texts" to """{"English": "The agreement."}"""))
            assertEquals(1, asked(FaceRegistration.AGREEMENT))
            tap("Try again")
            compose.waitUntil(30_000) { asked(FaceRegistration.AGREEMENT) == 2 && times(FaceRegistration.NO_AGREEMENT) == 0 }
            tap("Register Worker One")
            waitFor("The agreement.") // what the second reading brought
            assertEquals(2, asked(FaceRegistration.AGREEMENT))
        }
    }

    /** The workers refused, the agreement without a connection: two cards, each with its own reason once. */
    @Test
    fun twoDifferentReasonsStandInTwoCards() {
        start.set(com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "not_allowed")))
        faces {
            waitFor("${FaceRegistration.NO_WORKERS} ${Why.NOT_ALLOWED.sentence}")
            waitFor("Agreement didn't load. Check your connection.")
            for (text in listOf(FaceRegistration.NO_WORKERS, FaceRegistration.NO_AGREEMENT, Why.NOT_ALLOWED.sentence, "Check your connection."))
                assertEquals(text, 1, times(text))
            assertEquals("the refusal's button only", 1, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        }
    }

    /** A worker's open "Register" row without the agreement: nothing said while it is read; after a failure the row says it too, the reason stands once, in the card. Never a tick or a photo. */
    @Test
    fun anOpenRegisterRowSaysThatTheAgreementFailedButNotWhileItIsRead() {
        val hang = java.util.concurrent.CountDownLatch(1)
        agreementHang = hang
        agreementRead = com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        start.set(teamRead)
        fun nothingToTake() {
            waitFor("Registering Worker One")
            assertEquals(0, ticks().size)
            gone("Take the face")
        }
        try {
            faces {
                waitFor("Register Worker One")
                tap("Register Worker One")
                nothingToTake()
                assertEquals("still being read: not a failure", 0, times(FaceRegistration.NO_AGREEMENT))
                hang.countDown()
                waitFor("${FaceRegistration.NO_AGREEMENT} ${Why.NOT_ALLOWED.sentence}")
                nothingToTake()
                assertEquals("the card and the row", 2, times(FaceRegistration.NO_AGREEMENT))
                assertEquals("the reason once, in the card", 1, times(Why.NOT_ALLOWED.sentence))
                assertTrue(written.isEmpty())
            }
        } finally {
            hang.countDown()
        }
    }

    /** P2 D5: a refused team is not read by itself; the page's "Try again" reads the team, not only the workers. */
    @Test
    fun tryAgainAfterARefusedTeamReadsTheTeam() {
        start.set(com.example.erp.core.Reply.Answer(403, fields = mapOf("code" to "not_allowed")))
        faces {
            waitFor(FaceRegistration.NO_WORKERS)
            repeat(2) { tap("Try again"); compose.waitForIdle(); waitFor(FaceRegistration.NO_WORKERS) }
            assertEquals(3, asked(com.example.erp.app.ServerAttendance.BOOTSTRAP))
            start.set(teamRead)
            tap("Try again")
            waitFor("Register Worker One")
        }
    }

    /** Second review, blocking 2: `face_people`'s removed[] arrives as JSON text through the real connection's reading. */
    @Test
    fun removedComesThroughTheConnection() {
        val reader = com.example.erp.core.Transport { method, _, _ ->
            if (method == FaceRegistration.PEOPLE) com.example.erp.core.Reply.Answer(200, fields = mapOf(
                "workers" to """[{"employee": "EMP-1", "employee_name": "Worker One", "face_state": "registered", "may_enrol": true, "face_event": "replaced", "face_event_at": "2026-11-30 10:00:00"}]""",
                "removed" to """[{"employee": "EMP-9", "employee_name": "Worker Nine", "site": "S1", "face_state": "none", "face_event": "removed", "code": "employment_ended", "face_event_at": "2026-11-28 09:00:00"}]""",
            )) else com.example.erp.core.Reply.NoConnection("test")
        }
        val server = com.example.erp.app.ServerAttendance(reader, com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, com.example.erp.core.Tracer())
        val got = server.facePeople(listOf("S1"), "EMP-SUP").list!!
        assertEquals(listOf("face replaced on 30-Nov-26", "face removed on 28-Nov-26: the worker left the company"), got.map(FaceRegistration::stateWords))
    }

    /**
     * M3: a re-registration from My team through the real ServerAttendance: the same request ID after no answer (kept
     * in the store that outlives the screen), a new one after a final answer (taken or refused), or another reason.
     */
    @Test
    fun aReRegistrationKeepsItsRequestIdUntilAFinalAnswer() {
        val replies = ArrayDeque(listOf<com.example.erp.core.Reply>(
            com.example.erp.core.Reply.NoConnection("no signal"),
            com.example.erp.core.Reply.Answer(200, fields = mapOf("request" to "FRR-1", "state" to "Open")),
            com.example.erp.core.Reply.Answer(417, "Two more failed checks are needed.", mapOf("code" to "reregistration_not_open")),
            com.example.erp.core.Reply.Answer(200, fields = mapOf("request" to "FRR-2", "state" to "Open")),
        ))
        val ids = mutableListOf<String?>()
        val writer = com.example.erp.core.Transport { _, args, _ -> ids += args["request_id"]; replies.removeFirst() }
        val server = com.example.erp.app.ServerAttendance(com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, writer, com.example.erp.core.Tracer())
        val store = mutableMapOf<String, Unanswered>()
        val reason = "Failed again and again"
        server.askReregistration("EMP-1", reason, store)
        assertEquals("kept for the same request", 1, store.size)
        assertEquals(FaceRegistration.REREGISTRATION_ASKED, server.askReregistration("EMP-1", reason, store))
        assertEquals("no answer, then the same request", ids[0], ids[1])
        assertEquals(0, store.size)
        // M2: the server's own sentence, with its counts.
        assertEquals("Two more failed checks are needed.", server.askReregistration("EMP-1", reason, store))
        assertNotEquals("a final answer: a new request", ids[1], ids[2])
        server.askReregistration("EMP-1", reason, store)
        assertNotEquals("after a refusal: a new request", ids[2], ids[3])
    }

    /** No answer, then a refusal, then taken, for the same worker and reason: the refusal ends the request. */
    @Test
    fun aRefusalAfterNoAnswerEndsTheRequest_theNextIsNew() {
        val replies = ArrayDeque(listOf<com.example.erp.core.Reply>(
            com.example.erp.core.Reply.NoConnection("no signal"),
            com.example.erp.core.Reply.Answer(417, "Two more failed checks are needed.", mapOf("code" to "reregistration_not_open")),
            com.example.erp.core.Reply.Answer(200, fields = mapOf("request" to "FRR-1", "state" to "Open")),
        ))
        val ids = mutableListOf<String?>()
        val writer = com.example.erp.core.Transport { _, args, _ -> ids += args["request_id"]; replies.removeFirst() }
        val server = com.example.erp.app.ServerAttendance(com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, writer, com.example.erp.core.Tracer())
        val store = mutableMapOf<String, Unanswered>()
        val reason = "Failed again and again"
        server.askReregistration("EMP-1", reason, store)
        server.askReregistration("EMP-1", reason, store)
        assertEquals("no answer, then the same request", ids[0], ids[1])
        assertEquals("the refusal is final: nothing kept", 0, store.size)
        assertEquals(FaceRegistration.REREGISTRATION_ASKED, server.askReregistration("EMP-1", reason, store))
        assertNotEquals("a new request after the refusal", ids[1], ids[2])
    }

    /** A different reason after an unanswered request is a new request, never the old ID with new words. */
    @Test
    fun anotherReasonAfterNoAnswer_isANewRequest() {
        val ids = mutableListOf<String?>()
        val writer = com.example.erp.core.Transport { _, args, _ -> ids += args["request_id"]; com.example.erp.core.Reply.NoConnection("no signal") }
        val server = com.example.erp.app.ServerAttendance(com.example.erp.core.Transport { _, _, _ -> com.example.erp.core.Reply.NoConnection("test") }, writer, com.example.erp.core.Tracer())
        val store = mutableMapOf<String, Unanswered>()
        server.askReregistration("EMP-1", "Failed again and again", store)
        server.askReregistration("EMP-1", "The worker grew a beard", store)
        assertNotEquals(ids[0], ids[1])
        assertEquals("The worker grew a beard", store.values.single().args["reason"])
    }
}
