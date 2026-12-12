package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in SignedDecision.kt (SD1-SD10). */
class SignedDecisionTest {
    private val t0 = 1_800_000_000_000L
    private val id = "req-0000000000000001"
    private fun trace() = Trace("t", "a", 0, emptyList())
    private fun result(outcome: Outcome, sentence: String = "x") = SaveResult(outcome, sentence, trace())

    private fun kept(method: String = OtherApprovals.DECIDE, at: Long = t0) =
        Pending(id, method, mapOf("name" to "PE-1", "request_id" to id), SignedDecision.WHAT, "decision|$id", "decision|$id", "a@example.com", at, SignedDecision.RESEND_MS, tried = true, decision = "eyJ1Ijoi.MEUCIQ")

    @Test
    fun sd1_everyVerifyApproveAndPayIsSignedAndNothingElse() {
        for (m in listOf(
            Approvals.VERIFY, Approvals.REVIEW, Approvals.HR_CONFIRM, SheetReview.METHOD, Exceptions.REVIEW, OtherApprovals.DECIDE,
            FaceRegistration.DECIDE, FaceQueue.RESOLVE, FaceQueue.REJECT, Presence.DECIDE, AdminLists.LIFT, AdminLists.BLOCK,
            Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON, SignupChecks.CONFIRM, SignupChecks.APPROVE, SignupChecks.REFUSE, SignupChecks.CONFIRM_REKEY,
            Zones.DECIDE, Zones.RETIRE, Zones.SETTINGS, Zones.CIRCLE,
        )) assertTrue(m, SignedDecision.signs(m))
        for (m in listOf(Attendance.CHECK_IN, Attendance.CHECK_OUT, Tasks.ACT, Requests.STATUS, Sessions.END)) assertFalse(m, SignedDecision.signs(m))
        assertTrue("an approved payment is sent again by itself (MD, 11 Dec)", SignedDecision.resends(OtherApprovals.DECIDE))
        assertFalse("a zone call keeps no request ID on the server: never sent again", SignedDecision.resends(Zones.DECIDE))
    }

    @Test
    fun sd2_theDocumentHoldsTheSixFieldsInOrderWithTheBodysHash() {
        val body = SignedDecision.body(mapOf("request_id" to id, "name" to "PE-1"))
        val document = SignedDecision.document("a@example.com", OtherApprovals.DECIDE, id, body, "2026-12-11T10:00:00+05:30", -3)
        val json = String(java.util.Base64.getUrlDecoder().decode(document), Charsets.UTF_8)
        val sha = java.security.MessageDigest.getInstance("SHA-256").digest(body.toByteArray()).joinToString("") { "%02x".format(it) }
        assertEquals(
            """{"user":"a@example.com","method":"${OtherApprovals.DECIDE}","request_id":"$id","body_sha256":"$sha","signed_at":"2026-12-11T10:00:00+05:30","clock_offset_s":-3}""",
            json,
        )
        assertFalse("base64url without padding", document.contains('=') || document.contains('+') || document.contains('/'))
        assertFalse("no offset known: left out", String(java.util.Base64.getUrlDecoder().decode(SignedDecision.document("a", "m", id, body, "t", null))).contains("clock_offset_s"))
        assertEquals("2026-12-11T10:00:00+05:30", SignedDecision.signedAt(java.time.Instant.parse("2026-12-11T04:30:00.400Z").toEpochMilli(), java.time.ZoneId.of("Asia/Kolkata")))
        assertEquals("the header: the document, a dot, the signature", "$document.AQID", SignedDecision.header(document, byteArrayOf(1, 2, 3)))
    }

    @Test
    fun sd3_theSameArgumentsAreAlwaysTheSameBody() {
        val one = SignedDecision.body(linkedMapOf("name" to "PE-1", "request_id" to id, "reason" to null))
        val two = SignedDecision.body(linkedMapOf("reason" to null, "request_id" to id, "name" to "PE-1"))
        assertEquals(one, two)
        assertEquals("""{"name":"PE-1","reason":null,"request_id":"$id"}""", one)
        assertNotEquals(SignedDecision.digest(one), SignedDecision.digest(SignedDecision.body(mapOf("name" to "PE-2", "request_id" to id))))
    }

