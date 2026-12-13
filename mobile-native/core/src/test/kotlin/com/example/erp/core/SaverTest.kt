package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SaverTest {
    private val id = "req_0123456789abcdef"
    private val args = mapOf("site" to "SITE-0001", "check_in_time" to "2026-11-26 08:57:00", "remarks" to null)
    private val kinds = mapOf("site" to ReadBack.Kind.TEXT, "check_in_time" to ReadBack.Kind.DATETIME)

    private fun save(first: Reply, second: Reply? = null, seen: MutableList<String> = mutableListOf()): SaveResult {
        val saver = Saver(Tracer()) { method, _, tracking -> seen += "$method|$tracking"; first }
        return saver.save(id, "Check-in", "hr.self_check_in", args, kinds, readBack = second?.let { reply -> { reply } })
    }

    private fun marks(result: SaveResult) = result.trace.marks.associate { it.point to it.ok }

    /** P216 (S9): the app paused by the server (`client_revoked`): a server failure with its own sentence, marked paused. */
    @Test
    fun aPausedAppIsKeptWithItsOwnSentence() {
        val result = save(Reply.Answer(503, SignIn.PAUSED, mapOf("code" to SignIn.CLIENT_REVOKED)))
        assertEquals(Outcome.SERVER_FAILED, result.outcome)
        assertEquals(SignIn.PAUSED, result.sentence)
        assertEquals(true, result.paused)
        assertEquals("any other server failure is not paused", false, save(Reply.Answer(503)).paused)
    }

    @Test
    fun savedAndReadBackTheSameIsACompleteGreenTrace() {
        val seen = mutableListOf<String>()
        val stored = mapOf("name" to "FAE-1", "site" to "SITE-0001", "check_in_time" to "2026-11-26 08:57:00.000000", "state" to "Submitted")
        val result = save(Reply.Answer(200, fields = mapOf("name" to "FAE-1"), tookMs = 420), Reply.Answer(200, fields = stored), seen)
        assertEquals(Outcome.SAVED, result.outcome)
        assertEquals("Saved.", result.sentence)
        assertTrue(result.trace.complete)
        assertEquals("Submitted", result.fields["state"])
        assertEquals(listOf("hr.self_check_in|$id"), seen) // the tracking number travels with the call
        assertEquals("fields: check_in_time, site", result.trace.marks.first().note) // names only, and no empty field
    }

    @Test
    fun aTimeZoneFaultIsCaughtAtReadBack() {
        val stored = mapOf("site" to "SITE-0001", "check_in_time" to "2026-11-26 03:27:00")
        val result = save(Reply.Answer(200), Reply.Answer(200, fields = stored))
        assertEquals(Outcome.STORED_DIFFERENTLY, result.outcome)
        assertEquals(Point.READ_BACK, result.trace.fault?.point)
        assertTrue(result.trace.fault!!.note.contains("check_in_time (time shifted by -5.5 hours"))
        assertFalse(result.trace.report().contains("03:27")) // values stay out of the shared report
        assertTrue(result.trace.report(withValues = true).contains("stored 2026-11-26 03:27:00"))
    }

    @Test
    fun aServerRuleRefusalShowsTheServersSentenceAndStopsAtPoint5() {
        val result = save(Reply.Answer(417, message = "You are 180 m outside the site."))
        assertEquals(Outcome.REFUSED, result.outcome)
        assertEquals("You are 180 m outside the site.", result.sentence)
        assertEquals(mapOf(Point.SCREEN to true, Point.NETWORK to true, Point.GATEWAY to true, Point.SERVER to false), marks(result))
        assertFalse(result.trace.report().contains("180")) // the server's sentence may hold a value: test builds only
    }

    @Test
    fun everyOtherAnswerIsSortedToItsPoint() {
        val signedOut = save(Reply.Answer(401))
        assertEquals(Outcome.NOT_SIGNED_IN, signedOut.outcome)
        assertEquals(Point.GATEWAY, signedOut.trace.fault?.point)

        val notAllowed = save(Reply.Answer(403, message = "You cannot check in at this site."))
        assertEquals(Outcome.NOT_ALLOWED, notAllowed.outcome)
        assertEquals("You cannot check in at this site.", notAllowed.sentence)
        assertEquals(Point.SERVER, notAllowed.trace.fault?.point)

        val broken = save(Reply.Answer(500, message = "Traceback (most recent call last) ..."))
        assertEquals(Outcome.SERVER_FAILED, broken.outcome)
        assertFalse(broken.sentence.contains("Traceback")) // never a raw server error on screen
        // A failure on the server may come after the work was done: never "nothing was saved".
        assertEquals(NO_ANSWER, broken.sentence)

        val silent = save(Reply.Answer(417))
        assertEquals("The company system did not accept this, and gave no reason.", silent.sentence)

        val offline = save(Reply.NoConnection("UnknownHostException", tookMs = 30))
        assertEquals(Outcome.NO_CONNECTION, offline.outcome)
        assertEquals(Point.NETWORK, offline.trace.fault?.point)
        assertNull(offline.trace.marks.firstOrNull { it.point == Point.GATEWAY })
        assertEquals("No connection. Nothing was sent. Try again when you have signal.", offline.sentence)
        // The request went out whole and its answer was lost: it may have been done, and a retry is the same request.
        val lost = save(Reply.NoConnection("SocketTimeoutException", sent = true))
        assertEquals(Outcome.NO_CONNECTION, lost.outcome)
        assertEquals(NO_ANSWER, lost.sentence)
    }

    @Test
    fun aRedirectIsSignedOutNotAServerFailure() {
        // The sign-in service in front answers an expired session with a redirect to its login page.
        val result = save(Reply.Answer(302))
        assertEquals(Outcome.NOT_SIGNED_IN, result.outcome)
        assertEquals("You are signed out. Sign in again; nothing was saved.", result.sentence)
        assertEquals(Point.GATEWAY, result.trace.fault?.point)
        assertNull(result.trace.marks.firstOrNull { it.point == Point.SERVER })
    }

    @Test
    fun onlyAReadableServerSentenceIsShown() {
        // Tags and entities go; the sentence stays.
        val bold = save(Reply.Answer(403, message = "You cannot check in at <b>SITE-0001</b>&nbsp;today."))
        assertEquals("You cannot check in at SITE-0001 today.", bold.sentence)
        val tagBeforeStop = save(Reply.Answer(403, message = "You cannot check in at <b>SITE-0001</b>."))
        assertEquals("You cannot check in at SITE-0001.", tagBeforeStop.sentence)
        assertEquals("Leave & overtime overlap.", readable("Leave &amp; overtime&nbsp;overlap ."))

        // Code, error dumps, JSON and long pages are replaced by the fixed sentence.
        val technical = listOf(
            "Traceback (most recent call last): File \"apps/frappe/frappe/app.py\"",
            "frappe.exceptions.ValidationError: Missing value",
            "ValidationError: Missing value",
            "{\"exc_type\": \"ValidationError\"}",
            "<html><body>" + "x ".repeat(200) + "</body></html>",
            "<div></div>",
        )
        for (message in technical) {
            val refused = save(Reply.Answer(417, message = message))
            assertEquals(message, "The company system did not accept this, and gave no reason.", refused.sentence)
            val notAllowed = save(Reply.Answer(403, message = message))
            assertEquals(message, "You are not allowed to do this.", notAllowed.sentence)
        }
        // The original text is still in the test-build detail, for the developer.
        val kept = save(Reply.Answer(417, message = "ValidationError: Missing value"))
        assertTrue(kept.trace.report(withValues = true).contains("ValidationError: Missing value"))
    }

    @Test
    fun aSignOutWhileASaveWaitsDoesNotCrash() {
        val tracer = Tracer()
        val saver = Saver(tracer) { _, _, _ -> tracer.clear(); Reply.Answer(200) }
        val result = saver.save(id, "Check-in", "hr.self_check_in", args)
        assertEquals(Outcome.SAVED, result.outcome)
        assertEquals(id, result.trace.id)
        assertTrue(result.trace.marks.isEmpty()) // the wipe removed the marks, as sign-out must
        assertTrue(tracer.all().isEmpty()) // nothing stays after sign-out
    }

    @Test
    fun aCrashInTheNetworkLayerIsAFailedPointNotACrashedApp() {
        val saver = Saver(Tracer()) { _, _, _ -> throw IllegalStateException("socket closed") }
        val result = saver.save(id, "Check-in", "hr.self_check_in", args)
        assertEquals(Outcome.NO_CONNECTION, result.outcome)
        assertEquals(Point.NETWORK, result.trace.fault?.point)
    }

    @Test
    fun aSaveThatCannotBeCheckedAgainIsStillSavedButNotGreen() {
        val result = save(Reply.Answer(200), Reply.NoConnection("timeout"))
        assertEquals(Outcome.SAVED, result.outcome)
        assertEquals("Saved. It could not be checked again just now.", result.sentence)
        assertEquals(Point.READ_BACK, result.trace.fault?.point)
        assertFalse(result.trace.complete)
    }

    @Test
    fun withNothingToCompareTheSaveEndsAtTheServer() {
        val saver = Saver(Tracer()) { _, _, _ -> Reply.Answer(200) }
        val result = saver.save(id, "Sign out", "push.unregister_device", mapOf("token" to "abc"))
        assertEquals(Outcome.SAVED, result.outcome)
        assertNull(result.trace.fault)
        assertNull(result.trace.marks.firstOrNull { it.point == Point.READ_BACK })
    }

    @Test
    fun aConnectionRefusedAsNotSafeIsNeverNoSignalAndTheOutboxKeepsTheWork() {
        val result = save(Reply.Unsafe("SSLHandshakeException"))
        assertEquals(Outcome.SERVER_FAILED, result.outcome)
        assertEquals("This app cannot connect safely. Update the app.", result.sentence)
        assertEquals(Point.NETWORK, result.trace.fault?.point)
        assertEquals(Why.UNSAFE, HrRead.why(Reply.Unsafe("SSLPeerUnverifiedException")))
        assertEquals(UNSAFE, Why.UNSAFE.sentence)
        assertEquals(UNSAFE, (Tasks.opened(Reply.Unsafe("x"), emptyMap()) as Opened.Failed).sentence)
        assertEquals(TaskResult.Lost(UNSAFE), Tasks.written(result, null, null) { "Saved." })
        assertTrue(result.unsafe)
        assertFalse(save(Reply.NoConnection("x", sent = true)).unsafe)
    }

    @Test
    fun aWrongPhoneClockHasItsOwnSentenceAndEveryReaderSaysNotSafeNeverNoSignal() {
        val clock = Reply.Unsafe("SSLHandshakeException", clock = true)
        val other = Reply.Unsafe("SSLHandshakeException")
        assertEquals("This phone's date or time is wrong, so it cannot connect safely. Set the date and time to automatic.", clock.sentence)
        assertEquals(UNSAFE, other.sentence)
        val saved = save(clock)
        assertEquals(CLOCK_WRONG, saved.sentence)
        assertTrue(saved.unsafe)
        assertEquals(TaskResult.Lost(CLOCK_WRONG), Tasks.written(saved, null, null) { "Saved." })
        assertEquals(Why.CLOCK_WRONG, HrRead.why(clock))
        for (reply in listOf(clock, other)) {
            assertEquals(Identified.Refused(null, reply.sentence), FaceIdentify.read(reply, picked = false))
            assertEquals(Identified.Refused(null, reply.sentence), FaceIdentify.read(reply, picked = true))
            assertEquals(CueAnswer(null, AttendanceRefusal(reply.sentence, After.BACK)), Attendance.cueAnswer(reply))
            assertEquals(Enrolled.TryAgain(reply.sentence), FaceRegistration.answered(reply))
            assertEquals((Tasks.opened(reply, emptyMap()) as Opened.Failed).sentence, reply.sentence)
        }
    }
}
