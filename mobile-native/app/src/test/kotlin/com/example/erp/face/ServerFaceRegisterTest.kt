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
        agreement = { done -> agreementLoads++; done(currentAgreement, false) },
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
        shown("Worker Three · face replaced on 30 Nov 2026")
        shown("Worker Nine · face removed on 28 Nov 2026: the worker left the company")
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
        assertEquals(0, compose.onAllNodesWithText("could not be loaded", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun aListThatCannotBeRead_offersTryAgain_andARefusalIsNeverReadAgainByItself() {
        val clock = com.example.erp.app.Recover.clock
        com.example.erp.app.Recover.reset()
        try {
            people = People(null)
            show()
            shown("The workers could not be loaded.")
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
            people = People(null, retry = true)
            show()
            shown("The workers could not be loaded.")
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
        assertEquals(listOf("face replaced on 30 Nov 2026", "face removed on 28 Nov 2026: the worker left the company"), got.map(FaceRegistration::stateWords))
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
