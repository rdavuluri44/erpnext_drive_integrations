package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in FaceIdentify.kt (I rows): how each capture counts and what mark it makes. */
class FaceIdentifyTest {
    private val after = AppSettings.FAILED_CHECKS_MARK_BY_HAND.default

    /** The phone's own bands for a hand mark of the worker opened, as `FacePicks.decide` gives them (a resemblance). */
    private val resembles = { n: Int -> FacePicks.decide(true, null, "W1", false, 0.40, 0, 5, 0.30, n, after) }

    private fun capture(session: Capture, id: String, answer: Identified, who: String? = "W1") = TeamCapture.capture(session, id, who, answer, after, resembles)

    @Test
    fun i01AServerMatchIsTheMarkByFace() {
        val step = capture(Capture("W1", listOf("a1", "a2")), "a3", Identified.Match("W1"))
        assertEquals(FaceOutcome.ACCEPTED, step.decision.outcome)
        assertEquals(FaceMark(FaceMark.MATCHED, attemptId = "a3"), step.mark)
        // Only the session's run of failed checks ends.
        assertEquals(Capture("W1"), step.session)
        // Marking by face: anyone the person records.
        assertEquals(FaceMark(FaceMark.MATCHED, attemptId = "b1"), capture(Capture(), "b1", Identified.Match("W7"), who = null).mark)
    }

    @Test
    fun i02AnotherWorkerMatched_isNotAccepted() {
        val step = capture(Capture("W1", listOf("a1")), "a2", Identified.Match("W2"))
        assertEquals(FaceOutcome.TO_PM_AND_HR, step.decision.outcome)
        assertNull(step.mark)
        assertEquals("not a failed check", listOf("a1"), step.session.failedAttempts)
    }

    @Test
    fun i03NobodyRecognised_isOneFailedCheck_countedOnceByItsId() {
        var session = Capture("W1")
        for (n in 1 until after) {
            val step = capture(session, "a$n", Identified.NoMatch)
            assertEquals(FaceOutcome.FAILED_CHECK, step.decision.outcome)
            assertTrue(step.decision.words, "($n so far)" in step.decision.words)
            assertNull(step.mark)
            session = step.session
        }
        // The same capture answered twice (a resend) is still one check: no double count.
        assertEquals(session, capture(session, "a${after - 1}", Identified.NoMatch).session)
        assertEquals(after - 1, session.failedAttempts.size)
    }

    @Test
    fun i04TheFifthFailedCheck_opensHandMarkingWithItsOwnPhoto() {
        val four = Capture("W1", (1 until after).map { "a$it" })
        // The worker opened: the phone's bands make it a hand mark `by_hand`, carrying the five IDs.
        val step = capture(four, "a$after", Identified.NoMatch)
        assertEquals(FaceOutcome.HAND_MARK, step.decision.outcome)
        assertEquals(FaceMark(FaceMark.BY_HAND, sessionAttempts = (1..after).map { "a$it" }), step.mark)
        // Marking by face: no mark yet, the names come next; the session holds the five.
        val byFace = capture(Capture(null, four.failedAttempts), "a$after", Identified.NoMatch, who = null)
        assertEquals(FaceOutcome.FAILED_CHECK, byFace.decision.outcome)
        assertNull(byFace.mark)
        assertTrue(byFace.session.handMarkOpen(after))
    }

    @Test
    fun i05AnAcceptedPick_isAHandMarkPicked() {
        val five = Capture(null, (1..after).map { "a$it" })
        val step = TeamCapture.pick(five, Identified.Pick(accepted = true, otherWorker = false))
        assertEquals(FaceOutcome.HAND_MARK, step.decision.outcome)
        assertTrue(step.decision.handMark)
        assertEquals(FaceMark(FaceMark.PICKED, sessionAttempts = five.failedAttempts), step.mark)
    }

    @Test
    fun i06APickBlocked_isAHandMarkByHand_neverPicked() {
        val five = Capture(null, (1..after).map { "a$it" })
        val step = TeamCapture.pick(five, Identified.Refused("pick_blocked", "x"))
        assertEquals(FaceOutcome.BLOCKED_BY_HAND, step.decision.outcome)
        assertEquals(FaceMark.BY_HAND, step.mark?.chosenBy)
        assertEquals(five.failedAttempts, step.mark?.sessionAttempts)
    }

