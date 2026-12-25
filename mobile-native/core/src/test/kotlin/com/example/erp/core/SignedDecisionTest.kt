package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in SignedDecision.kt (SD1-SD23). */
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
        assertTrue((Outbox.settle(kept(), result(Outcome.REFUSED, "Not yours."), "not_allowed") as Settled.Done).told.sentence.contains("Not yours."))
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

    // ---------- SD20 to SD22: a change the server refuses late ----------

    private fun block() = kept(AdminLists.BLOCK).copy(
        args = mapOf("user" to "w@example.com", "request_id" to id), limitMs = 120_000, offsetS = 0, mark = ClockMark(t0, 1_000, 3), about = "Block this person now: Worker One",
    )

    private fun windows(vararg more: Pair<String, Any?>) = DecisionWindows.parse(
        mapOf("hours" to mapOf("other" to 24), "methods" to SignedDecision.METHODS.associateWith { "other" }, "documents" to emptyMap<String, String>(), "by_document" to "d") + more,
    )

    @Test
    fun sd20_onlyTheseCallsAreRefusedLateAndTheyAreKeptNoLongerThanTheSignature() {
        assertTrue("signed and sent again: a call never sent again promises nothing", SignedDecision.NO_LATE.all(SignedDecision::resends))
        for (method in SignedDecision.METHODS) {
            val late = method in SignedDecision.NO_LATE
            assertEquals(method, if (late) 90_000L else SignedDecision.RESEND_MS, SignedDecision.resendMs(windows("signal_seconds" to 90), method, emptyMap()))
            assertEquals(method, late, SignedDecision.late(kept(method)))
        }
        assertEquals("only with signal stays only with signal", 0L, SignedDecision.resendMs(DecisionWindows.NONE, AdminLists.BLOCK, emptyMap()))
        for (bad in listOf(null, 0, 29, 601, "x", 90.5)) assertEquals("$bad: the server's default", 120, windows("signal_seconds" to bad).signalSeconds)
        assertEquals(600, windows("signal_seconds" to 600).signalSeconds)
    }

    @Test
    fun sd21_eachKindSaysWhatIsTrueOfIt() {
        fun said(method: String) = Saver(Tracer()) { _, _, _ -> Reply.NoConnection("timeout", sent = true, kept = true) }.save(id, "a", method, emptyMap())
        for (method in SignedDecision.METHODS) {
            assertTrue(method, said(method).kept)
            assertEquals(method, if (method in SignedDecision.NO_LATE) SignedDecision.noAnswer() else SignedDecision.KEPT, said(method).sentence)
        }
        assertEquals("No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again.", said(AdminLists.BLOCK).sentence)
        try {
            for ((seconds, words) in listOf(60 to "1 minute", 90 to "90 seconds", 600 to "10 minutes")) {
                SignedDecision.use(windows("signal_seconds" to seconds))
                assertTrue(words, "within $words. " in SignedDecision.noAnswer())
            }
            assertTrue("the limit it was kept with, not today's setting", "within 90 seconds. " in SignedDecision.lateNotMade(block().copy(limitMs = 90_000)).sentence)
        } finally {
            SignedDecision.use(DecisionWindows.NONE)
        }
    }

    @Test
    fun sd22_itsTimeRunsOnTheTimeSinceBootAndNotMadeIsSaidOnlyWhenCertain() {
        val item = block()
        fun now(ms: Long, boot: Int = 3, wall: Long = t0 + ms) = ClockMark(wall, 1_000 + ms, boot)
        assertFalse(SignedDecision.lateOver(item, now(119_999, wall = t0 + 999_999_999)))
        assertTrue(SignedDecision.lateOver(item, now(120_000, wall = t0 - 999_999_999)))
        assertTrue("a restart", SignedDecision.lateOver(item, now(1, boot = 4)))
        assertTrue("no boot count", SignedDecision.lateOver(item, now(1, boot = -1)))
        assertFalse("a kind that may arrive late", SignedDecision.lateOver(kept(), now(999_999_999)))

        fun sure(ms: Long, item: Pending = block(), boot: Int = 3, days: Int = 90, at: ClockMark? = now(ms, boot)) = SignedDecision.surelyNotMade(item, now(ms, boot), 0, at, days)
        val over = SignedDecision.USED_LOST_AFTER_MS + 120_000
        assertTrue("never left the phone", sure(1, block().copy(unsent = true)))
        assertFalse("the last send may still run", sure(over - 1))
        assertTrue(sure(over))
        assertFalse("restarted, the clock not checked since", sure(over, boot = 4, at = null))
        assertTrue("restarted, a start answer in this boot", sure(over, boot = 4))
        assertFalse("the server may have forgotten the request ID", sure(over + Outbox.ONE_DAY_MS, days = 1))

        // A second new site of the same name would be made: no "Open it and look" while the send may still run.
        fun two(ms: Long, item: Pending) = SignedDecision.mayMakeTwo(item, now(ms), 0, now(ms))
        val site = SiteForm(name = "abc123", siteName = "Site A", modified = "m")
        fun save(form: SiteForm) = block().copy(method = AdminPhone.SAVE_SITE, args = mapOf("payload" to AdminPhone.payload(form)))
        assertTrue(two(over - 1, save(site.copy(name = null))))
        assertFalse(two(over, save(site.copy(name = null))))
        assertFalse("never left the phone", two(1, save(site.copy(name = null)).copy(unsent = true)))
        assertFalse("a site that exists: a second save is refused", two(1, save(site)))
        for (method in SignedDecision.NO_LATE - AdminPhone.SAVE_SITE) assertFalse(method, two(1, block().copy(method = method)))
    }

    @Test
    fun sd22_theWordsNameTheChangeAndTheButtonKnowsWhere() {
        val item = block()
        assertEquals("Your change was not made: Block this person now: Worker One. It must reach the company system within 2 minutes. Do it again when there is a connection.", SignedDecision.lateNotMade(item).sentence)
        assertFalse(SignedDecision.lateNotMade(item).ok)
        assertEquals("Not made of an item kept by an older app", "Your change was not made: a change made on this phone. It must reach the company system within 2 minutes. Do it again when there is a connection.", SignedDecision.lateNotMade(item.copy(about = null)).sentence)
        assertEquals("nor hours that were never the limit", "Your change was not made: a change made on this phone. Do it again when there is a connection.", SignedDecision.lateNotMade(item.copy(about = null, limitMs = SignedDecision.RESEND_MS)).sentence)
        assertNull("a blocked worker may be in no list", SignedDecision.lateUnknown(item).about)
        fun opens(method: String, vararg args: Pair<String, String?>) = SignedDecision.lateMade(item.copy(method = method, args = mapOf(*args))).about
        assertEquals("app\ngrace_minutes", opens(AdminPhone.SETTING_SET, "page" to "app", "key" to "grace_minutes"))
        assertEquals("FP-1", opens(AdminLists.LIFT, "name" to "FP-1"))
        val site = SiteForm(name = "abc123", siteName = "Site A", modified = "m", members = listOf(SiteMember("sup@example.com", "Supervisor")))
        assertEquals("abc123", opens(AdminPhone.SAVE_SITE, "payload" to AdminPhone.payload(site)))
        assertNull("a new site has no name yet", opens(AdminPhone.SAVE_SITE, "payload" to AdminPhone.payload(site.copy(name = null))))
        assertNull(opens(Sessions.TABLET_ALLOW, "user" to "w@example.com"))
        // The question's words without the reason, one short line.
        assertEquals("Change Grace minutes: 15 -> 20", SignedDecision.about(AdminPhone.SETTING_SET, "Change Grace minutes: 15 -> 20. Reason: slow site. Reason: x"))
        // A whole sheet (P315): the counts, never the rejected workers' names, whatever is in them.
        fun sheet(approve: Int, vararg rejected: String) = SignedDecision.about(SheetReview.METHOD, SheetReview.question("Site A (north)", approve, rejected.toList()))
        assertEquals("Site A (north): approve 3", sheet(3))
        assertEquals("Site A (north): approve 19, reject 1", sheet(19, "Worker A (night). Reason: x"))
        assertEquals("Site A (north): reject 5", sheet(0, "Worker A", "Worker (B)", "reject 2 (Worker C)", "Worker D", "Worker E"))
        // A long site: only the site is shortened, never a count, and no name is left.
        for (site in listOf("S".repeat(58), "S".repeat(80), "S".repeat(95), "Site. Reason: " + "S".repeat(50))) {
            val said = SignedDecision.about(SheetReview.METHOD, SheetReview.question(site, 19, List(12) { "Worker $it" }))
            assertEquals("${Inbox.short(site)}: approve 19, reject 12", said)
            assertEquals("${Inbox.short(site)}: approve 1234", SignedDecision.about(SheetReview.METHOD, SheetReview.question(site, 1234, emptyList())))
        }
        assertTrue("the site itself is shortened", Inbox.short("S".repeat(95)).length < 95)
        assertEquals("Site A (north): approve 1, reject 1. No answer yet.", SignedDecision.lateLine(item.copy(method = SheetReview.METHOD, about = sheet(1, "Worker A"))))
    }

    @Test
    fun sd22_aSecondSendsAnswer() {
        fun told(outcome: Outcome, code: String?, item: Pending = block()) = (Outbox.settle(item, result(outcome), code) as? Settled.Done)?.told
        assertEquals(SignedDecision.lateMade(block()), told(Outcome.SAVED, null))
        for (code in listOf("decision_too_old", "signature_expired")) {
            assertEquals(code, SignedDecision.lateUnknown(block()), told(Outcome.REFUSED, code))
            assertEquals(code, SignedDecision.lateNotMade(block()), told(Outcome.REFUSED, code, block().copy(unsent = true)))
        }
        // S2: the phone's clock is ahead: not late, and surely not made, also when an earlier send may have left.
        val said = "The phone's clock is ahead. Check the date and time, then do it again."
        val clock = Transport { _, _, _ -> Reply.Answer(417, said, mapOf("code" to SignedDecision.EXPIRED_CODE, "reason" to SignedDecision.CLOCK_AHEAD), frappe = true) }
        val codes = RefusalCodes(clock)
        val ahead = Saver(Tracer(), codes).save(id, "a", AdminLists.BLOCK, emptyMap())
        val code = codes.take(id)
        assertNull("no page can call it too late", code)
        assertEquals("the page says it too", said, ahead.sentence)
        for (item in listOf(block(), block().copy(unsent = true)))
            assertEquals("Your change was not made: Block this person now: Worker One. $said", (Outbox.settle(item, ahead, code) as Settled.Done).told.sentence)
        assertEquals("an ordinary approval sent later, by its document (SD18)", Told(id, "Not accepted: PE-1. $said", ok = false), (Outbox.settle(kept(), ahead, code) as Settled.Done).told)
        // The reason beside another code: that refusal is kept, with its own code and words.
        val other = RefusalCodes { _, _, _ -> Reply.Answer(417, "server words", mapOf("code" to "last_admin", "reason" to SignedDecision.CLOCK_AHEAD), frappe = true) }
        val refused = Saver(Tracer(), other).save(id, "a", AdminLists.BLOCK, emptyMap())
        val otherCode = other.take(id)
        assertEquals("last_admin", otherCode)
        assertEquals(emptyMap<String, String?>(), refused.fields)
        for (item in listOf(block(), kept())) assertEquals(Outbox.settle(item, result(Outcome.REFUSED).copy(sentence = refused.sentence), "last_admin"), Outbox.settle(item, refused, otherCode))
        assertEquals("another refusal names the change too", true, told(Outcome.REFUSED, "last_admin")?.sentence?.startsWith("Not accepted: Block this person now: Worker One. "))
        assertNull("no answer: still kept", told(Outcome.NO_CONNECTION, null))
        assertEquals("a kind that may arrive late: as before", SignedDecision.STALE, told(Outcome.REFUSED, "decision_too_old", kept())?.sentence)
    }

    /** N2: `person_block`'s answer and `review_many`'s list, as the server keeps them. */
    @Test
    fun sd22_aChangePartlyDoneIsNeverCalledDone() {
        assertEquals(true, SignedDecision.partly(mapOf("code" to "partly")))
        assertEquals(false, SignedDecision.partly(mapOf("code" to "done")))
        for (unread in listOf(null, "x", emptyMap<String, Any?>(), listOf(mapOf("name" to "B", "ok" to false)))) assertNull(SignedDecision.partly(unread))

        val sheet = block().copy(method = SheetReview.METHOD, about = "Approve 3 attendance entries: Site A")
        for (whole in listOf(false, null)) assertEquals("The company system has your change: Approve 3 attendance entries: Site A. Open it to see how it is now.", SignedDecision.lateMade(sheet, whole).sentence)
        assertEquals(SignedDecision.lateMade(block(), true), (Outbox.settle(block(), result(Outcome.SAVED), null, partly = true) as Settled.Done).told)
        assertFalse(SignedDecision.lateMade(block(), true).ok)
        // N1: no screen shows a block, so its words never lead to a look that tells nothing.
        val named = "Block this person now: Worker One."
        assertEquals("Only a part of this was done: $named Do it again: blocking twice does no harm.", SignedDecision.lateMade(block(), true).sentence)
        assertEquals("This was done: $named", SignedDecision.lateMade(block(), false).sentence)
        assertEquals("The company system has your change: $named If you are not sure that it worked, do it again: blocking twice does no harm.", SignedDecision.lateMade(block()).sentence)
        assertEquals("It could not be checked whether this was done: $named Do it again to be sure: blocking twice does no harm.", SignedDecision.lateUnknown(block()).sentence)
        assertEquals("It could not be checked whether this was done: Approve 3 attendance entries: Site A. Open it and look. If it is not done, do it again.", SignedDecision.lateUnknown(sheet).sentence)
    }

    /** SD23 (N3): `stale_decision` is not "too late". */
    @Test
    fun sd23_changedMeanwhileSaysSo() {
        for ((method, thing) in listOf(AdminPhone.SAVE_SITE to "site", AdminPhone.SETTING_SET to "setting", AdminPhone.USER_ENABLE to "account")) for (unsent in listOf(true, false)) {
            val item = block().copy(method = method, about = "The change", unsent = unsent)
            val told = (Outbox.settle(item, result(Outcome.REFUSED), "stale_decision") as Settled.Done).told
            assertEquals("The $thing has changed meanwhile, so this was stopped: The change. Open it and look at it again.", told.sentence)
            assertFalse(told.ok)
        }
    }

    @Test
    fun sd17_busyIsNeverFinalOnlineOrInTheOutbox() {
        val busy = Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))
        assertTrue(SignedDecision.busy(busy))
        assertFalse(SignedDecision.busy(Reply.Answer(409, fields = mapOf("code" to "decided"))))
        assertFalse(SignedDecision.busy(Reply.NoConnection("x")))
        assertTrue("kept after the tries online", SignedDecision.keeps(busy))
        assertTrue("a few tries, a short wait", SignedDecision.BUSY_TRIES in 1..3 && SignedDecision.BUSY_WAIT_MS in 1_000L..5_000L)
        // In the outbox: kept and sent again in this run, like in_progress; never closed, never told "Not accepted".
        assertEquals(Settled.Keep(stop = false), Outbox.settle(kept(), result(Outcome.REFUSED), "busy"))
        assertFalse(Outbox.lasting(OtherApprovals.DECIDE, "busy"))
        assertFalse(Outbox.lasting(Approvals.REVIEW, "busy"))
        // A final refusal still closes it.
        assertTrue(Outbox.settle(kept(), result(Outcome.REFUSED, "Not yours."), "not_allowed") is Settled.Done)
    }

    @Test
    fun sd18_decidedFirstNamesTheDocumentFromItsArguments() {
        val leave = kept().copy(args = mapOf("doctype" to "Leave Application", "name" to "HR-LAP-0042", "action" to "Approve", "request_id" to id))
        assertEquals(
            Settled.Done(Told(id, "Not accepted: Leave Application HR-LAP-0042 was already decided by someone else.", ok = false)),
            Outbox.settle(leave, result(Outcome.REFUSED, "Decided."), "decided"),
        )
        // An attendance entry: its name only (no doctype is sent); `already_decided` the same.
        assertEquals(
            Settled.Done(Told(id, "Not accepted: PE-1 was already decided by someone else.", ok = false)),
            Outbox.settle(kept(Approvals.REVIEW), result(Outcome.REFUSED), "already_decided"),
        )
        assertEquals("Not accepted: this approval was already decided by someone else.", SignedDecision.decidedFirst(emptyMap()))
        // Other refusals name the document too, never the label "Approval".
        val told = (Outbox.settle(leave, result(Outcome.REFUSED, "Not yours."), "not_allowed") as Settled.Done).told.sentence
        assertTrue(told, told.startsWith("Not accepted: Leave Application HR-LAP-0042. "))
        assertEquals("a check-in keeps its own words", "Sent: x.", (Outbox.settle(kept().copy(decision = null, what = "x", method = Attendance.CHECK_IN), result(Outcome.SAVED), null) as Settled.Done).told.sentence)
    }

    @Test
    fun sd19_theReminderSaysTheCountOnly() {
        assertNull("nothing waits: no reminder", SignedDecision.waitingWords(0))
        assertEquals("1 decision is waiting to send. Open the app to send it.", SignedDecision.waitingWords(1))
        assertEquals("3 decisions are waiting to send. Open the app to send them.", SignedDecision.waitingWords(3))
        assertEquals(SignedDecision.Waiting(0), SignedDecision.waiting(listOf(kept().copy(decision = null)), null))
        val later = kept(at = t0 + 60_000).copy(id = "other")
        val waiting = SignedDecision.waiting(listOf(kept(), later, kept().copy(id = "check-in", decision = null)), null)
        assertEquals("only decisions count", 2, waiting.count)
        assertEquals("each one's own end", listOf(t0 + SignedDecision.RESEND_MS, t0 + 60_000 + SignedDecision.RESEND_MS), waiting.ends)
        assertEquals(KEPT_WORDS, SignedDecision.KEPT)
        // Owner's review of P319: one whose own window ended is not counted, now or later; its end is kept all the same.
        val after = SignedDecision.waiting(listOf(kept(), later), null, t0 + SignedDecision.RESEND_MS + 1)
        assertEquals(1, after.count)
        assertEquals(waiting.ends, after.ends)
        assertEquals(2, SignedDecision.stillWaiting(waiting.ends, t0))
        assertEquals("the first one ended", 1, SignedDecision.stillWaiting(waiting.ends, t0 + SignedDecision.RESEND_MS + 1))
        assertEquals(0, SignedDecision.stillWaiting(waiting.ends, t0 + 60_000 + SignedDecision.RESEND_MS))
        assertEquals("no end: still waiting", 1, SignedDecision.stillWaiting(listOf(0L), Long.MAX_VALUE))
    }

    /** SD19 with SD20: a change the server takes only within its first minutes never "waits to send" nor "ran out of time" in the reminder. */
    @Test
    fun sd19_aChangeOfTheFirstMinutesIsNeverReminded() {
        for (method in SignedDecision.NO_LATE) assertEquals(method, SignedDecision.Waiting(0), SignedDecision.waiting(listOf(block().copy(method = method)), null, t0))
        val both = SignedDecision.waiting(listOf(block(), kept().copy(id = "other")), null, t0)
        assertEquals("the ordinary one only", SignedDecision.Waiting(1, listOf(t0 + SignedDecision.RESEND_MS)), both)
        assertNull("its time over: nothing is said", SignedDecision.awayWords(SignedDecision.waiting(listOf(block()), null, t0).ends, t0 + SignedDecision.RESEND_MS))
    }

    /** P319 (M1): the count shown changes at the next window's end; when all ended, the entry says so and never vanishes unsaid. */
    @Test
    fun sd19_anEndedWindowLeavesTheCountAndTheLastOneIsSaid() {
        val ends = listOf(2_000L, 1_000L)
        assertEquals(1_000L, SignedDecision.nextEnd(ends + 0L, 999))
        assertEquals(2_000L, SignedDecision.nextEnd(ends, 1_000))
        assertNull(SignedDecision.nextEnd(ends + 0L, 2_000))
        assertEquals("2 decisions are waiting to send. Open the app to send them.", SignedDecision.awayWords(ends, 999))
        assertEquals("1 decision is waiting to send. Open the app to send it.", SignedDecision.awayWords(ends, 1_000))
        assertEquals("2 decisions ran out of time. Open the app to see if you must decide again.", SignedDecision.awayWords(ends, 2_000))
        assertEquals("1 decision ran out of time. Open the app to see if you must decide again.", SignedDecision.awayWords(listOf(1_000L), 1_000))
        assertEquals("no end: still waiting", "1 decision is waiting to send. Open the app to send it.", SignedDecision.awayWords(listOf(0L, 1_000L), 2_000))
        assertNull(SignedDecision.awayWords(emptyList(), 2_000))
    }

    /** P319 (Opus review): each window has its own reminder, 2 hours before it ends, once, and it sounds only from 07:00 to 21:00. */
    @Test
    fun sd19_eachWindowIsRemindedOfOnceAndOnlyByDay() {
        val zone = java.time.ZoneId.of("Asia/Kolkata")
        fun at(day: Int, hour: Int, minute: Int = 0) = java.time.LocalDateTime.of(2026, 12, day, hour, minute).atZone(zone).toInstant().toEpochMilli()
        fun next(ends: List<Long>, now: Long, reminded: List<Long> = emptyList()) = SignedDecision.nextReminder(ends, reminded, now, zone)
        val first = at(22, 16)
        val second = at(23, 12)
        assertEquals("the first one's, 2 hours before", at(22, 14), next(listOf(second, first, 0L), at(22, 12)))
        assertEquals("what it reminded of", listOf(first), SignedDecision.remindedNow(listOf(second, first, 0L), emptyList(), at(22, 14), zone))
        // S3: the clock was set back before the second one's job ran: that one is marked, not the first one again.
        assertEquals(listOf(second), SignedDecision.remindedNow(listOf(second, first, 0L), listOf(first), at(22, 15), zone, late = true))
        assertEquals("not its job: none is due", emptyList<Long>(), SignedDecision.remindedNow(listOf(second, first, 0L), listOf(first), at(22, 15), zone))
        assertEquals("then the second one's", at(23, 10), next(listOf(second, first), at(22, 14), listOf(first)))
        assertNull("each once", next(listOf(second, first), at(23, 10), listOf(first, second)))
        assertEquals("the same window, its end measured again", at(23, 10), next(listOf(second, first + 2_000), at(22, 14), listOf(first)))
        assertEquals("already due and not reminded of: 15 minutes on, never as the person leaves", at(22, 15, 15), next(listOf(first), at(22, 15)))
        // A window of 2 hours or less is due from the start.
        assertEquals("2 hours", at(22, 12, 15), next(listOf(at(22, 14)), at(22, 12)))
        assertEquals("1 hour", at(22, 12, 15), next(listOf(at(22, 13)), at(22, 12)))
        assertNull("it ends within the 15 minutes: only the silent entry", next(listOf(at(22, 12, 10)), at(22, 12)))
        assertNull("an ended window: never", next(listOf(first), at(22, 16)))
        assertNull("no end: never", next(listOf(0L), at(22, 12)))
        // At night: 20:00 the evening before; when that has passed, 07:00 while the window is still open then.
        for (end in listOf(at(22, 23), at(23, 2), at(23, 8, 59))) assertEquals(at(22, 20), next(listOf(end), at(22, 12)))
        // Kept at 19:05 for 4 hours, the person leaving at once: 20:00, not the moment they leave.
        assertEquals(at(22, 20), next(listOf(at(22, 23, 5)), at(22, 19, 5)))
        assertEquals("20:40: 15 minutes on is still day", at(22, 20, 55), next(listOf(at(23, 0, 40)), at(22, 20, 40)))
        assertNull("20:50: no daytime moment is left before it ends", next(listOf(at(23, 0, 50)), at(22, 20, 50)))
        assertEquals("07:00 is day", at(23, 7), next(listOf(at(23, 9)), at(22, 12)))
        assertEquals("due at night: 07:00", at(23, 7), next(listOf(at(23, 8)), at(22, 22)))
        assertEquals("due before dawn: the same day's 07:00", at(23, 7), next(listOf(at(23, 8)), at(23, 3)))
        assertNull("ended by 07:00: none at night", next(listOf(at(23, 6)), at(22, 22)))
        // The phone taken to another zone: day and night follow its clock there (22:30 in Kolkata is 20:00 in Riyadh).
        val riyadh = java.time.ZoneId.of("Asia/Riyadh")
        assertEquals(at(22, 22, 30), SignedDecision.nextReminder(listOf(at(23, 0, 30)), emptyList(), at(22, 12), riyadh))
        assertEquals(at(22, 20), next(listOf(at(23, 0, 30)), at(22, 12)))
        assertTrue(SignedDecision.daytime(at(22, 7), zone) && SignedDecision.daytime(at(22, 20, 59), zone))
        assertFalse(SignedDecision.daytime(at(22, 6, 59), zone) || SignedDecision.daytime(at(22, 21), zone))
    }

    private companion object {
        const val KEPT_WORDS = "Approval saved on the phone. It sends by itself while the app is open."
    }
}