    @Test
    fun sd6_aLostAnswerNoSignalOrABusyServerIsKept() {
        assertTrue(SignedDecision.keeps(Reply.NoConnection("timeout", sent = true)))
        assertTrue(SignedDecision.keeps(Reply.NoConnection("no signal")))
        assertTrue(SignedDecision.keeps(Reply.Answer(503)))
        assertTrue(SignedDecision.keeps(Reply.Answer(429)))
        assertTrue(SignedDecision.keeps(Reply.Answer(409, fields = mapOf("code" to "in_progress"))))
        assertFalse("refused by a rule", SignedDecision.keeps(Reply.Answer(417, fields = mapOf("code" to "decided"))))
        assertFalse("signed out", SignedDecision.keeps(Reply.Answer(401)))
        assertFalse("done", SignedDecision.keeps(Reply.Answer(200)))
        assertFalse("not safe: nothing left the phone, and it never would", SignedDecision.keeps(Reply.Unsafe("cert")))
    }

    @Test
    fun sd6_aKeptDecisionSaysItSendsByItselfAndIsToldSentOnceDone() {
        val saved = Saver(Tracer()) { _, _, _ -> Reply.NoConnection("timeout", sent = true, kept = true) }.save(id, "a", OtherApprovals.DECIDE, emptyMap())
        assertTrue(saved.kept)
        assertEquals(SignedDecision.KEPT, saved.sentence)
        val plain = Saver(Tracer()) { _, _, _ -> Reply.NoConnection("timeout", sent = true) }.save(id, "a", OtherApprovals.DECIDE, emptyMap())
        assertFalse("not kept: the usual words", plain.kept)
        assertEquals(NO_ANSWER, plain.sentence)
        assertEquals(Settled.Done(Told(id, SignedDecision.SENT, ok = true)), Outbox.settle(kept(), result(Outcome.SAVED), null))
        assertEquals(SignedDecision.SENT, Outbox.doneWords(kept()))
        assertEquals(Settled.Keep(stop = true), Outbox.settle(kept(), result(Outcome.NO_CONNECTION), null))
        // A refusal the server named is final for a decision (it rolled it back); without a code (a gateway) it waits.
        assertTrue((Outbox.settle(kept(), result(Outcome.REFUSED, "Decided already."), "decided") as Settled.Done).told.sentence.contains("Decided already."))
        assertEquals(Settled.Keep(stop = false, soon = false), Outbox.settle(kept(), result(Outcome.REFUSED), null))
        // The screens: kept words, the ID stays, no Try again.
        for (said in listOf(
            Approvals.said(Verdict.APPROVE, saved, null), OtherApprovals.said("Approve", saved, null, null, java.time.LocalDateTime.now()),
            SheetReview.whole(saved, null), Sessions.tabletSaid(saved, null),
        )) {
            assertTrue(said.kept && said.keepId && !said.done)
            assertEquals(SignedDecision.KEPT, said.sentence)
        }
    }

    @Test
    fun sd7_pastTheResendHoursOrExpiredOnTheServerItIsApprovedAgain() {
        assertFalse(Outbox.tooOld(kept(), t0 + SignedDecision.RESEND_MS - 1, Requests.KEEP_DAYS))
        assertTrue(Outbox.tooOld(kept(), t0 + SignedDecision.RESEND_MS, Requests.KEEP_DAYS))
        assertEquals(SignedDecision.EXPIRED, Outbox.tooOldWords(kept()))
        assertEquals("This approval could not be sent in time. Please approve again.", SignedDecision.EXPIRED)
        assertEquals(Settled.Done(Told(id, SignedDecision.EXPIRED, ok = false)), Outbox.settle(kept(), result(Outcome.REFUSED), SignedDecision.EXPIRED_CODE))
        assertEquals(24, SignedDecision.RESEND_HOURS)
    }

    @Test
    fun sd8_theSignaturesRefusalsInPlainWords() {
        for (code in listOf("signature_needed", "signature_invalid", "signature_mismatch", "signature_expired", "signature_used")) {
            val words = SignedDecision.sentence(code)!!
            assertFalse(code, words.contains("_") || words.contains("signature_"))
            val saved = Saver(Tracer()) { _, _, _ -> Reply.Answer(417, "raw", mapOf("code" to code)) }.save(id, "a", OtherApprovals.DECIDE, emptyMap())
            assertEquals("the Saver says the app's own words", words, saved.sentence)
        }
        assertNull(SignedDecision.sentence("decided"))
    }

