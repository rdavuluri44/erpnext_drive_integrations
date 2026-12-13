package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Requests.kt (Q rows). Answers shaped as the connection hands them on: text. */
class RequestsTest {
    private val id = "0123456789abcdef-req"

    /** A server that answers every call with [status] and [fields], as `HttpTransport` hands an answer on. */
    private fun saver(status: Int, vararg fields: Pair<String, String?>) = Saver(Tracer(), Transport { _, _, _ -> Reply.Answer(status, "The server's own words.", mapOf(*fields)) })

    @Test
    fun q1_aRepeatIsTheFirstAnswerSavedOnce() {
        val result = saver(200, "name" to "FAE-1", "request_id" to id, "repeated" to "true").save(id, "Check in", Attendance.CHECK_IN, mapOf("payload" to "{}"))
        assertEquals(Outcome.SAVED, result.outcome)
        assertEquals(SAVED_BEFORE, result.sentence)
        assertEquals("FAE-1", result.fields["name"])
        assertTrue(result.trace.marks.single { it.point == Point.SERVER }.note.contains("the first answer"))
        // A first answer is not a repeat.
        assertEquals("Saved.", saver(200, "name" to "FAE-1", "request_id" to id).save(id, "Check in", Attendance.CHECK_IN, emptyMap()).sentence)
        assertFalse(Requests.repeated(mapOf("repeated" to "false")))
    }

    @Test
    fun q2_anIdOfOtherContentIsRefusedPlainlyAndSpent() {
        val result = saver(417, "code" to "request_id_mismatch").save(id, "Check in", Attendance.CHECK_IN, emptyMap())
        assertEquals(Outcome.REFUSED, result.outcome)
        assertEquals("the app's words, never the server's", Requests.sentence("request_id_mismatch"), result.sentence)
        assertTrue(Requests.newIdNeeded("request_id_mismatch"))
        assertEquals(Requests.sentence("request_id_mismatch"), Attendance.refusal("request_id_mismatch", "x").sentence)
        assertEquals(Requests.sentence("request_id_mismatch"), FaceRegistration.refusal("request_id_mismatch", "x"))
    }

    @Test
    fun q3_aWriteWithoutItsIdSaysUpdateTheApp() {
        val sentence = saver(417, "code" to "request_id_needed").save(id, "Check in", Attendance.CHECK_IN, emptyMap()).sentence
        assertTrue(sentence, sentence.endsWith("Update the app."))
        assertFalse(Requests.newIdNeeded("request_id_needed"))
    }

    @Test
    fun q4_aPickWithoutItsAttemptSaysTakeTheFaceCheckAgain() {
        assertEquals(Requests.sentence("attempt_id_needed"), Attendance.refusal("attempt_id_needed", "x").sentence)
        assertTrue(Requests.sentence("attempt_id_needed")!!.endsWith("Take the face check again."))
    }

    @Test
    fun q5_anIdUsedBySomeoneElseIsSpent() {
        assertTrue(Requests.newIdNeeded("request_id_used"))
        assertEquals(Requests.sentence("request_id_used"), Attendance.refusal("request_id_used", "x").sentence)
        assertFalse("any other refusal keeps the ID for the corrected request", Requests.newIdNeeded("outside_fence"))
        assertNull(Requests.sentence("outside_fence"))
    }

    @Test
    fun q6_stillRunningIsTheSameIdAgain() {
        val result = saver(409, "code" to "in_progress").save(id, "Check in", Attendance.CHECK_IN, emptyMap())
        assertEquals(Requests.sentence("in_progress"), result.sentence)
        assertFalse(Requests.newIdNeeded("in_progress"))
    }

    private fun status(vararg fields: Pair<String, String?>) = Requests.status(Reply.Answer(200, fields = mapOf(*fields)))

    @Test
    fun q7_doneTakesTheFirstAnswer() {
        val done = status("request_id" to id, "received" to "true", "state" to "done", "keep_days" to "120", "found" to "[]")!!
        assertEquals(RequestStatus(true, RequestProgress.DONE, 120), done)
        assertEquals(NextStep.TAKE_THE_FIRST_ANSWER, done.next)
    }

