package com.example.erp.face

import com.example.erp.app.CaptureRun
import com.example.erp.app.FaceIdentifier
import com.example.erp.core.Capture
import com.example.erp.core.CaptureStep
import com.example.erp.core.FaceMark
import com.example.erp.core.FaceOutcome
import com.example.erp.core.FacePicks
import com.example.erp.core.Identified
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The team's part of a capture (FaceCheck's `TeamCheck`), against a stand-in for `face_identify` that records what it
 * was sent and answers when told: what goes to the server, what the answer does to the session, and late answers.
 */
class TeamCheckTest {
    private class Sent(val attemptId: String, val employee: String?, val sessionAttempts: List<String>, val answer: (Identified) -> Unit)

    private val sent = mutableListOf<Sent>()
    private val server = FaceIdentifier { _, _, attemptId, employee, attempts, done -> sent += Sent(attemptId, employee, attempts, done) }
    private val after = 5
    private val bands = { n: Int -> FacePicks.decide(true, null, "W1", false, 0.40, 0, 5, 0.30, n, after) }

    private fun run(withServer: Boolean = true) = CaptureRun().also { it.site = "SITE-A"; it.server = server.takeIf { withServer } }

    @Test
    fun theAttemptIdSent_isTheOneOnTheMatchedMark_andTheSessionTakesTheStep() {
        val run = run()
        run.session = Capture("W1", listOf("x1", "x2"))
        var got: CaptureStep? = null
        val check = TeamCheck(run, "W1")
        assertTrue(check.capture("data:x", null, true, after, bands) { step, _ -> got = step })
        val call = sent.single()
        assertEquals(check.attempt, call.attemptId)
        assertNull("a capture names nobody", call.employee)
        call.answer(Identified.Match("W1"))
        assertEquals(FaceMark(FaceMark.MATCHED, attemptId = check.attempt), got!!.mark)
        assertSame(got!!.session, run.session)
        assertEquals("a recognition ends the run", Capture("W1"), run.session)
    }

    @Test
    fun aFailedCheckIsCountedByItsOwnId_andAPickSendsTheWorkerAndTheSession() {
        val run = run()
        run.session = Capture(null, listOf("a1", "a2", "a3", "a4"))
        val check = TeamCheck(run, null)
        var step: CaptureStep? = null
        check.capture("data:x", null, true, after, bands) { s, _ -> step = s }
        sent.single().answer(Identified.NoMatch)
        assertEquals(FaceOutcome.FAILED_CHECK, step!!.decision.outcome)
        assertEquals(listOf("a1", "a2", "a3", "a4", check.attempt), run.session.failedAttempts)
        // The pick: its own attempt ID, the worker, and the session's five failed checks.
        var picked: CaptureStep? = null
        assertTrue(check.pick("data:x", null, "W7") { picked = it })
        val pick = sent.last()
        assertEquals("W7", pick.employee)
        assertEquals(run.session.failedAttempts, pick.sessionAttempts)
        assertFalse("the pick is not one of the failed checks", pick.attemptId in pick.sessionAttempts)
        pick.answer(Identified.Pick(accepted = true, otherWorker = false))
        assertEquals(FaceMark(FaceMark.PICKED, sessionAttempts = run.session.failedAttempts), picked!!.mark)
    }

    @Test
    fun aLateAnswer_neverLandsInTheNextWorkersSession() {
        val run = run()
        val first = TeamCheck(run, "W1")
        var landed = false
        first.capture("data:x", null, true, after, bands) { _, _ -> landed = true }
        // Back, then the next worker opened before the answer came.
        run.session = Capture("W2")
        val next = run.session
        sent.single().answer(Identified.NoMatch)
        assertFalse(landed)
        assertSame(next, run.session)
        assertEquals(emptyList<String>(), run.session.failedAttempts)
    }

    @Test
    fun anAnswerAfterTheCaptureClosed_changesNothing() {
        val run = run()
        val check = TeamCheck(run, "W1")
        var landed = false
        check.capture("data:x", null, true, after, bands) { _, _ -> landed = true }
        val before = run.session
        check.gone = true // Back, Again or the screen left
        sent.single().answer(Identified.NoMatch)
        assertFalse(landed)
        assertSame(before, run.session)
    }

    @Test
    fun anotherWorkerThanTheSessions_startsANewSession() {
        val run = run()
        run.session = Capture("W1", listOf("a1"))
        TeamCheck(run, "W2").capture("data:x", null, true, after, bands) { _, _ -> }
        assertEquals(Capture("W2"), run.session)
    }

    @Test
    fun i10_withoutTheServerPath_nothingIsSent() {
        val check = TeamCheck(run(withServer = false), "W1")
        assertFalse(check.wired)
        assertFalse(check.capture("data:x", null, true, after, bands) { _, _ -> })
        assertFalse(check.pick("data:x", null, "W1") { })
        assertEquals(0, sent.size)
    }

    // ---------- without signal (X1-X4 of core TeamOffline.kt): the faces held on this phone answer ----------

    private val limits = com.example.erp.core.FaceLimits(0.45, 0.05, 0.3, 0.8, 0.3, 3, 7, 1, 10, 5, 5, 3, 2, 7, 120, 120)
    private fun face(i: Int) = FloatArray(512).also { it[i] = 1f }
    private fun offline() = CaptureRun().also {
        it.site = "SITE-A"
        it.phone = com.example.erp.core.HeldMatch(mapOf("W1" to listOf(face(1)), "W2" to listOf(face(2))), listOf(face(9)), limits, "model-1")
    }

    @Test
    fun withoutSignal_thePhoneRecognises_withItsScore_andAFailedCheckKeepsItsTime() {
        val run = offline()
        val check = TeamCheck(run, null)
        assertTrue(check.wired)
        var got: Pair<CaptureStep, String?>? = null
        assertTrue(check.capture("data:x", face(1), true, after, bands) { step, who -> got = step to who })
        assertEquals("W1", got!!.second)
        assertEquals(FaceMark(FaceMark.MATCHED, attemptId = check.attempt, score = 1.0), got!!.first.mark)
        assertTrue("nothing went to the server", sent.isEmpty())
        // A face nobody's: a failed check, with its time for the hand mark's attempts.
        val again = TeamCheck(run, null)
        again.capture("data:x", face(3), true, after, bands) { step, _ -> got = step to null }
        assertEquals(FaceOutcome.FAILED_CHECK, got!!.first.decision.outcome)
        assertTrue(again.attempt in run.failedAt)
        // Not a live face: not recognised (X5).
        TeamCheck(run, null).capture("data:x", face(1), false, after, bands) { step, _ -> got = step to null }
        assertEquals(FaceOutcome.FAILED_CHECK, got!!.first.decision.outcome)
    }

    @Test
    fun withoutSignal_aPickIsJudgedOnThePhone() {
        val run = offline()
        run.session = Capture(null, listOf("a1", "a2", "a3", "a4", "a5"))
        var picked: CaptureStep? = null
        assertTrue(TeamCheck(run, null).pick("data:x", face(2), "W1") { picked = it })
        assertFalse("another worker recognised: not accepted", picked!!.mark != null)
        assertTrue(sent.isEmpty())
    }
}