    @Test
    fun sd11_aLateResendTheServerCannotCompareOrWhoseDocumentChangedIsDecidedAgain() {
        assertEquals("This approval could not be sent in time. Open it again and decide again.", SignedDecision.STALE)
        for (code in listOf("decision_too_old", "stale_decision")) {
            assertEquals(code, SignedDecision.STALE, SignedDecision.sentence(code))
            assertEquals("final, never signed again by itself", Settled.Done(Told(id, SignedDecision.STALE, ok = false)), Outbox.settle(kept(), result(Outcome.REFUSED), code))
            val saved = Saver(Tracer()) { _, _, _ -> Reply.Answer(417, "raw", mapOf("code" to code)) }.save(id, "a", OtherApprovals.DECIDE, emptyMap())
            assertEquals(SignedDecision.STALE, saved.sentence)
        }
    }

    @Test
    fun sd9_signatureUsedWaitsForRequestStatus() {
        assertEquals("kept: the next round asks request_status first", Settled.Keep(stop = false), Outbox.settle(kept(), result(Outcome.REFUSED), SignedDecision.USED))
        assertFalse("never final", Outbox.lasting(OtherApprovals.DECIDE, SignedDecision.USED))
    }

    @Test
    fun sd10_theSendOnlyJobNeverSendsADecision() {
        assertFalse(SignedDecision.sendOnlyMay(kept()))
        assertTrue(SignedDecision.sendOnlyMay(kept().copy(decision = null, method = Attendance.CHECK_IN)))
    }

    @Test
    fun theS10ServerIsKnown() {
        assertTrue("e63c2e9a2173" in SignIn.KNOWN_CONTRACTS)
        assertFalse("no zones on S10 alone", Zones.zonesServer("e63c2e9a2173"))
    }

    /** SD12 (cleanup 3.62 b): `signature_used` and the request never arrived: closed once, in plain words, never resent. */
    @Test
    fun sd12_aSpentSignatureOfARequestThatNeverArrivedIsClosedOnce() {
        assertEquals(Settled.Done(Told(id, SignedDecision.USED_LOST, ok = false)), Outbox.settle(kept(), result(Outcome.REFUSED), SignedDecision.USED_LOST_CODE))
        assertTrue("final", Outbox.lasting(OtherApprovals.DECIDE, SignedDecision.USED_LOST_CODE))
        assertEquals(SignedDecision.USED_LOST, SignedDecision.sentence(SignedDecision.USED_LOST_CODE))
        assertEquals("This approval was not carried out. Open it again and decide again.", SignedDecision.USED_LOST)
        // Opus review 1: a slow first call answers `not_received` too: closed only past the abandoned-call time.
        val after = SignedDecision.USED_LOST_AFTER_MS
        val sent = kept().copy(madeAt = t0, offsetS = 0, mark = ClockMark(t0, 1_000, 3))
        fun at(wall: Long, sinceBoot: Long, boot: Int = 3) = ClockMark(wall, sinceBoot, boot)
        assertFalse("just sent", SignedDecision.usedLost(sent, at(t0, 1_000), 0, null))
        assertFalse("within 15 minutes", SignedDecision.usedLost(sent, at(t0 + after - 1, 1_000 + after - 1), 0, null))
        assertTrue("past them on both clocks", SignedDecision.usedLost(sent, at(t0 + after, 1_000 + after), 0, null))
        assertFalse("nothing kept: never closed", SignedDecision.usedLost(null, at(t0 + after, 1_000 + after), 0, null))
        // Opus recheck 1: the phone's wall clock moved forward an hour a minute later: never closed early.
        assertFalse("a forward clock jump", SignedDecision.usedLost(sent, at(t0 + 60 * 60_000L, 1_000 + 60_000), 0, null))
        // The same jump seen by the server (the next start answer's offset says the phone runs an hour ahead): corrected.
        assertFalse("a forward jump the offset corrects", SignedDecision.usedLost(sent.copy(mark = null), at(t0 + 60 * 60_000L + 60_000, 0), -3_600, at(t0 + 60 * 60_000L + 60_000, 0)))
        assertTrue("past them once corrected", SignedDecision.usedLost(sent.copy(mark = null), at(t0 + 60 * 60_000L + after, 0), -3_600, at(t0 + 60 * 60_000L + after, 0)))
        assertTrue("after a restart the corrected wall clock decides", SignedDecision.usedLost(sent, at(t0 + after, 5, boot = 4), 0, at(t0 + after - 1, 4, boot = 4)))
        assertTrue("longer than the server's 10 minutes", SignedDecision.USED_LOST_AFTER_MS >= 15 * 60_000L)
    }