    @Test
    fun i07APickNotAccepted_goesToThePm() {
        val five = Capture(null, (1..after).map { "a$it" })
        assertEquals(FaceOutcome.TO_PM, TeamCapture.pick(five, Identified.Pick(false, false)).decision.outcome)
        assertEquals(FaceOutcome.TO_PM_AND_HR, TeamCapture.pick(five, Identified.Pick(false, true)).decision.outcome)
        assertNull(TeamCapture.pick(five, Identified.Pick(false, false)).mark)
    }

    @Test
    fun i08ARefusal_countsNothingAndOpensNothing() {
        val session = Capture("W1", listOf("a1"))
        for (code in listOf("limit_reached", "mark_by_hand_not_open", "not_your_worker")) {
            val step = capture(session, "a2", Identified.Refused(code, "The server's words."))
            assertEquals(code, FaceOutcome.TAKE_AGAIN, step.decision.outcome)
            assertEquals(code, session, step.session)
            assertNull(step.mark)
        }
        assertEquals(Attendance.refusal("limit_reached", "x").sentence, capture(session, "a2", Identified.Refused("limit_reached", "x")).decision.words)
        assertEquals(FaceOutcome.TAKE_AGAIN, TeamCapture.pick(session, Identified.Refused("mark_by_hand_not_open", "x")).decision.outcome)
    }

    @Test
    fun i09NoConnection_countsNothing() {
        val session = Capture("W1", listOf("a1"))
        val step = capture(session, "a2", Identified.NoConnection)
        assertEquals(FaceOutcome.TAKE_AGAIN, step.decision.outcome)
        assertEquals(session, step.session)
        // An answer that cannot be read is no answer.
        assertEquals(Identified.NoConnection, FaceIdentify.read(Reply.Answer(200, fields = mapOf("decision" to "maybe")), picked = false))
        assertEquals(Identified.NoConnection, FaceIdentify.read(Reply.NoConnection("x"), picked = false))
    }

    @Test
    fun i10NotWired_saysSo() = assertEquals("Face marking is not set up on this phone yet. Ask your admin.", FaceIdentify.NOT_CONNECTED)

    @Test
    fun i11TheCallCarriesTheLastFiftyAttempts() {
        val many = (1..60).map { "attempt-$it" }
        val args = FaceIdentify.args("SITE-A", "data:x", "attempt-pick", "W1", many)
        assertEquals("attempt-pick", args["attempt_id"])
        assertTrue(args["session_attempts"]!!.startsWith("[\"attempt-11\","))
        assertTrue(args["session_attempts"]!!.endsWith("\"attempt-60\"]"))
        // A capture without a pick sends no session and no employee.
        val plain = FaceIdentify.args("SITE-A", "data:x", "attempt-1")
        assertFalse("session_attempts" in plain || "employee" in plain)
        // The saved mark keeps the last 50 as well.
        val fields = Attendance.markFields("SITE-A", "SHIFT", TeamWorker("W1", "Worker One", canCapture = true), MarkForm(present = true),
            PlaceRead.Fix(1.0, 2.0, 3.0, java.time.LocalDateTime.of(2026, 12, 1, 9, 0)), "data:x", "req-000000000000001", "cap-000000000000001", 0,
            FaceMark(FaceMark.PICKED, sessionAttempts = many))
        assertEquals(many.takeLast(50), fields["session_attempts"])
    }

    @Test
    fun theAnswerIsRead() {
        assertEquals(Identified.Match("W1"), FaceIdentify.read(Reply.Answer(200, fields = mapOf("decision" to "match", "employee" to "W1")), picked = false))
        assertEquals(Identified.NoMatch, FaceIdentify.read(Reply.Answer(200, fields = mapOf("decision" to "uncertain")), picked = false))
        assertEquals(Identified.Pick(true, false), FaceIdentify.read(Reply.Answer(200, fields = mapOf("pick" to "{\"employee\":\"W1\",\"outcome\":\"resembles\",\"accepted\": true}")), picked = true))
        assertEquals(Identified.Pick(false, true), FaceIdentify.read(Reply.Answer(200, fields = mapOf("pick" to "{\"outcome\":\"other_worker\",\"accepted\":false}")), picked = true))
        assertEquals(Identified.Refused("limit_reached", "Too many."), FaceIdentify.read(Reply.Answer(429, "Too many.", mapOf("code" to "limit_reached")), picked = false))
    }
}