    @Test
    fun q8_inProgressAsksAgainLater() {
        assertEquals(NextStep.ASK_AGAIN_LATER, status("received" to "true", "state" to "in_progress", "keep_days" to "90")!!.next)
    }

    @Test
    fun q9_notReceivedSendsTheSameCallAgain() {
        val none = status("received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]")!!
        assertFalse(none.received)
        assertEquals(NextStep.SEND_AGAIN_UNCHANGED, none.next)
        assertEquals(mapOf("request_id" to id), Requests.statusArgs(id))
    }

    /** S2 / RS-1 (10 Dec 2026): a call lost on the server answers `in_progress`, then `not_received`: sent again. */
    @Test
    fun q9_anAbandonedCallFirstWaitsThenIsSentAgainUnderItsId() {
        assertEquals(NextStep.ASK_AGAIN_LATER, status("received" to "true", "state" to "in_progress", "keep_days" to "90")!!.next)
        val dropped = status("received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]")!!
        assertEquals(NextStep.SEND_AGAIN_UNCHANGED, dropped.next)
        assertEquals(LostNext.PERSON, Recovery.lost(dropped))
    }

    @Test
    fun q10_anItemOlderThanTheKeepDaysIsNeverSentAgain() {
        val day = 86_400_000L
        assertFalse(Requests.expired(0, 89 * day, 90))
        assertTrue(Requests.expired(0, 90 * day, 90))
        assertFalse(Requests.expired(0, 100 * day, 120))
        // A missing or too small number from the server keeps an item no longer than the server's lowest, 90 days.
        assertEquals(90, status("received" to "true", "state" to "done")!!.keepDays)
        assertEquals(90, status("received" to "true", "state" to "done", "keep_days" to "7")!!.keepDays)
        assertEquals("never over the server's highest", 365, status("received" to "true", "state" to "done", "keep_days" to "100000")!!.keepDays)
    }

    @Test
    fun q11_aPickIsAskedUnderItsAttemptWithPick() {
        assertEquals("$id:pick", Requests.pickKey(id))
        assertEquals(mapOf("request_id" to "$id:pick"), Requests.statusArgs(Requests.pickKey(id)))
    }

    @Test
    fun q12_captureStatesAsksUpTo100ValidIdsAsOneList() {
        assertEquals(mapOf("capture_ids" to "[\"$id\",\"${id}2\"]"), Requests.captureStatesArgs(listOf(id, "${id}2", id)))
        assertEquals(100, Requests.MOST_CAPTURES)
        assertTrue(Requests.captureStatesArgs(List(100) { "capture-0000000000-$it".padEnd(20, 'x') }) != null)
        assertNull("over 100", Requests.captureStatesArgs(List(101) { "capture-0000000000-$it".padEnd(20, 'x') }))
        assertNull("nothing to ask", Requests.captureStatesArgs(emptyList()))
        for (bad in listOf("short", "x".repeat(81), "0123456789abcdef\"x", "0123456789abcdef x")) assertNull(bad, Requests.captureStatesArgs(listOf(id, bad)))
        assertEquals("erpnext_drive_integrations.custom_hr.face_api.face_capture_states", Requests.CAPTURE_STATES)
    }

    @Test
    fun q13_captureStatesAnswerIsEachStateByItsId() {
        val captures = listOf(
            mapOf("capture_id" to id, "name" to "FAE-1", "result" to "accepted", "state" to "Checking", "entry" to null),
            mapOf("capture_id" to "${id}2", "state" to "unknown"),
        )
        assertEquals(mapOf(id to "Checking", "${id}2" to "unknown"), Requests.captureStates(captures))
        assertNull("a damaged row makes the answer unreadable", Requests.captureStates(captures + mapOf("state" to "Checking")))
        assertNull(Requests.captureStates("[]"))
        assertEquals(emptyMap<String, String>(), Requests.captureStates(emptyList<Any>()))
    }

    @Test
    fun q14_anUnreadableStatusDecidesNothing() {
        assertNull(status("received" to "true", "state" to "lost"))
        assertNull(status("received" to "yes", "state" to "done"))
        assertNull(Requests.status(Reply.Answer(403, fields = mapOf("received" to "true", "state" to "done"))))
        assertNull(Requests.status(Reply.NoConnection("x")))
    }
}