    /** SD12 (cleanup 3.64 a): after a restart the corrected wall clock decides only with an offset measured in this boot. */
    @Test
    fun sd12_afterARestartOnlyAnOffsetOfThisBootClosesIt() {
        val after = SignedDecision.USED_LOST_AFTER_MS
        val sent = kept().copy(madeAt = t0, offsetS = 0, mark = ClockMark(t0, 1_000, 3))
        val now = ClockMark(t0 + after, 5, 4)
        assertTrue("an offset of this boot", SignedDecision.usedLost(sent, now, 0, ClockMark(t0 + after - 1, 4, 4)))
        assertFalse("the offset from before the restart", SignedDecision.usedLost(sent, now, 0, ClockMark(t0 + 10, 1_010, 3)))
        assertFalse("no offset mark", SignedDecision.usedLost(sent, now, 0, null))
        assertFalse("no offset", SignedDecision.usedLost(sent, now, null, ClockMark(t0 + after - 1, 4, 4)))
        assertFalse("the clock changed since this boot's offset", SignedDecision.usedLost(sent, now, 0, ClockMark(t0, 1, 4)))
        assertFalse("no mark and an offset from another boot", SignedDecision.usedLost(sent.copy(mark = null), now, 0, ClockMark(t0, 1_000, 3)))
    }

    /** SD12 (cleanup 3.64 b): a boot count unknown on either side never closes it early; it ends at its resend window. */
    @Test
    fun sd12_anUnknownBootCountKeepsItUntilTheResendWindow() {
        val sent = kept().copy(madeAt = t0, offsetS = 0, mark = ClockMark(t0, 1_000, 3))
        val late = SignedDecision.RESEND_MS - 1
        fun now(boot: Int) = ClockMark(t0 + late, 1_000 + late, boot)
        assertTrue("known on both sides", SignedDecision.usedLost(sent, now(3), 0, now(3)))
        assertFalse("unknown now", SignedDecision.usedLost(sent, now(-1), 0, now(-1)))
        assertFalse("unknown at the send", SignedDecision.usedLost(sent.copy(mark = ClockMark(t0, 1_000, -1)), now(3), 0, now(3)))
        assertFalse("unknown on both", SignedDecision.usedLost(sent.copy(mark = ClockMark(t0, 1_000, -1)), now(-1), 0, now(-1)))
        assertFalse("no mark, unknown now", SignedDecision.usedLost(sent.copy(mark = null), now(-1), 0, now(-1)))
    }

    /** SD13 (cleanup 3.62 a): a page opened again knows the outbox still keeps its signed decision. */
    @Test
    fun sd13_theOutboxStillKeepsThisDocumentsDecision() {
        val item = kept().copy(method = FaceQueue.RESOLVE, args = mapOf("name" to "FFC-1", "employee" to "W1"))
        val faces = setOf(FaceQueue.RESOLVE, FaceQueue.REJECT)
        assertTrue(SignedDecision.holds(listOf(item), faces, "FFC-1"))
        assertFalse("another capture", SignedDecision.holds(listOf(item), faces, "FFC-2"))
        assertFalse("another kind of decision", SignedDecision.holds(listOf(item), setOf(Presence.DECIDE), "FFC-1"))
        assertFalse("not a signed decision", SignedDecision.holds(listOf(item.copy(decision = null)), faces, "FFC-1"))
        assertFalse("nothing open", SignedDecision.holds(listOf(item), faces, null))
        assertTrue("by another argument", SignedDecision.holds(listOf(item), faces, "W1", "employee"))
    }
}
